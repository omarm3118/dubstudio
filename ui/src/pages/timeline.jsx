import { useEffect, useRef, useState } from 'react'
import { file, time } from '../api'

import { t } from '../i18n'

/** Waveform, original phrases and dubbed phrases. Drag a block to move it, drag the edge of an original phrase to resize it. */
export default function Timeline({ d, lang, dur, now, seek, sel, pick, op }) {
  const box = useRef(), cv = useRef(), [z, setZ] = useState(null), [w, setW] = useState(900), [peaks, setP] = useState(null), [drag, setDrag] = useState(null), [view, setV] = useState(0), T = d.doc.tr[lang] || {}, voice = d.kind === 'voiceover'
  useEffect(() => { const o = new ResizeObserver(() => box.current && setW(box.current.clientWidth)); o.observe(box.current); return () => o.disconnect() }, [])
  useEffect(() => { if (d.doc.quality) fetch(file(d.id, 'work/peaks.json')).then(r => r.ok ? r.json() : null).then(setP, () => { }) }, [d.id, !!d.doc.quality])
  const fit = w / Math.max(1, dur), px = Math.max(fit, z ?? Math.max(fit, Math.min(60, 9000 / dur))), W = dur * px
  useEffect(() => { const c = cv.current; if (!c || !peaks) return; const r = devicePixelRatio, g = c.getContext('2d'), n = peaks.length; c.width = w * r; c.height = 44 * r; c.style.width = w + 'px'; c.style.transform = `translateX(${view}px)`; g.scale(r, r); g.fillStyle = '#6d6a66'; for (let x = 0; x < w; x += 3) { const a = Math.floor((view + x) / W * n), b = Math.max(a + 1, Math.floor((view + x + 3) / W * n)); let m = 0; for (let i = a; i < b && i < n; i++) m = Math.max(m, peaks[i]); const h = Math.max(2, m * .42); g.beginPath(); g.roundRect(x, 22 - h / 2, 2, h, 1); g.fill() } }, [peaks, w, W, view])
  useEffect(() => { const b = box.current, x = now * px; if (b && (x < b.scrollLeft || x > b.scrollLeft + b.clientWidth - 60)) b.scrollLeft = Math.max(0, x - 80) }, [now, px])
  const start = (e, s, mode) => { if (e.button) return; e.stopPropagation(); e.currentTarget.setPointerCapture(e.pointerId); setDrag({ id: s.id, mode, x: e.clientX, dx: 0 }) }
  const move = e => drag && setDrag({ ...drag, dx: (e.clientX - drag.x) / px })
  const end = s => { if (!drag) return; const { mode, dx } = drag; setDrag(null); if (Math.abs(dx) * px < 4) return pick(s); if (mode === 'dub') op('translation', { lang, id: s.id, offset: (T[s.id].offset || 0) + dx }); else op('segment', { id: s.id, ...(mode === 'move' ? { start: Math.max(0, s.start + dx), end: s.end + dx } : mode === 'l' ? { start: Math.max(0, s.start + dx) } : { end: s.end + dx }) }) }
  const step = [.5, 1, 2, 5, 10, 30, 60, 300, 600].find(x => x * px > 64) || 1800, ticks = []; for (let x = Math.floor(view / px / step) * step; x * px < view + w && x < dur; x += step) ticks.push(x)
  const vis = (a, b) => b * px > view - 50 && a * px < view + w + 50
  return <div style={{ position: 'relative' }}><div className="tl" ref={box} onScroll={e => setV(e.target.scrollLeft)} onPointerDown={e => { const r = box.current.getBoundingClientRect(); seek((e.clientX - r.left + box.current.scrollLeft) / px) }} onWheel={e => { if (e.ctrlKey) setZ(Math.max(fit, Math.min(300, px * (e.deltaY < 0 ? 1.2 : .83)))) }}>
    <div className="in" style={{ width: W }}>{ticks.map(x => <span className="tk" key={x} style={{ left: x * px + 4 }}>{time(x)}</span>)}<canvas ref={cv} />
      {!voice && d.doc.segments.filter(s => vis(s.start, s.end)).map(s => { const g = drag?.id === s.id && drag.mode !== 'dub' ? drag : null, a = s.start + (g && g.mode !== 'r' ? g.dx : 0), b = s.end + (g && g.mode !== 'l' ? g.dx : 0), c = d.doc.speakers.find(k => k.id === s.speaker)?.color
        return <div key={s.id} dir="auto" className={`bl ${sel === s.id ? 'on' : ''} ${lang ? '' : 'dub'}`} style={{ '--c': c, left: a * px, width: Math.max(4, (b - a) * px - 2), top: 74 }} onPointerDown={e => { const r = e.currentTarget.getBoundingClientRect(); start(e, s, e.clientX - r.left < 7 ? 'l' : r.right - e.clientX < 7 ? 'r' : 'move') }} onPointerMove={move} onPointerUp={() => end(s)}>{(b - a) * px > 40 && s.text}</div> })}
      {lang && d.doc.segments.map(s => { const x = T[s.id], f = x?.fit; if (!f || !vis(f.start, f.start + f.dur)) return null; const dx = drag?.id === s.id && drag.mode === 'dub' ? drag.dx : 0; return <div key={'d' + s.id} dir="auto" className={`bl dub ${sel === s.id ? 'on' : ''} ${f.over > .3 ? 'bad' : ''}`} style={{ '--c': d.doc.speakers.find(k => k.id === s.speaker)?.color, left: (f.start + dx) * px, width: Math.max(4, f.dur * px - 2), top: 106 }} onPointerDown={e => start(e, s, 'dub')} onPointerMove={move} onPointerUp={() => end(s)}>{f.dur * px > 40 && x.text}</div> })}
      <div className="hd" style={{ left: now * px }} /></div></div>
    <div style={{ position: 'absolute', right: 10, top: 6, display: 'flex', background: 'var(--s2)', borderRadius: 20 }}><button type="button" className="ibtn" style={{ width: 30, height: 30 }} aria-label={t('Zoom out')} title={t('Zoom out')} onClick={() => setZ(Math.max(fit, px / 1.5))}>−</button><button type="button" className="ibtn" style={{ width: 30, height: 30 }} aria-label={t('Zoom in')} title={t('Zoom in')} onClick={() => setZ(Math.min(300, px * 1.5))}>+</button></div></div>
}
