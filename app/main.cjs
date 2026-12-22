// Desktop shell: starts the processing engine, shows the interface it serves, and offers the few things only a desktop app can do.
const { app, BrowserWindow, Menu, nativeTheme, Notification, dialog, ipcMain, shell, powerSaveBlocker } = require('electron')
const { spawn } = require('child_process'), path = require('path'), fs = require('fs'), crypto = require('crypto')

const packed = app.isPackaged, root = packed ? process.resourcesPath : path.join(__dirname, '..'), win = process.platform === 'win32'
const runtime = process.env.DUBSTUDIO_RUNTIME || (packed ? path.join(root, 'runtime') : path.join(root, '.dev/runtime'))
const data = process.env.DUBSTUDIO_DATA || path.join(win ? process.env.LOCALAPPDATA : app.getPath('appData'), 'DubStudio')
fs.mkdirSync(data, { recursive: true })
app.setPath('userData', path.join(data, 'window'))
if (!app.requestSingleInstanceLock()) app.exit(0)

let main, engine, port, quitting = false, crashes = 0, blocker = null
const token = crypto.randomBytes(24).toString('hex')
const logFile = path.join(data, 'logs', 'engine.log')

function startEngine() {
  return new Promise((ok, fail) => {
    fs.mkdirSync(path.dirname(logFile), { recursive: true })
    if (fs.existsSync(logFile) && fs.statSync(logFile).size > 5e6) fs.renameSync(logFile, logFile + '.old')
    const log = fs.createWriteStream(logFile, { flags: 'a' })
    const py = win ? path.join(runtime, 'python', 'python.exe') : path.join(runtime, 'python', 'bin', 'python3')
    const env = { ...process.env, DUBSTUDIO_DATA: data, DUBSTUDIO_RUNTIME: runtime, DUBSTUDIO_FONTS: path.join(root, 'engine', 'fonts'), DUBSTUDIO_UI: packed ? path.join(root, 'ui') : path.join(root, 'ui', 'dist'), DUBSTUDIO_TOKEN: token, DUBSTUDIO_PORT: String(port || 0), DUBSTUDIO_PARENT: String(process.pid), DUBSTUDIO_NODE: process.execPath, PYTHONDONTWRITEBYTECODE: '1', PYTHONNOUSERSITE: '1', PYTHONUTF8: '1' }
    for (const k of ['PYTHONPATH', 'PYTHONHOME', 'ELECTRON_RUN_AS_NODE']) delete env[k]
    engine = spawn(py, ['-u', '-m', 'dubstudio'], { cwd: path.join(root, 'engine'), env, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] })
    let buf = '', ready = false; const timer = setTimeout(() => fail(new Error('The processing engine took too long to start.')), 90000)
    engine.stdout.on('data', d => { if (ready) return log.write(d); buf += d; for (const l of buf.split('\n')) if (l.startsWith('{"port"')) { try { port = JSON.parse(l).port; ready = true; clearTimeout(timer); setTimeout(() => { crashes = 0 }, 60000); ok() } catch { } } })
    engine.stderr.pipe(log)
    engine.on('error', e => { clearTimeout(timer); fail(e) })
    engine.on('exit', code => { clearTimeout(timer); if (quitting) return; if (!ready) return fail(new Error(`The processing engine stopped (code ${code}). Details are in ${logFile}`)); log.write(`engine exited with ${code}, restarting\n`); if (++crashes > 5) return problem(new Error('The processing engine keeps stopping.')); setTimeout(() => startEngine().catch(problem), 1000) })
  })
}

async function problem(e) {
  const { response } = await dialog.showMessageBox({ type: 'error', title: 'DubStudio', message: 'DubStudio could not start its processing engine.', detail: `${e.message}\n\nYour projects are safe. Try again, or reinstall DubStudio to repair it.`, buttons: ['Try again', 'Open the log', 'Quit'], defaultId: 0 })
  if (response === 1) shell.showItemInFolder(logFile)
  if (response === 2) return app.quit()
  crashes = 0; startEngine().then(open).catch(problem)
}

let theme = 'system'
const overlay = dark => ({ color: '#00000000', symbolColor: dark ? '#f5f5f7' : '#1d1d1f', height: 51 })
const stateFile = path.join(data, 'window.json')
function open() {
  const url = `http://127.0.0.1:${port}/?t=${token}`
  if (main && !main.isDestroyed()) return main.loadURL(url).catch(() => { })
  let b = {}; try { b = JSON.parse(fs.readFileSync(stateFile, 'utf8')) } catch { }
  nativeTheme.themeSource = ['light', 'dark'].includes(b.theme) ? b.theme : 'system'; theme = nativeTheme.themeSource
  const dark = nativeTheme.shouldUseDarkColors
  main = new BrowserWindow({ width: b.width || 1440, height: b.height || 900, minWidth: 1024, minHeight: 660, backgroundColor: dark ? '#1c1c1e' : '#ffffff', show: false, autoHideMenuBar: true, titleBarStyle: win ? 'hidden' : 'hiddenInset', ...(win ? { titleBarOverlay: overlay(dark) } : { trafficLightPosition: { x: 19, y: 19 } }), icon: path.join(__dirname, 'icon.png'), title: 'DubStudio', webPreferences: { preload: path.join(__dirname, 'preload.cjs'), contextIsolation: true, sandbox: true, nodeIntegration: false, spellcheck: false } })
  if (b.max) main.maximize()
  main.once('ready-to-show', () => main.show())
  main.on('close', () => { try { fs.writeFileSync(stateFile, JSON.stringify({ ...main.getNormalBounds(), max: main.isMaximized(), theme })) } catch { } })
  main.webContents.setWindowOpenHandler(({ url }) => { if (/^https:/.test(url)) shell.openExternal(url); return { action: 'deny' } })
  main.webContents.on('will-navigate', (e, u) => { if (new URL(u).host !== `127.0.0.1:${port}`) e.preventDefault() })
  main.webContents.session.setPermissionRequestHandler((_, __, cb) => cb(false))
  main.webContents.on('did-fail-load', (_, code, __, u, isMain) => { if (isMain && code !== -3) setTimeout(() => !main.isDestroyed() && main.loadURL(url), 700) })
  main.loadURL(url).catch(() => { })
  watchWork()
}

// Keep the computer awake and show progress on the taskbar while jobs run.
function watchWork() {
  setInterval(async () => {
    try {
      const jobs = await (await fetch(`http://127.0.0.1:${port}/api/jobs`, { headers: { 'x-token': token } })).json(), j = jobs.find(x => x.status === 'running')
      if (j && blocker === null) blocker = powerSaveBlocker.start('prevent-app-suspension')
      if (!j && blocker !== null) { powerSaveBlocker.stop(blocker); blocker = null }
      if (main && !main.isDestroyed()) main.setProgressBar(j ? Math.max(.02, j.progress) : -1)
    } catch { }
  }, 4000)
}

const handle = (n, f) => ipcMain.handle(n, (e, ...a) => { if (e.senderFrame?.url && new URL(e.senderFrame.url).host !== `127.0.0.1:${port}`) throw new Error('Not allowed'); return f(...a) })
handle('files', async ext => (await dialog.showOpenDialog(main, { properties: ['openFile', 'multiSelections'], filters: ext ? [{ name: 'Supported files', extensions: ext }] : [] })).filePaths)
handle('folder', async () => (await dialog.showOpenDialog(main, { properties: ['openDirectory', 'createDirectory'] })).filePaths[0] || null)
handle('save', async name => (await dialog.showSaveDialog(main, { defaultPath: path.join(app.getPath('documents'), name.replace(/[<>:"/\\|?*]/g, '')) })).filePath || null)
handle('reveal', p => { if (typeof p === 'string' && fs.existsSync(p)) fs.statSync(p).isDirectory() ? shell.openPath(p) : shell.showItemInFolder(p) })
handle('external', u => { if (/^https:/.test(u)) shell.openExternal(u) })
handle('notify', (title, body) => { if (!main.isFocused() && Notification.isSupported()) { const n = new Notification({ title, body, icon: path.join(__dirname, 'icon.png') }); n.on('click', () => { main.show(); main.focus() }); n.show() } })
handle('theme', (mode, dark) => { theme = nativeTheme.themeSource = ['light', 'dark'].includes(mode) ? mode : 'system'; main.setBackgroundColor(dark ? '#1c1c1e' : '#ffffff'); if (win) main.setTitleBarOverlay(overlay(dark)) })
handle('restart', () => { engine.kill() })

app.on('second-instance', () => { if (main) { if (main.isMinimized()) main.restore(); main.focus() } })
app.on('activate', () => { if (port && (!main || main.isDestroyed())) open() })
app.on('window-all-closed', () => app.quit())
app.on('before-quit', () => { quitting = true; engine?.kill() })
app.whenReady().then(() => {
  if (win) app.setAppUserModelId('studio.dub.app')
  Menu.setApplicationMenu(process.platform === 'darwin' ? Menu.buildFromTemplate([{ role: 'appMenu' }, { role: 'editMenu' }, { role: 'windowMenu' }]) : null)
  startEngine().then(open).catch(problem)
})
