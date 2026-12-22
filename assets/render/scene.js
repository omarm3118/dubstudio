// Original DubStudio artwork. Every object is modelled here from simple Bauhaus solids and lit by one shared studio rig,
// so light, material, angle and shadow stay consistent across the whole app.
import * as T from 'three'
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'

export const C = { red: '#FF4B2B', blue: '#2F5BFF', yellow: '#FFB800', green: '#12BF83', pink: '#FF7DBB', violet: '#8A63FF', cream: '#F6EEDD', ink: '#17171B', sky: '#27BFEA' }
const mat = (c, o = {}) => new T.MeshPhysicalMaterial({ color: c, roughness: .34, clearcoat: .55, clearcoatRoughness: .28, sheen: .25, sheenRoughness: .6, ...o })
const add = (g, geo, c, p = [0, 0, 0], r = [0, 0, 0], o) => { const m = new T.Mesh(geo, c.isMaterial ? c : mat(c, o)); m.position.set(...p); m.rotation.set(...r); m.castShadow = m.receiveShadow = true; g.add(m); return m }
const box = (w, h, d, r = .12) => new RoundedBoxGeometry(w, h, d, 8, Math.min(r, w / 2.01, h / 2.01, d / 2.01))
const ball = r => new T.SphereGeometry(r, 96, 64)
const pill = (r, l) => new T.CapsuleGeometry(r, l, 24, 64)
const ring = (R, r, arc = Math.PI * 2) => new T.TorusGeometry(R, r, 40, 128, arc)
// A cylinder with softly rounded rims, standing on Y.
const puck = (r, h, b = .08) => { const p = [new T.Vector2(0, -h / 2)]; for (const [cy, a0] of [[-h / 2 + b, -Math.PI / 2], [h / 2 - b, 0]]) for (let i = 0; i <= 10; i++) { const a = a0 + i / 10 * Math.PI / 2; p.push(new T.Vector2(r - b + Math.cos(a) * b, cy + Math.sin(a) * b)) } p.push(new T.Vector2(0, h / 2)); return new T.LatheGeometry(p, 128) }
const extrude = (s, d, b = .07) => { const g = new T.ExtrudeGeometry(s, { depth: d - 2 * b, bevelSize: b, bevelThickness: b, bevelSegments: 8, curveSegments: 48 }); g.translate(0, 0, -(d - 2 * b) / 2); return g }
const rr = (w, h, r) => { const s = new T.Shape(), x = -w / 2, y = -h / 2; s.moveTo(x + r, y); s.lineTo(x + w - r, y); s.absarc(x + w - r, y + r, r, -Math.PI / 2, 0); s.lineTo(x + w, y + h - r); s.absarc(x + w - r, y + h - r, r, 0, Math.PI / 2); s.lineTo(x + r, y + h); s.absarc(x + r, y + h - r, r, Math.PI / 2, Math.PI); s.lineTo(x, y + r); s.absarc(x + r, y + r, r, Math.PI, Math.PI * 1.5); return s }
const tri = (s, r = .12) => { const h = new T.Shape(), P = [[-s * .55, -s], [s * .95, 0], [-s * .55, s]]; P.forEach((p, i) => { const a = P[(i + 2) % 3], b = P[(i + 1) % 3], u = (q, k) => { const dx = q[0] - p[0], dy = q[1] - p[1], l = Math.hypot(dx, dy); return [p[0] + dx / l * k, p[1] + dy / l * k] }, m = u(a, r * 1.8), n = u(b, r * 1.8); i ? h.lineTo(...m) : h.moveTo(...m); h.quadraticCurveTo(...p, ...n) }); h.closePath(); return h }
const half = r => { const s = new T.Shape(); s.absarc(0, 0, r, 0, Math.PI); s.closePath(); return s }
const bubble = (w, h, r, side) => { const s = rr(w, h, r); const t = new T.Shape(); t.moveTo(side * w * .12, -h / 2 + .1); t.lineTo(side * w * .36, -h / 2 - .42); t.lineTo(side * w * .4, -h / 2 + .1); t.closePath(); return [s, t] }
const talk = (g, w, h, d, c, side, p, r) => { const q = new T.Group(); bubble(w, h, .42, side).forEach(s => add(q, extrude(s, d, .09), c)); q.position.set(...p); q.rotation.set(...r); g.add(q); return q }

export const OBJECTS = {
  dub(g) { // two voices, one video
    const a = talk(g, 2.5, 1.75, .55, C.blue, -1, [-.45, .55, -.35], [0, .28, .05]); add(a, extrude(tri(.42), .3), C.cream, [.05, 0, .36])
    const b = talk(g, 1.9, 1.3, .5, C.yellow, 1, [.75, -.55, .55], [0, -.2, -.06]);[-.45, 0, .45].forEach((x, i) => add(b, pill(.1, [.22, .5, .3][i]), C.ink, [x, 0, .32]))
  },
  subtitles(g) { // a caption tile
    add(g, box(2.9, 1.95, .5, .4), C.green, [0, .1, 0], [0, .3, 0]); const q = new T.Group(); q.rotation.y = .3; g.add(q)
    add(q, pill(.15, 1.5), C.cream, [-.1, -.1, .32], [0, 0, Math.PI / 2]); add(q, pill(.15, .55), C.cream, [-.55, -.52, .32], [0, 0, Math.PI / 2]); add(q, pill(.15, .3), C.yellow, [.42, -.52, .32], [0, 0, Math.PI / 2]); add(q, ball(.28), C.ink, [-.85, .58, .28])
    add(g, ball(.46), C.red, [1.35, .95, .55])
  },
  voiceover(g) { // studio microphone
    add(g, pill(.72, .75), C.red, [0, .75, 0]); for (const y of [.55, .85, 1.15]) add(g, ring(.725, .055), C.cream, [0, y, 0], [Math.PI / 2, 0, 0])
    add(g, ring(1.05, .1, Math.PI), C.ink, [0, .5, 0], [0, 0, Math.PI]); add(g, pill(.1, .5), C.ink, [0, -.85, 0]); add(g, puck(.8, .26, .12), C.yellow, [0, -1.3, 0])
  },
  shorts(g) { // a tall phone cut from a wide frame
    add(g, box(3, 1.55, .32, .3), C.violet, [0, 0, -.45], [0, .22, 0]); const q = new T.Group(); q.rotation.set(0, .22, .05); g.add(q)
    add(q, box(1.42, 2.65, .38, .34), C.ink, [0, 0, .2]); add(q, box(1.18, 2.36, .1, .26), C.pink, [0, 0, .38]); add(q, extrude(tri(.34), .2), C.cream, [.02, .1, .5]); add(q, pill(.07, .5), C.yellow, [-.1, -.8, .47], [0, 0, Math.PI / 2])
  },
  voices(g) { // a head built from circles
    add(g, extrude(half(1.25), .85, .12), C.yellow, [0, -1.35, 0], [0, .3, 0]); add(g, ball(.82), C.cream, [0, .55, 0]); add(g, ring(.86, .13, Math.PI), C.blue, [0, .6, 0], [0, .3, 0])
    for (const s of [-1, 1]) add(g, puck(.34, .32, .1), C.red, [s * .87 * Math.cos(.3), .55, -s * .87 * Math.sin(.3)], [0, .3, Math.PI / 2])
  },
  queue(g) { // stacked, waiting in line
    add(g, puck(1.25, .5, .16), C.blue, [0, -.95, 0]); add(g, puck(1.02, .5, .16), C.cream, [.08, -.42, 0]); add(g, puck(.8, .5, .16), C.yellow, [-.05, .11, 0]); add(g, ball(.52), C.red, [.02, .86, 0])
  },
  models(g) { // building blocks
    add(g, box(1.25, 1.25, 1.25, .16), C.blue, [-.62, -.72, 0], [0, .35, 0]); add(g, puck(.66, 1.2, .14), C.green, [.8, -.74, .2]); add(g, box(1.1, 1.1, 1.1, .16), C.yellow, [-.1, .5, 0], [0, .75, 0]); add(g, ball(.34), C.red, [-.1, 1.38, 0])
  },
  settings(g) { // mixing knobs
    add(g, box(2.9, .55, 2, .24), C.ink, [0, -.7, 0], [0, .35, 0]); const q = new T.Group(); q.rotation.y = .35; g.add(q);
    [[C.red, -.85, .9], [C.yellow, 0, -.4], [C.green, .85, .3]].forEach(([c, x, a]) => { add(q, puck(.38, .55, .1), c, [x, -.18, 0]); add(q, pill(.05, .16), C.cream, [x + Math.sin(a) * .15, .12, Math.cos(a) * .15], [Math.PI / 2, 0, -a]) })
  },
  export(g) { // a parcel leaving its box
    add(g, extrude(half(1.3), 1.3, .12), C.pink, [0, -.55, 0], [Math.PI, .3, 0]); add(g, box(2.9, .28, 1.5, .13), C.violet, [0, -.5, 0], [0, .3, 0]); const q = new T.Group(); q.position.y = .55; q.rotation.y = .3; g.add(q)
    add(q, pill(.2, .9), C.cream, [0, .1, 0]); for (const s of [-1, 1]) add(q, pill(.2, .55), C.cream, [s * .27, .5, 0], [0, 0, s * Math.PI / 4])
  },
  lipsync(g) { // a mouth from two arches
    add(g, ring(.95, .32, Math.PI), C.red, [0, -.05, 0], [0, .25, 0]); add(g, ring(.95, .32, Math.PI), C.pink, [0, -.05, 0], [0, .25, Math.PI]); add(g, box(1.15, .3, .42, .14), C.cream, [.0, .32, 0], [0, .25, 0]); add(g, ball(.38), C.red, [0, -.38, .02])
  },
  search(g) { add(g, ring(.9, .22), C.blue, [-.25, .35, 0], [0, .3, 0]); add(g, puck(.78, .16, .06), new T.MeshPhysicalMaterial({ color: C.sky, roughness: .2, clearcoat: 1 }), [-.25, .35, 0], [Math.PI / 2, 0, -.3]); add(g, pill(.21, .95), C.yellow, [.86, -.82, -.3], [0, .3, Math.PI / 4]) },
  empty(g) { // an arch with nothing in it yet
    add(g, ring(1.05, .36, Math.PI), C.blue, [0, -.35, 0], [0, .35, 0]); for (const s of [-1, 1]) add(g, puck(.36, .7, .08), C.blue, [s * 1.05 * Math.cos(.35), -.7, -s * 1.05 * Math.sin(.35)]); add(g, ball(.46), C.red, [0, -.6, .15]); add(g, box(3.2, .24, 1.7, .1), C.yellow, [0, -1.18, 0], [0, .35, 0])
  },
  done(g) { add(g, puck(1.3, .55, .2), C.green, [0, 0, 0], [Math.PI / 2, 0, -.3]); const q = new T.Group(); q.rotation.y = .3; g.add(q); add(q, pill(.17, .45), C.cream, [-.4, -.13, .38], [0, 0, Math.PI / 4]); add(q, pill(.17, 1.05), C.cream, [.27, .08, .38], [0, 0, -Math.PI / 4]) },
  hero(g) { // the studio: an abstract set
    add(g, box(6.6, .3, 3.2, .14), C.ink, [0, -1.75, 0]); add(g, extrude(half(1.5), .8, .12), C.blue, [-2, -1.55, -.5]); add(g, ring(.8, .3, Math.PI), C.cream, [-2, -1.5, .25])
    for (let i = 0; i < 4; i++)for (let j = 0; j < 4; j++) add(g, box(.42, .42, .36, .06), (i + j) % 2 ? C.cream : C.ink, [1.35 + i * .43, -1.36 + j * .43, -.7])
    add(g, puck(.62, .9, .12), C.yellow, [-.2, -1.15, .45]); add(g, ball(.68), C.red, [-.2, -.06, .45]); add(g, pill(.36, .8), C.pink, [2.5, -.8, .7]); add(g, puck(.4, .34, .1), C.green, [1.2, -1.42, .85]); add(g, box(.75, .75, .75, .1), C.violet, [2, .74, -.7], [0, .5, 0])
    const a = talk(g, 1.7, 1.15, .42, C.yellow, -1, [-1.35, 1.35, .1], [0, .15, .05]); add(a, extrude(tri(.3), .22), C.ink, [.03, 0, .27]); const b = talk(g, 1.35, .95, .4, C.cream, 1, [.75, 1.2, .3], [0, -.15, -.05]);[-.3, 0, .3].forEach((x, i) => add(b, pill(.075, [.12, .34, .2][i]), C.red, [x, 0, .25]))
  },
  logo(g) { add(g, box(2.9, 2.9, .7, .8), C.ink, [0, 0, -.25]); add(g, extrude(half(.98), .5, .1), C.red, [-.02, 0, .3], [0, 0, -Math.PI / 2]); add(g, puck(.3, .5, .1), C.yellow, [-.66, .5, .3], [Math.PI / 2, 0, 0]); add(g, box(.58, .58, .5, .1), C.blue, [-.66, -.5, .3]) },
}

export function build(name, w, h) {
  const scene = new T.Scene(), g = new T.Group(); OBJECTS[name](g); scene.add(g)
  const flat = name === 'logo'; g.rotation.set(0, flat ? 0 : -.12, 0)
  const b = new T.Box3().setFromObject(g), c = b.getCenter(new T.Vector3()), r = b.getBoundingSphere(new T.Sphere()).radius; g.position.sub(c)
  const cam = new T.PerspectiveCamera(24, w / h, .1, 100), k = flat ? 1.0 : name === 'hero' ? .6 : .92; const dist = r * k / Math.sin(12 * Math.PI / 180) / Math.min(1, name === 'hero' ? 1 : w / h)
  cam.position.set(0, flat ? 0 : dist * .3, dist * .955); cam.lookAt(0, 0, 0)
  const key = new T.DirectionalLight('#fff3e2', 2.5); key.position.set(-4, 7, 6); key.castShadow = true; key.shadow.mapSize.set(4096, 4096); key.shadow.radius = 9; key.shadow.blurSamples = 25; key.shadow.bias = -.0004; key.shadow.normalBias = .03
  Object.assign(key.shadow.camera, { left: -r * 1.3, right: r * 1.3, top: r * 1.3, bottom: -r * 1.3, near: .1, far: 30 })
  const rim = new T.DirectionalLight('#9db4ff', 1.5); rim.position.set(6, 3, -5); scene.add(key, rim)
  return { scene, cam }
}

const canvas = document.getElementById('c')
const R = new T.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true }); R.toneMapping = T.NeutralToneMapping; R.toneMappingExposure = .92; R.shadowMap.enabled = true; R.shadowMap.type = T.VSMShadowMap
const env = new T.PMREMGenerator(R).fromScene(new RoomEnvironment(), .03).texture
window.names = Object.keys(OBJECTS)
window.shot = (name, w, h, q = .93) => {
  R.setPixelRatio(1); R.setSize(w * 2, h * 2); const { scene, cam } = build(name, w, h); scene.environment = env; scene.environmentIntensity = .5; R.render(scene, cam)
  const o = document.createElement('canvas'); o.width = w; o.height = h; const x = o.getContext('2d'); x.imageSmoothingQuality = 'high'; x.drawImage(canvas, 0, 0, w, h); return o.toDataURL(name === 'logo' ? 'image/png' : 'image/webp', q)
}
window.ready = true
