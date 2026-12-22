// electron assets/render/render.cjs [names...]: renders the artwork to ui/public/art
const { app, BrowserWindow } = require('electron'), fs = require('fs'), path = require('path')
app.setPath('userData', path.join(__dirname, '../../.dev/render-profile'))
app.whenReady().then(async () => {
  const { createServer } = await import('vite'), s = await createServer({ root: __dirname, configFile: false, server: { port: 5199, fs: { allow: [path.join(__dirname, '../..')] } }, logLevel: 'error' }); await s.listen()
  const w = new BrowserWindow({ show: false, webPreferences: { offscreen: false, backgroundThrottling: false } }); w.webContents.on('console-message', e => e.level === 'error' && console.log(e.message))
  await w.loadURL('http://localhost:5199/index.html'); while (!await w.webContents.executeJavaScript('!!window.ready')) await new Promise(r => setTimeout(r, 200))
  const out = path.join(__dirname, '../../ui/public/art'), only = process.argv.slice(2).filter(a => !a.includes('render.cjs') && !a.startsWith('-'))
  for (const n of await w.webContents.executeJavaScript('window.names')) { if (only.length && !only.includes(n)) continue; const [a, b] = n === 'hero' ? [1280, 860] : n === 'logo' ? [1024, 1024] : [640, 640]; const d = await w.webContents.executeJavaScript(`shot(${JSON.stringify(n)},${a},${b})`); fs.writeFileSync(path.join(out, n + (n === 'logo' ? '.png' : '.webp')), Buffer.from(d.split(',')[1], 'base64')); console.log('rendered', n) }
  await s.close(); app.exit(0)
})
