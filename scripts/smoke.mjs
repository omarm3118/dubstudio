// node scripts/smoke.mjs <app executable> <picture.jpg> : starts a finished build with an empty data folder and checks that it works
import { spawn } from 'child_process'
import fs from 'fs'
import os from 'os'
import path from 'path'
const [exe, picture] = process.argv.slice(2), wait = ms => new Promise(r => setTimeout(r, ms)), port = 9444
const data = fs.mkdtempSync(path.join(os.tmpdir(), 'dubstudio-')), env = { ...process.env, DUBSTUDIO_DATA: data }
for (const k of ['DUBSTUDIO_RUNTIME', 'DUBSTUDIO_BUILD_RUNTIME', 'PYTHONPATH', 'ELECTRON_RUN_AS_NODE']) delete env[k]
const app = spawn(exe, [`--remote-debugging-port=${port}`], { env, stdio: 'inherit' })
const end = (code, why) => { console.log(why); try { console.log(fs.readFileSync(path.join(data, 'logs/engine.log'), 'utf8').slice(-3000)) } catch { } app.kill(); process.exit(code) }
app.on('exit', c => end(1, `The app closed by itself (${c})`))
setTimeout(() => end(1, 'The app took too long'), 240000)
let page
while (!page) { await wait(1000); try { page = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(x => x.type === 'page' && x.url.startsWith('http')) } catch { } }
const ws = new WebSocket(page.webSocketDebuggerUrl), open = {}; let n = 0
await new Promise(r => { ws.onopen = r }); ws.onmessage = e => { const m = JSON.parse(e.data); open[m.id]?.(m) }
const send = (method, params = {}) => new Promise(r => { open[++n] = r; ws.send(JSON.stringify({ id: n, method, params })) })
const js = async s => (await send('Runtime.evaluate', { expression: `(async()=>{${s}})()`, awaitPromise: true, returnByValue: true })).result?.result?.value
let title
while (!title) { await wait(1000); title = await js(`return document.querySelector('.setup h1')?.textContent`) }
console.log('First screen:', title)
const checks = JSON.parse(await js(`return JSON.stringify(await (await fetch('/api/verify',{method:'POST',headers:{'content-type':'application/json'},body:'{}'})).json())`))
for (const c of checks) console.log(c.ok ? 'ok ' : 'BAD', c.name, c.detail)
fs.writeFileSync(picture, Buffer.from((await send('Page.captureScreenshot', { format: 'jpeg', quality: 85 })).result.data, 'base64'))
app.removeAllListeners('exit')
end(checks.length >= 8 && checks.every(c => c.ok) ? 0 : 1, 'Finished')
