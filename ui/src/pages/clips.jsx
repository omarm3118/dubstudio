import { useEffect, useRef, useState } from 'react'
import { api, attempt, file, go, time, useStore } from '../api'
import { Act, Button, Empty, IconBtn, Langs, Modal, Pick, Slider, Select, Text, Toggle } from '../ui'
import { Icon } from '../icons'
import { t } from '../i18n'
import ExportDialog from './export'

function Clip({ d, c, op, onExport, onDub }) {
  const v = useRef(), [on, set] = useState(false), off = d.doc.trim?.[0] || 0, [edit, setE] = useState(false), max = d.doc.trim ? d.doc.trim[1] - off : d.doc.media.duration, [a, b] = c.aspect.split(':')
  const cam = useRef(null)
  useEffect(() => { // look where the export will look
    let live = true, r; cam.current = null
    if (d.doc.media.video && c.track) api(`/projects/${d.id}/camera`, { start: c.start, end: c.end, aspect: c.aspect }).then(x => { if (live) cam.current = x }, () => { })
    const f = () => { const m = v.current, k = cam.current; if (m && k?.at.length) { const p = k.at[Math.max(0, Math.min(k.at.length - 1, Math.floor((m.currentTime - off - c.start) * k.fps)))]; m.style.objectPosition = `${p[0]}% ${p[1]}%` } else if (m) m.style.objectPosition = ''; r = requestAnimationFrame(f) }
    f(); return () => { live = false; cancelAnimationFrame(r) }
  }, [c.start, c.end, c.aspect, c.track])
  const save = p => op('clip', { id: c.id, ...p }), words = d.doc.segments.filter(s => s.end > c.start && s.start < c.end)
  const toggle = () => { const m = v.current; if (m.paused) { if (m.currentTime < c.start + off || m.currentTime >= c.end + off - .1) m.currentTime = c.start + off; m.play() } else m.pause() }
  const media = { ref: v, onPlay: () => set(true), onPause: () => set(false), onTimeUpdate: e => e.target.currentTime >= c.end + off && e.target.pause() }, r = a / b
  return <article className="clipc">{d.doc.media.video ? <div className="stagec"><div className="player" style={{ aspectRatio: r, width: `min(100%, ${336 * r}px)` }} onClick={toggle}><video {...media} preload="metadata" src={`${file(d.id, 'source')}#t=${c.start + off}`} style={{ width: '100%', height: '100%', objectFit: 'cover' }} /></div></div> : <audio {...media} src={file(d.id, 'source')} />}
    <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}><Text value={c.title} aria-label={t('Title')} onSave={title => save({ title })} /><span className="rank" title={t('How likely this clip is to hold attention, out of 100')}>{c.score}</span></div><small dir="auto">{c.reason}</small>
    <div className="acts" style={{ gap: 2, flexWrap: 'nowrap' }}><IconBtn n={on ? 'pause' : 'play'} fill label={t(on ? 'Pause' : 'Play')} onClick={toggle} /><small className="num grow" dir="ltr">{time(c.start)} – {time(c.end)}</small><IconBtn n="sliders" label={t('Adjust')} on={edit} aria-expanded={edit} onClick={() => setE(!edit)} /><IconBtn n="trash" s={17} label={t('Remove clip')} onClick={() => op('clip_delete', { id: c.id })} /><Button kind="sm" onClick={onDub}>{t('Dub')}</Button><span style={{ width: 4 }} /><Button kind="sm pri" onClick={() => onExport(c)}>{t('Export')}</Button></div>
    {edit && <section className="group"><div className="card"><Slider label={t('Start')} min={Math.max(0, c.start - 30)} max={c.end - 3} step={.1} value={c.start} format={x => x.toFixed(1) + ' s'} onChange={start => save({ start })} /><Slider label={t('End')} min={c.start + 3} max={Math.min(max, c.end + 30)} step={.1} value={c.end} format={x => x.toFixed(1) + ' s'} onChange={end => save({ end })} /><Select label={t('Shape')} value={c.aspect} onChange={aspect => save({ aspect })} options={[['9:16', '9:16'], ['4:5', '4:5'], ['1:1', '1:1'], ['16:9', '16:9']]} /><Toggle label={t('Follow the person speaking')} value={c.track} onChange={track => save({ track })} /><div><Button kind="sm" onClick={() => words.length && save({ start: Math.max(0, words[0].start - .15), end: words[words.length - 1].end + .25 })}>{t('Snap to whole sentences')}</Button></div></div></section>}</article>
}
export default function Clips({ d, op, lang, job }) {
  const [ex, setEx] = useState(null), [dub, setDub] = useState(false), [v, setV] = useState(d.doc.targets), [len, setLen] = useState([20, 60])
  const again = () => api(`/projects/${d.id}/run`, { type: 'shorts', params: { again: true, length: len } })
  return <div className="pane"><div className="page"><div className="sec" style={{ marginTop: 6 }}><h2>{d.doc.clips.length} {t('clips, best first')}</h2><Button kind="ghost" onClick={() => go('project', d.id, 'edit')}>{t('Edit transcript')}</Button><Pick label={t('Clip length')} value={len.join('-')} onChange={x => setLen(x.split('-').map(Number))} options={[['10-30', t('Up to 30 s')], ['20-60', t('20 to 60 s')], ['45-90', t('45 to 90 s')], ['60-180', t('1 to 3 min')]]} /><Act run={again}>{t('Find again')}</Act></div>
    {job && ['running', 'queued'].includes(job.status) && <div className="note" style={{ marginBottom: 16 }}><span className="spin" /><p>{t(job.stages?.find(s => s.s === 'run')?.label || 'Waiting in line')} · {Math.round(job.progress * 100)}%</p></div>}{job?.status === 'failed' && <div className="note bad" style={{ marginBottom: 16 }}><Icon n="warn" fill /><p>{job.error}</p></div>}
    {d.doc.clips.length ? <div className="clips">{d.doc.clips.map(c => <Clip key={c.id} {...{ d, c, op }} onExport={setEx} onDub={() => setDub(true)} />)}</div> : <Empty icon="shorts" title={t('No clips yet')} text={t('Try another clip length.')} />}</div>
    {ex && <ExportDialog d={d} clip={ex} lang={lang} onClose={() => setEx(null)} />}
    {dub && <Modal title={t('Dub the clips')} onClose={() => setDub(false)} foot={<Act kind="pri" disabled={!v.length} run={async () => { await op('targets', { targets: v }); await api(`/projects/${d.id}/run`, { type: 'dub' }); setDub(false) }}>{t('Start')}</Act>}><p>{t('The whole recording is dubbed once, then every clip can be exported in these languages.')}</p><Langs value={v} source={d.doc.lang} onChange={setV} /></Modal>}</div>
}
