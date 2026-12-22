// Draws the app icon and saves every size the app needs. Run: electron assets/icon/render.cjs
const { app, BrowserWindow } = require('electron'), fs = require('fs'), path = require('path'), root = path.join(__dirname, '../..')
app.disableHardwareAcceleration()
// Continuous-curvature corner shape, inset from the canvas edge by `m`.
const squircle = m => { const r = 512 - m, n = 5, p = []; for (let i = 0; i < 360; i++) { const a = i * Math.PI / 180, c = Math.cos(a), s = Math.sin(a); p.push(`${(512 + r * Math.sign(c) * Math.abs(c) ** (2 / n)).toFixed(1)} ${(512 + r * Math.sign(s) * Math.abs(s) ** (2 / n)).toFixed(1)}`) } return 'M' + p.join('L') + 'Z' }
const bars = [[-124, 92], [-62, 196], [0, 268], [62, 164], [124, 84]]
const svg = m => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3ea6ff"/><stop offset="1" stop-color="#0060df"/></linearGradient>
<linearGradient id="w" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#eaf3ff"/></linearGradient>
<filter id="s" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="14" stdDeviation="20" flood-color="#00338a" flood-opacity=".28"/></filter></defs>
<path d="${squircle(m)}" fill="url(#g)"/>
<g transform="translate(512 512) scale(${(512 - m) / 412}) translate(-512 -512)">
<path d="M330 262H566A108 108 0 0 1 674 370V498A108 108 0 0 1 566 606H330A108 108 0 0 1 222 498V370A108 108 0 0 1 330 262Z" fill="#fff" opacity=".38"/>
<path filter="url(#s)" d="M452 356H690A116 116 0 0 1 806 472V618A116 116 0 0 1 690 734H676V798C676 814 657 822 646 811L569 734H452A116 116 0 0 1 336 618V472A116 116 0 0 1 452 356Z" fill="url(#w)"/>
<g transform="translate(571 545)" fill="#0068e8">${bars.map(([x, h]) => `<rect x="${x - 17}" y="${-h / 2}" width="34" height="${h}" rx="17"/>`).join('')}</g></g></svg>`
app.whenReady().then(async () => {
  const w = new BrowserWindow({ width: 1024, height: 1024, show: false, webPreferences: { offscreen: true } })
  await w.loadURL('data:text/html,<canvas id=c></canvas>')
  const draw = (s, m) => w.webContents.executeJavaScript(`new Promise(r=>{const i=new Image;i.onload=()=>{const c=document.createElement('canvas');c.width=c.height=${s};const g=c.getContext('2d');g.imageSmoothingQuality='high';g.drawImage(i,0,0,${s},${s});r(c.toDataURL().split(',')[1])};i.src='data:image/svg+xml;base64,${Buffer.from(svg(m)).toString('base64')}'})`)
  const save = async (f, s, m) => { fs.mkdirSync(path.dirname(path.join(root, f)), { recursive: true }); fs.writeFileSync(path.join(root, f), Buffer.from(await draw(s, m), 'base64')) }
  await save('assets/build/icon-mac.png', 1024, 100); await save('assets/build/icon.png', 1024, 24); await save('app/icon.png', 512, 24); await save('ui/public/icon.png', 256, 8)
  fs.writeFileSync(path.join(__dirname, 'icon.svg'), svg(100)); await save('.dev/icon32.png', 32, 24); app.quit()
})
