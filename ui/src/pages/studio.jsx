import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { about, api, attempt, file, go, native, onEvent, time, toast, useStore } from '../api'
import { Act, Button, Chip, Empty, Field, IconBtn, Langs, Menu, Modal, Pick, Ring, Sample, Seg, Tile } from '../ui'
import { Icon } from '../icons'
import { t } from '../i18n'
import { KINDS } from './home'
import Panel from './panel'
import ExportDialog from './export'
import Timeline from './timeline'
import Clips from './clips'

export const FLAGS = { unclear: 'Hard to hear', speaker: 'Unsure who speaks', timing: 'Too long for its slot', fast: 'Spoken fast', unstable: 'Voice may have slipped', numbers: 'Check the numbers', untranslated: 'Not translated', long: 'Long translation', short: 'Very short translation' }
export const SOUND = { noise: 'Noisy', music: 'Music underneath', echo: 'Echo', overlap: 'People overlap', clipping: 'Distorted', quiet: 'Very quiet' }
const problems = (s, x) => [...(s.flags || []).filter(f => FLAGS[f]), ...((x?.flags) || []).filter(f => f !== 'fast' || !x.flags.includes('timing'))]

/** Video and dubbed track as one player. The dubbed mix follows the picture. */
function usePlayer(d, lang) {
  const v = useRef(null), a = useRef(null), [now, setNow] = useState(0), [on, setOn] = useState(false), off = d?.doc.trim?.[0] || 0
  const dub = d?.stale[lang]?.mix_file, picture = !!d?.doc.source, stop = useRef(null)
  const main = () => picture ? v.current : a.current
  const at = () => { const m = main(); return m ? m.currentTime - (picture ? off : 0) : 0 }
  const seek = useCallback(x => { x = Math.max(0, x); if (v.current) v.current.currentTime = x + off; if (a.current && a.current.src) a.current.currentTime = x; stop.current = null; setNow(x) }, [off])
  const play = useCallback(async (yes, until) => { const m = main(); if (!m) return; stop.current = until ?? null; if (yes) { try { if (a.current && dub && picture) { a.current.currentTime = at(); a.current.play().catch(() => { }) } await m.play() } catch { } } else { m.pause(); a.current?.pause() } }, [dub, picture, off])
  useEffect(() => {
    let r; const f = () => { const m = main(); if (m) { const x = at(); setNow(o => Math.abs(o - x) > .02 ? x : o); setOn(!m.paused); if (picture && dub && a.current && !m.paused) { if (Math.abs(a.current.currentTime - x) > .15) a.current.currentTime = x; if (a.current.paused && !a.current.ended) a.current.play().catch(() => { }) } if (picture && a.current && m.paused && !a.current.paused) a.current.pause(); if (stop.current && x >= stop.current) { m.pause(); stop.current = null } } r = requestAnimationFrame(f) }
    f(); return () => cancelAnimationFrame(r)
  }, [dub, picture, off])
  return { v, a, now, on, seek, play, dub, picture }
}

function Caption({ cues, now, st, box }) {
  const c = cues?.find(x => now >= x.s && now < x.e); if (!c || !box) return null
  const k = Math.min(box.w, box.h) / 1080, w = st.outline_width * k
  const op = Math.round(st.box_opacity * 255).toString(16).padStart(2, '0')
  return <div className="cap" dir="auto" style={{ top: `${st.position * 100}%`, fontFamily: `"${st.font}"`, fontSize: st.size * k, fontWeight: st.bold ? 700 : 400, fontStyle: st.italic ? 'italic' : 'normal', color: st.color, paintOrder: 'stroke fill', WebkitTextStroke: st.box ? 0 : `${w * 2}px ${st.outline}` }}><span style={st.box ? { background: st.box_color + op } : undefined}>{c.text}</span></div>
}

function Line({ s, x, prev, d, lang, two, on, now, pick, op, play, last }) {
  const sp = d.doc.speakers.find(k => k.id === s.speaker) || { name: '', color: '#888' }, bad = problems(s, x), voice = d.kind === 'voiceover', ref = useRef(), src = useRef(), first = prev?.speaker !== s.speaker, sound = on ? (s.flags || []).filter(f => SOUND[f]) : []
  const [a, setA] = useState(s.text), [b, setB] = useState(x?.text || '')
  useEffect(() => setA(s.text), [s.text]); useEffect(() => setB(x?.text || ''), [x?.text])
  useEffect(() => { if (on || now) ref.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }) }, [on, now])
  const split = () => { const el = src.current, n = a.slice(0, el?.selectionStart ?? 0).trim().split(/\s+/).filter(Boolean).length; op('split', { id: s.id, word: n || Math.ceil(s.words.length / 2) }) }
  const again = async (type, args) => { await op('retry', { lang, ids: [s.id], ...args }); attempt(() => api(`/projects/${d.id}/run`, { type, params: { langs: [lang], ids: [s.id] }, priority: 5 })) }
  const fix = [s.words.length > 1 && !voice && { label: t('Split at cursor'), icon: 'split', run: split }, !last && { label: t('Merge with next'), icon: 'merge', run: () => op('merge', { id: s.id }) },
    lang && lang !== d.doc.lang && { label: t('Translate again'), icon: 'wand', run: () => again(d.kind === 'subtitles' ? 'subtitles' : 'speech', { what: 'text' }) }, x?.audio && { label: t('Record a new take'), icon: 'retry', run: () => again('speech') },
    '-', ...d.doc.speakers.map(k => ({ label: t(k.name), on: k.id === s.speaker, run: () => op('segment', { id: s.id, speaker: k.id }) })), { label: t('New speaker'), icon: 'plus', run: async () => { const r = await op('speaker_add', {}); if (r?.result) op('segment', { id: s.id, speaker: r.result }) } }, '-', { label: t('Delete line'), icon: 'trash', danger: 1, run: () => op('delete', { id: s.id }) }]
  return <div ref={ref} className={`ln ${on ? 'on' : ''} ${now ? 'now' : ''} ${first ? 'first' : ''}`} onClick={() => pick(s)}>
    <time dir="ltr" style={first ? { paddingTop: '1.75rem' } : undefined}>{voice ? '' : time(s.start)}</time>
    <div style={{ minWidth: 0 }}>{first && <div className="who" style={{ '--c': sp.color }}><span className="dot" /><bdi>{t(sp.name)}</bdi></div>}
      <div className="tx">{(two || !lang || voice) && <textarea ref={src} className={lang && !voice ? 'src' : ''} dir="auto" rows={1} aria-label={t('Original text')} value={a} onChange={e => setA(e.target.value)} onBlur={() => a.trim() !== s.text && op('segment', { id: s.id, text: a })} />}
        {lang && lang !== d.doc.lang && <textarea dir="auto" rows={1} aria-label={t('Translation')} placeholder={t('No translation yet')} value={b} onChange={e => setB(e.target.value)} onBlur={() => b.trim() !== (x?.text || '') && op('translation', { lang, id: s.id, text: b })} />}</div>
      {bad.length + sound.length > 0 && <div className="fls">{bad.map(f => <span key={f} className="fl"><Icon n="warn" s={14} fill />{t(FLAGS[f] || f)}</span>)}{sound.map(f => <span key={f} className="fl audio">{t(SOUND[f])}</span>)}</div>}
      {on && x?.fit && <LineTiming {...{ s, x, lang, op }} />}</div>
    <span className="ops" onClick={e => e.stopPropagation()}>{!voice && d.audio_file && <IconBtn n="play" fill s={14} label={t('Play original')} onClick={() => play(s)} />}{x?.audio && <Sample icon={16} url={file(d.id, x.audio.file)} label={t('Play the new voice')} />}{bad.length > 0 && <IconBtn n="check" s={15} label={t('Mark as checked')} onClick={() => { op('segment', { id: s.id, reviewed: true }); if (lang && x) op('translation', { lang, id: s.id, reviewed: true }) }} />}<Menu label={t('More')} items={fix} /></span>
  </div>
}
const Step = ({ label, value, down, up, onDown, onUp }) => <span className="stp">{label} <IconBtn n="minus" s={11} label={down} onClick={onDown} /><b dir="ltr">{value}</b><IconBtn n="plus" s={11} label={up} onClick={onUp} /></span>
function LineTiming({ s, x, lang, op }) {
  const set = p => op('translation', { lang, id: s.id, ...p }), v = x.volume || 0
  return <div className="tune" onClick={e => e.stopPropagation()}><Step label={t('Speed')} value={x.fit.rate.toFixed(2) + '×'} down={t('Slower')} up={t('Faster')} onDown={() => set({ speed: Math.max(.7, x.fit.rate - .05) })} onUp={() => set({ speed: Math.min(1.6, x.fit.rate + .05) })} />
    <Step label={t('Starts')} value={x.fit.start.toFixed(1) + ' s'} down={t('Earlier')} up={t('Later')} onDown={() => set({ offset: (x.offset || 0) - .1 })} onUp={() => set({ offset: (x.offset || 0) + .1 })} />
    <Step label={t('Volume')} value={`${v > 0 ? '+' : ''}${v} dB`} down={t('Quieter')} up={t('Louder')} onDown={() => set({ volume: v - 1 })} onUp={() => set({ volume: v + 1 })} />{(x.speed || x.offset || x.volume) ? <Button kind="sm ghost" onClick={() => set({ speed: 0, offset: 0, volume: 0 })}>{t('Reset')}</Button> : null}</div>
}

const Stages = ({ job }) => <div className="stages">{(job.stages || []).filter(s => s.name !== 'review' || s.s !== 'done').map((s, i) => <div key={i} className={s.s}>{s.s === 'done' ? <Icon n="done" s={17} fill /> : s.s === 'run' ? <span className="spin" /> : <i />}<span>{t(s.label || s.name)}{s.lang ? ` (${s.lang.toUpperCase()})` : ''}</span>{s.s === 'done' && s.secs > 1 && <small className="num">{time(s.secs)}</small>}{s.s === 'run' && s.p > 0 && <small className="num">{Math.round(s.p * 100)}%</small>}</div>)}</div>
export function JobView({ job }) {
  const act = a => attempt(() => api(`/jobs/${job.id}/${a}`, {})), bad = job.status === 'failed'
  return <div className="busy">{bad ? <Icon n="warn" s={56} /> : <Ring p={job.progress} />}<h2>{t(bad ? 'This stopped before it finished' : { paused: 'Paused', scheduled: 'Scheduled', queued: 'Waiting in line' }[job.status] || 'Working on it')}</h2>
    {job.error && <p>{job.error}</p>}{job.status === 'scheduled' && <p>{new Date(job.scheduled * 1000).toLocaleString()}</p>}{!bad && <p dir="auto" className="clip" style={{ minHeight: '1.5em', width: 'min(460px,90%)', margin: 'auto' }}>{job.detail || (job.status === 'running' && job.eta != null ? `${t(about(job.eta))} ${t('left')}` : '')}</p>}<Stages job={job} />
    <div className="acts"><Button onClick={() => act('cancel')}>{t('Cancel')}</Button>{['running', 'queued', 'scheduled'].includes(job.status) && <Button onClick={() => act('pause')}>{t('Pause')}</Button>}{['paused', 'scheduled'].includes(job.status) && <Button kind="pri" onClick={() => act('resume')}>{t('Continue')}</Button>}{bad && <Button kind="pri" onClick={() => act('retry')}>{t('Try again')}</Button>}</div></div>
}

function Find({ d, lang, op, onClose }) {
  const [a, setA] = useState(''), [b, setB] = useState('')
  return <Modal title={t('Find and replace')} onClose={onClose} foot={<Act kind="pri" disabled={!a} run={async () => { const r = await op('replace', { find: a, replace: b, lang: lang === d.doc.lang ? null : lang }); toast(`${r?.result || 0} ${t('lines changed')}`, 'good') }}>{t('Replace all')}</Act>}><Field label={t('Find')}><input dir="auto" data-focus value={a} onChange={e => setA(e.target.value)} /></Field><Field label={t('Replace with')}><input dir="auto" value={b} onChange={e => setB(e.target.value)} /></Field></Modal>
}
function Versions({ d, onClose }) {
  const [v, set] = useState(null), load = () => api(`/projects/${d.id}/versions`).then(set); useEffect(() => { load() }, [])
  const act = (action, version) => api(`/projects/${d.id}/version`, { action, version })
  return <Modal title={t('Version history')} onClose={onClose} foot={<Act kind="pri" run={async () => { await act('save'); load() }}>{t('Save a version now')}</Act>}>{v?.length ? <section className="group"><div className="card">{v.map(x => <div className="field row" key={x.id}><span className="lbl">{t(x.label)}<small>{new Date(x.created * 1000).toLocaleString()}</small></span><span className="acts"><Act kind="sm" run={async () => { await act('restore', x.id); onClose() }} ok={t('Version restored')}>{t('Restore')}</Act>{!x.auto && <IconBtn n="trash" label={t('Delete')} s={17} onClick={async () => { await act('delete', x.id); load() }} />}</span></div>)}</div></section> : <p>{t('DubStudio saves versions while you edit. None yet.')}</p>}</Modal>
}
function LangsDialog({ d, op, run, onClose }) {
  const [v, set] = useState(d.doc.targets), add = v.filter(x => !d.doc.targets.includes(x))
  return <Modal title={t('Languages')} onClose={onClose} foot={<Act kind="pri" run={async () => { await op('targets', { targets: v }); if (add.length) await run(add); onClose() }}>{t(add.length ? 'Add and process' : 'Save')}</Act>}><Langs value={v} source={d.kind === 'voiceover' ? undefined : d.doc.lang} onChange={set} /><p>{t('Removing a language hides it. Its translation is kept in case you add it back.')}</p></Modal>
}
/** The whole voiceover as plain text, in the same form it was typed: a name starts a new speaker, an empty line is a longer pause. */
const scriptOf = doc => { let who = null; const many = doc.speakers.length > 1; return doc.segments.map(s => { const n = many && s.speaker !== who ? `${doc.speakers.find(k => k.id === s.speaker)?.name}: ` : ''; const gap = who === null ? '' : n ? '\n' : ' '; who = s.speaker; return gap + n + s.text + (s.pause >= .9 ? '\n' : '') }).join('').replace(/\n +/g, '\n').trim() }
function Script({ d, onSaved, onClose }) {
  const [v, set] = useState(() => scriptOf(d.doc))
  return <Modal title={t('Edit script')} wide onClose={onClose} foot={<Act kind="pri" disabled={!v.trim()} run={async () => { await api(`/projects/${d.id}/script`, { script: v }); onClose(); await onSaved() }}>{t('Save and update speech')}</Act>}><Field label={t('Your script')} hint={t('Start a line with a name and a colon to add another speaker, for example "Sara: Hello".')}><textarea dir="auto" data-focus style={{ minHeight: 280 }} value={v} onChange={e => set(e.target.value)} /></Field><p>{t('Sentences you leave as they are keep their recording.')}</p></Modal>
}

export default function Studio({ route }) {
  const id = route.id, langs = useStore(s => s.boot.langs), jobs = useStore(s => s.jobs).filter(j => j.project === id), [d, setD] = useState(null), [err, setErr] = useState(''), [lang, setL] = useState(null), [sel, setSel] = useState(null)
  const [side, setSide] = useState(() => localStorage.inspector !== 'off'), [dlg, setDlg] = useState(null), [only, setOnly] = useState(false), [two, setTwo] = useState(true), [cues, setCues] = useState(null), [bad, setBad] = useState(null), [box, setBox] = useState(null), [q, setQ] = useState(''), wrap = useRef(), timer = useRef()
  const load = useCallback(() => api('/projects/' + id).then(x => { setD(x); setErr(''); return x }, e => setErr(e.message)), [id])
  useEffect(() => { load().then(x => { if (x) { setL(l => l ?? x.doc.targets[0] ?? x.doc.lang); const s = x.doc.segments.find(s => s.id === route.tab); if (s) setSel(s.id) } }) }, [id])
  useEffect(() => onEvent(m => { if ((m.type === 'project' && m.id === id) || (['done', 'failed', 'review'].includes(m.type) && m.project === id)) { clearTimeout(timer.current); timer.current = setTimeout(load, 180) } }), [id])
  const p = usePlayer(d, lang), doc = d?.doc, isDub = lang && doc && (d.kind === 'voiceover' || lang !== doc.lang)
  const op = useCallback((name, args) => attempt(async () => { const r = await api(`/projects/${id}/op`, { op: name, args }); await load(); return r }), [id])
  const run = (ls, type) => api(`/projects/${id}/run`, { type: type || (d.kind === 'subtitles' ? 'subtitles' : doc.segments.some(s => doc.tr[ls?.[0]]?.[s.id]?.audio) ? 'speech' : d.kind === 'voiceover' ? 'voiceover' : 'dub'), params: ls ? { langs: ls } : {}, priority: 3 })
  useEffect(() => { if (d && lang && doc.segments.length) api(`/projects/${id}/cues?lang=${lang}`).then(setCues, () => setCues(null)) }, [d?.rev, lang])
  useEffect(() => { const el = wrap.current; if (!el) return; const f = () => setBox({ w: el.clientWidth, h: el.clientHeight }), o = new ResizeObserver(f); o.observe(el); f(); return () => o.disconnect() }, [d?.id, bad, !!doc?.segments.length])
  const cur = doc?.segments.findLast?.(s => { const f = isDub && doc.tr[lang]?.[s.id]?.fit; return p.now >= (f ? f.start : s.start) - .02 }), pick = s => { setSel(s.id); const f = isDub && p.dub && doc.tr[lang]?.[s.id]?.fit; if (!p.on) p.seek(f ? f.start : s.start) }
  const orig = useRef()
  const playLine = s => { p.play(false); const a = orig.current; if (!a || !d.audio_file) return; a.currentTime = s.start; a.ontimeupdate = () => a.currentTime >= s.end && a.pause(); a.play() }
  const undo = back => attempt(async () => { const r = await api(`/projects/${id}/undo`, { back }); r.changed ? await load() : toast(t(back ? 'Nothing to undo' : 'Nothing to redo')) })
  useEffect(() => {
    const f = ({ detail: { id: k, e } }) => {
      if (!doc) return; const i = doc.segments.findIndex(s => s.id === sel), to = n => doc.segments[n] && pick(doc.segments[n])
      const m = { play: () => p.play(!p.on), prev: () => to(Math.max(0, i - 1)), next: () => to(i + 1), back5: () => p.seek(p.now - 5), fwd5: () => p.seek(p.now + 5), merge: () => sel && op('merge', { id: sel }), export: () => setDlg('export'), undo: () => undo(true), redo: () => undo(false), find: () => setDlg('find') }[k]
      if (m) { e.preventDefault(); m() }
    }
    addEventListener('studio-key', f); return () => removeEventListener('studio-key', f)
  })
  const back = () => d?.kind === 'shorts' && route.tab ? go('project', id) : go('library')
  if (err) return <Empty icon="warn" title={err}><Button onClick={() => go('library')}>{t('All projects')}</Button></Empty>
  if (!d) return <div className="busy"><span className="spin" /></div>
  const job = jobs.find(j => ['running', 'review', 'queued', 'paused', 'scheduled', 'failed'].includes(j.status)), voice = d.kind === 'voiceover', st = d.settings.subtitles, T = doc.tr[lang] || {}, stale = d.stale[lang] || { text: [], audio: [] }
  const busy = job && ['running', 'queued'].includes(job.status), spoken = voice || Object.values(T).some(x => x.audio), need = isDub ? new Set([...stale.text, ...(spoken ? stale.audio : [])]).size : 0
  const open = s => problems(s, T[s.id]).length && !s.reviewed && !T[s.id]?.reviewed, trouble = doc.segments.filter(open).length, list = doc.segments.filter(s => (!only || open(s)) && (!q || (s.text + ' ' + (T[s.id]?.text || '')).toLowerCase().includes(q.toLowerCase())))
  const dur = doc.source ? (doc.trim ? doc.trim[1] - doc.trim[0] : doc.media.duration || 0) : Math.max(1, ...Object.values(T).map(x => x.fit ? x.fit.start + x.fit.dur : 0)), has = doc.segments.length > 0, clips = d.kind === 'shorts' && route.tab !== 'edit'
  const names = [...(doc.lang && !voice ? [[doc.lang, `${langs[doc.lang]?.native || doc.lang} (${t('Original')})`]] : []), ...doc.targets.map(k => [k, langs[k].native])], idx = doc.segments.findIndex(s => s.id === (sel || cur?.id)), step = n => doc.segments[idx + n] && pick(doc.segments[idx + n])
  const bar = <header className="tb"><IconBtn n="back" label={t('Back')} onClick={back} /><input className="name" dir="auto" key={d.name} defaultValue={d.name} aria-label={t('Project name')} onBlur={e => e.target.value.trim() && e.target.value !== d.name && attempt(() => api(`/projects/${id}/meta`, { name: e.target.value.trim() }))} onKeyDown={e => e.key === 'Enter' && e.target.blur()} /><span className="drag" />
    {has && names.length > 0 && (names.length > 3 ? <Pick label={t('Language')} value={lang} options={names} onChange={setL} /> : <Seg label={t('Language')} value={lang} options={names} onChange={setL} />)}{has && <IconBtn n="plus" label={t('Languages')} onClick={() => setDlg('langs')} />}<span className="drag" />
    {has && <><IconBtn n="undo" label={t('Undo')} onClick={() => undo(true)} /><IconBtn n="redo" label={t('Redo')} onClick={() => undo(false)} /></>}<IconBtn n="history" label={t('Version history')} onClick={() => setDlg('versions')} />{has && !clips && <IconBtn n="sliders" label={t('Show or hide settings')} on={side} onClick={() => { localStorage.inspector = side ? 'off' : 'on'; setSide(!side) }} />}{has && !clips && <Button kind="pri" onClick={() => setDlg('export')}>{t('Export')}</Button>}</header>
  const dialogs = <>{dlg === 'export' && <ExportDialog d={d} lang={lang} onClose={() => setDlg(null)} />}{dlg === 'versions' && <Versions d={d} onClose={() => setDlg(null)} />}{dlg === 'find' && <Find {...{ d, lang, op }} onClose={() => setDlg(null)} />}{dlg === 'script' && <Script d={d} onSaved={() => run(doc.targets, 'voiceover')} onClose={() => setDlg(null)} />}{dlg === 'langs' && <LangsDialog {...{ d, op, run }} onClose={() => setDlg(null)} />}</>
  if (!d.source_ok) return <div className="studio">{bar}<Empty icon="film" title={t('The original file has moved')} text={<bdi dir="ltr">{doc.source.path}</bdi>}><Act kind="pri" run={async () => { const [x] = await native.pickFiles(); if (x) { await api(`/projects/${id}/relink`, { path: x }); load() } }}>{t('Find the file')}</Act></Empty><span /></div>
  if (!has) return <div className="studio">{bar}{job ? <JobView job={job} /> : <Empty icon={KINDS[d.kind].icon} title={t(voice ? 'Write something to voice' : 'Ready when you are')}>{voice ? <Button kind="pri" onClick={() => op('add', { text: t('Your first line') })}>{t('Add a line')}</Button> : <Act kind="pri" run={() => api(`/projects/${id}/run`, { type: d.kind })}>{t('Start')}</Act>}</Empty>}<span />{dialogs}</div>
  if (clips) return <div className="studio">{bar}{busy && !doc.clips.length ? <JobView job={job} /> : <Clips {...{ d, op, lang, job }} />}<span />{dialogs}</div>
  const video = p.picture && doc.media.video, ar = video ? doc.media.width / doc.media.height : 1
  return <div className="studio">{bar}
    <div className={`body ${side ? '' : 'wide'}`}>
      <section className="pane view">
        <div className="stage">{video ? <div className="player" ref={wrap} style={{ aspectRatio: ar, width: `min(100cqw, ${ar * 100}cqh)` }}><video ref={p.v} src={bad || file(id, 'source')} muted={!!(isDub && p.dub)} preload="auto" playsInline onError={() => !bad && attempt(async () => setBad((await api(`/projects/${id}/proxy`, {})).url))} onClick={() => p.play(!p.on)} /><Caption cues={cues} now={p.now} st={st} box={box} /></div> : <Tile n={KINDS[d.kind].icon} color={KINDS[d.kind].color} s={112} />}</div>
        {p.picture && !doc.media.video && <video ref={p.v} src={file(id, 'source')} muted={!!(isDub && p.dub)} style={{ display: 'none' }} />}
        <audio ref={p.a} src={isDub && p.dub ? file(id, p.dub) : undefined} preload="auto" /><audio ref={orig} src={d.audio_file ? file(id, d.audio_file) : undefined} preload="none" />
        <div className="trans" dir="ltr"><time>{time(p.now)}</time><div className="mid"><IconBtn n="prev" fill label={t('Previous line')} onClick={() => step(-1)} /><button type="button" className="ibtn playb" title={t(p.on ? 'Pause' : 'Play')} aria-label={t(p.on ? 'Pause' : 'Play')} onClick={() => p.play(!p.on)}><Icon n={p.on ? 'pause' : 'play'} s={20} fill /></button><IconBtn n="skip" fill label={t('Next line')} onClick={() => step(1)} /></div><time>{time(dur)}</time></div>
        <div className="alerts">
          {busy && <div className="note"><span className="spin" /><p>{t(job.stages?.find(s => s.s === 'run')?.label || 'Waiting in line')} · {Math.round(job.progress * 100)}%{job.eta != null && ` · ${t(about(job.eta))} ${t('left')}`}</p><Button kind="sm" onClick={() => attempt(() => api(`/jobs/${job.id}/pause`, {}))}>{t('Pause')}</Button></div>}
          {job?.status === 'paused' && <div className="note"><Icon n="pause" fill /><p>{t('Processing is paused.')}</p><Act kind="sm pri" run={() => api(`/jobs/${job.id}/resume`, {})}>{t('Continue')}</Act></div>}
          {job?.status === 'review' && <div className="note"><Icon n="eye" s={22} /><p>{t('Check the translation. Speech is generated when you approve.')}</p><Act kind="pri" run={() => api(`/jobs/${job.id}/approve`, {})}>{t('Approve and continue')}</Act></div>}
          {job?.status === 'failed' && <div className="note bad"><Icon n="warn" s={20} fill /><p>{job.error}</p><Act kind="sm" run={() => api(`/jobs/${job.id}/retry`, {})}>{t('Try again')}</Act></div>}
          {!busy && isDub && need > 0 && job?.status !== 'review' && <div className="note"><Icon n="retry" /><p>{need} {t(need === 1 ? 'line needs an update' : 'lines need an update')}</p><Act kind="sm pri" run={() => run([lang])}>{t('Update')}</Act></div>}
          {!busy && isDub && need === 0 && spoken && !p.dub && stale.mix !== undefined && <div className="note"><Icon n="retry" /><p>{t('Timing or sound settings changed.')}</p><Act kind="sm pri" run={() => run([lang], 'speech')}>{t('Update')}</Act></div>}
          {!busy && isDub && d.kind === 'subtitles' && !spoken && need === 0 && <div className="note"><Icon n="voice" /><p>{t('Want this spoken too?')}</p><Act kind="sm" run={() => run([lang], 'dub')}>{t('Dub it')}</Act></div>}</div>
      </section>
      <section className={`pane script ${two && isDub && !voice ? 'two' : ''}`}>
        <div className="find"><input type="search" dir="auto" className="grow" placeholder={t('Search lines')} aria-label={t('Search lines')} value={q} onChange={e => setQ(e.target.value)} />{(trouble > 0 || only) && <Chip on={only} onClick={() => setOnly(!only)}>{t('To check')}<span className="num">{trouble}</span></Chip>}
          {isDub && !voice && <IconBtn n="columns" label={t('Show the original next to the translation')} on={two} onClick={() => setTwo(!two)} />}
          <Menu label={t('More')} items={[voice && { label: t('Edit script'), icon: 'pencil', run: () => setDlg('script') }, { label: t('Find and replace'), icon: 'search', run: () => setDlg('find') }, isDub && lang !== doc.lang && { label: t('Translate everything again'), icon: 'wand', run: async () => { await op('retry', { lang, ids: doc.segments.map(s => s.id), what: 'text' }); attempt(() => run([lang])) } }, spoken && { label: t('Voice everything again'), icon: 'voice', run: async () => { await op('retry', { lang, ids: doc.segments.map(s => s.id) }); attempt(() => run([lang])) } }]} /></div>
        <div className="lines">{list.map((s, i) => <Line key={s.id} {...{ s, d, two, op, pick }} prev={list[i - 1]} x={isDub ? T[s.id] : null} lang={isDub ? lang : null} on={sel === s.id} now={p.on && cur?.id === s.id} play={playLine} last={s === doc.segments[doc.segments.length - 1]} />)}{!list.length && <Empty icon={only ? 'done' : 'search'} title={t(only ? 'Everything is checked' : 'No matching lines')} />}
          {voice && <Button icon="plus" kind="ghost" onClick={() => op('add', { text: t('New line'), after: doc.segments[doc.segments.length - 1].id })}>{t('Add a line')}</Button>}</div>
      </section>
      {side && <Panel {...{ d, lang, op, isDub, spoken, load, now: p.now, run }} />}
    </div>
    <Timeline {...{ d, lang: isDub ? lang : null, dur, now: p.now, seek: p.seek, sel, pick, op }} />{dialogs}
  </div>
}
