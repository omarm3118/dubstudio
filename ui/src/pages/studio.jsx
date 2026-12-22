import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { about, ago, api, attempt, bytes, file, go, loadProjects, native, onEvent, time, toast, useStore } from '../api'
import { Act, Art, Bar, Button, Chip, Confirm, Empty, IconBtn, Langs, Menu, Modal, Sample, Seg, Select, Toggle } from '../ui'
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

function Line({ s, x, i, d, lang, two, on, now, pick, op, play, last }) {
  const sp = d.doc.speakers.find(k => k.id === s.speaker) || { name: '', color: '#888' }, bad = problems(s, x), voice = d.kind === 'voiceover', ref = useRef(), src = useRef()
  const [a, setA] = useState(s.text), [b, setB] = useState(x?.text || '')
  useEffect(() => setA(s.text), [s.text]); useEffect(() => setB(x?.text || ''), [x?.text])
  useEffect(() => { if (on) ref.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }) }, [on])
  const split = () => { const el = src.current, n = a.slice(0, el?.selectionStart ?? 0).trim().split(/\s+/).filter(Boolean).length; op('split', { id: s.id, word: n || Math.ceil(s.words.length / 2) }) }
  const fix = [s.words.length > 1 && !voice && { label: t('Split at cursor'), icon: 'split', run: split }, !last && { label: t('Merge with next'), icon: 'merge', run: () => op('merge', { id: s.id }) },
    lang && { label: t('Translate again'), icon: 'wand', run: async () => { await op('retry', { lang, ids: [s.id], what: 'text' }); attempt(() => api(`/projects/${d.id}/run`, { type: d.kind === 'subtitles' ? 'subtitles' : 'speech', params: { langs: [lang], ids: [s.id] }, priority: 5 })) } },
    x?.audio && { label: t('Record a new take'), icon: 'redo', run: async () => { await op('retry', { lang, ids: [s.id] }); attempt(() => api(`/projects/${d.id}/run`, { type: 'speech', params: { langs: [lang], ids: [s.id] }, priority: 5 })) } },
    '-', ...d.doc.speakers.map(k => ({ label: t(k.name), on: k.id === s.speaker, run: () => op('segment', { id: s.id, speaker: k.id }) })), { label: t('New speaker'), icon: 'plus', run: async () => { const r = await op('speaker_add', {}); if (r?.result) op('segment', { id: s.id, speaker: r.result }) } }, '-', { label: t('Delete line'), icon: 'trash', danger: 1, run: () => op('delete', { id: s.id }) }]
  return <div ref={ref} className={`ln ${on ? 'on' : ''} ${now ? 'now' : ''}`} style={{ '--c': sp.color }} onClick={() => pick(s)}>
    <div className="hd"><b dir="auto">{t(sp.name)}</b>{!voice && <span>{time(s.start)}</span>}{bad.map(f => <span key={f} className="fl">{t(FLAGS[f] || f)}</span>)}{on && (s.flags || []).filter(f => SOUND[f]).map(f => <span key={f} className="fl audio">{t(SOUND[f])}</span>)}
      <span className="ops">{!voice && <IconBtn n="play" s={16} label={t('Play original')} onClick={e => { e.stopPropagation(); play(s, false) }} />}{x?.audio && <Take pid={d.id} f={x.audio.file} />}{bad.length > 0 && <IconBtn n="check" s={16} label={t('Mark as checked')} onClick={e => { e.stopPropagation(); op('segment', { id: s.id, reviewed: true }); if (lang && x) op('translation', { lang, id: s.id, reviewed: true }) }} />}<Menu label={t('More')} items={fix} /></span></div>
    <div className="tx">{(two || !lang || voice) && <textarea ref={src} className={lang && !voice ? 'src' : ''} dir="auto" rows={1} aria-label={t('Original text')} value={a} onChange={e => setA(e.target.value)} onBlur={() => a.trim() !== s.text && op('segment', { id: s.id, text: a })} />}
      {lang && lang !== d.doc.lang && <textarea dir="auto" rows={1} aria-label={t('Translation')} placeholder={t('No translation yet')} value={b} onChange={e => setB(e.target.value)} onBlur={() => b.trim() !== (x?.text || '') && op('translation', { lang, id: s.id, text: b })} />}</div>
    {on && x?.fit && <LineTiming {...{ s, x, lang, op }} />}
  </div>
}
function Take({ pid, f }) { return <span onClick={e => e.stopPropagation()}><Sample small url={file(pid, f)} label={t('New')} /></span> }
function LineTiming({ s, x, lang, op }) {
  const set = p => op('translation', { lang, id: s.id, ...p })
  return <div className="acts" style={{ fontSize: '.88rem', color: 'var(--mut)' }}><span>{t('Speed')} {(x.fit.rate).toFixed(2)}×</span><IconBtn n="back" s={15} label={t('Slower')} onClick={() => set({ speed: Math.max(.7, x.fit.rate - .05) })} /><IconBtn n="next" s={15} label={t('Faster')} onClick={() => set({ speed: Math.min(1.6, x.fit.rate + .05) })} />
    <span>{t('Starts')} {time(x.fit.start)}</span><IconBtn n="back" s={15} label={t('Earlier')} onClick={() => set({ offset: (x.offset || 0) - .1 })} /><IconBtn n="next" s={15} label={t('Later')} onClick={() => set({ offset: (x.offset || 0) + .1 })} />
    <span>{t('Volume')} {(x.volume || 0) > 0 ? '+' : ''}{x.volume || 0} dB</span><IconBtn n="back" s={15} label={t('Quieter')} onClick={() => set({ volume: (x.volume || 0) - 1 })} /><IconBtn n="next" s={15} label={t('Louder')} onClick={() => set({ volume: (x.volume || 0) + 1 })} />{(x.speed || x.offset || x.volume) ? <Button kind="sm ghost" onClick={() => set({ speed: 0, offset: 0, volume: 0 })}>{t('Reset')}</Button> : null}</div>
}

function Stages({ job }) { return <div className="stages">{(job.stages || []).filter(s => s.name !== 'review' || s.s !== 'done').map((s, i) => <div key={i} className={s.s}><i /><span>{t(s.label || s.name)}{s.lang ? ` (${s.lang.toUpperCase()})` : ''}</span>{s.s === 'done' && s.secs > 1 && <small>{time(s.secs)}</small>}{s.s === 'run' && s.p > 0 && <small>{Math.round(s.p * 100)}%</small>}</div>)}</div> }
export function JobView({ job, kind }) {
  const act = a => attempt(() => api(`/jobs/${job.id}/${a}`, {}))
  return <div className="busy" style={{ '--a': KINDS[kind].color }}><Art n={job.status === 'failed' ? 'empty' : KINDS[kind].art} size={210} /><h2>{t(job.status === 'failed' ? 'This stopped before it finished' : job.status === 'paused' ? 'Paused' : job.status === 'scheduled' ? 'Scheduled' : job.status === 'queued' ? 'Waiting in line' : 'Working on it')}</h2>
    {job.error && <p>{job.error}</p>}{job.status === 'scheduled' && <p>{new Date(job.scheduled * 1000).toLocaleString()}</p>}<div style={{ width: 'min(480px,100%)' }}><Bar p={job.progress} label={t('Progress')} /><small style={{ display: 'flex', justifyContent: 'space-between', marginTop: 6 }}><span>{Math.round(job.progress * 100)}%</span><span>{job.status === 'running' && job.eta != null ? `${t(about(job.eta))} ${t('left')}` : ''}</span></small></div>
    {job.detail && <p dir="auto" style={{ minHeight: '1.5em' }}>{job.detail}</p>}<Stages job={job} />
    <div className="acts">{['running', 'queued', 'scheduled'].includes(job.status) && <Button icon="pause" onClick={() => act('pause')}>{t('Pause')}</Button>}{['paused', 'scheduled'].includes(job.status) && <Button kind="pri" icon="play" onClick={() => act('resume')}>{t('Continue')}</Button>}{job.status === 'failed' && <Button kind="pri" icon="redo" onClick={() => act('retry')}>{t('Try again')}</Button>}<Button kind="ghost" onClick={() => act('cancel')}>{t('Cancel')}</Button></div></div>
}

function Find({ d, lang, op, onClose }) {
  const [a, setA] = useState(''), [b, setB] = useState('')
  return <Modal title={t('Find and replace')} onClose={onClose} foot={<Act kind="pri" disabled={!a} run={async () => { const r = await op('replace', { find: a, replace: b, lang: lang === d.doc.lang ? null : lang }); toast(`${r?.result || 0} ${t('lines changed')}`, 'good') }}>{t('Replace all')}</Act>}><input dir="auto" autoFocus aria-label={t('Find')} placeholder={t('Find')} value={a} onChange={e => setA(e.target.value)} /><input dir="auto" aria-label={t('Replace with')} placeholder={t('Replace with')} value={b} onChange={e => setB(e.target.value)} /></Modal>
}
function Versions({ d, onClose }) {
  const [v, set] = useState(null), load = () => api(`/projects/${d.id}/versions`).then(set); useEffect(() => { load() }, [])
  const act = (action, version) => api(`/projects/${d.id}/version`, { action, version })
  return <Modal title={t('Version history')} onClose={onClose} foot={<Act kind="pri" run={async () => { await act('save'); load() }}>{t('Save a version now')}</Act>}>{v?.length ? v.map(x => <div className="field row" key={x.id}><span className="lbl">{t(x.label)}<small>{new Date(x.created * 1000).toLocaleString()}</small></span><span className="acts"><Act kind="sm" run={async () => { await act('restore', x.id); onClose() }} ok={t('Version restored')}>{t('Restore')}</Act>{!x.auto && <IconBtn n="trash" label={t('Delete')} s={17} onClick={async () => { await act('delete', x.id); load() }} />}</span></div>) : <p>{t('DubStudio saves versions while you edit. None yet.')}</p>}</Modal>
}
function LangsDialog({ d, op, run, onClose }) {
  const [v, set] = useState(d.doc.targets), add = v.filter(x => !d.doc.targets.includes(x))
  return <Modal title={t('Languages')} onClose={onClose} foot={<Act kind="pri" run={async () => { await op('targets', { targets: v }); if (add.length) await run(add); onClose() }}>{t(add.length ? 'Add and process' : 'Save')}</Act>}><Langs value={v} source={d.kind === 'voiceover' ? undefined : d.doc.lang} onChange={set} /><p>{t('Removing a language hides it. Its translation is kept in case you add it back.')}</p></Modal>
}

export default function Studio({ route }) {
  const id = route.id, langs = useStore(s => s.boot.langs), jobs = useStore(s => s.jobs).filter(j => j.project === id), [d, setD] = useState(null), [err, setErr] = useState(''), [lang, setL] = useState(null), [sel, setSel] = useState(null)
  const [dlg, setDlg] = useState(null), [only, setOnly] = useState(false), [two, setTwo] = useState(true), [cues, setCues] = useState(null), [bad, setBad] = useState(null), [box, setBox] = useState(null), [q, setQ] = useState(''), wrap = useRef(), timer = useRef()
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
  const playLine = (s) => { p.play(false); const a = orig.current; if (!a || !d.audio_file) return; a.currentTime = s.start; a.ontimeupdate = () => a.currentTime >= s.end && a.pause(); a.play() }
  const undo = back => attempt(async () => { const r = await api(`/projects/${id}/undo`, { back }); r.changed ? await load() : toast(t(back ? 'Nothing to undo' : 'Nothing to redo')) })
  useEffect(() => {
    const f = ({ detail: { id: k, e } }) => {
      if (!doc) return; const i = doc.segments.findIndex(s => s.id === sel), to = n => doc.segments[n] && pick(doc.segments[n])
      const m = { play: () => p.play(!p.on), prev: () => to(Math.max(0, i - 1)), next: () => to(i + 1), back5: () => p.seek(p.now - 5), fwd5: () => p.seek(p.now + 5), merge: () => sel && op('merge', { id: sel }), export: () => setDlg('export'), undo: () => undo(true), redo: () => undo(false), find: () => setDlg('find') }[k]
      if (m) { e.preventDefault(); m() }
    }
    addEventListener('studio-key', f); return () => removeEventListener('studio-key', f)
  })
  if (err) return <Empty title={err}><Button onClick={() => go('library')}>{t('All projects')}</Button></Empty>
  if (!d) return <div className="busy"><span className="spin" /></div>
  const job = jobs.find(j => ['running', 'review', 'queued', 'paused', 'scheduled', 'failed'].includes(j.status)), voice = d.kind === 'voiceover', st = d.settings.subtitles, T = doc.tr[lang] || {}, stale = d.stale[lang] || { text: [], audio: [] }
  const busy = job && ['running', 'queued'].includes(job.status), spoken = voice || Object.values(T).some(x => x.audio), need = isDub ? new Set([...stale.text, ...(spoken ? stale.audio : [])]).size : 0
  const list = doc.segments.filter(s => (!only || (problems(s, T[s.id]).length && !s.reviewed && !T[s.id]?.reviewed)) && (!q || (s.text + ' ' + (T[s.id]?.text || '')).toLowerCase().includes(q.toLowerCase()))), trouble = doc.segments.filter(s => problems(s, T[s.id]).length && !s.reviewed && !T[s.id]?.reviewed).length
  const dur = doc.source ? (doc.trim ? doc.trim[1] - doc.trim[0] : doc.media.duration || 0) : Math.max(1, ...Object.values(T).map(x => x.fit ? x.fit.start + x.fit.dur : 0))
  const bar = <header className="top"><IconBtn n="back" label={t('Back')} onClick={() => history.length > 1 ? history.back() : go('home')} /><input className="name" dir="auto" key={d.name} defaultValue={d.name} aria-label={t('Project name')} onBlur={e => e.target.value.trim() && e.target.value !== d.name && attempt(() => api(`/projects/${id}/meta`, { name: e.target.value.trim() }))} onKeyDown={e => e.key === 'Enter' && e.target.blur()} />
    <div className="chips">{doc.lang && !voice && doc.segments.length > 0 && <Chip on={lang === doc.lang} onClick={() => setL(doc.lang)}>{langs[doc.lang]?.native || doc.lang}<span>{t('Original')}</span></Chip>}{doc.targets.map(k => <Chip key={k} on={lang === k} onClick={() => setL(k)}>{langs[k].native}</Chip>)}{doc.segments.length > 0 && <IconBtn n="plus" label={t('Languages')} onClick={() => setDlg('langs')} />}</div><span className="grow" />
    <IconBtn n="history" label={t('Version history')} onClick={() => setDlg('versions')} />{doc.segments.length > 0 && <Button kind="pri" icon="up" onClick={() => setDlg('export')}>{t('Export')}</Button>}</header>
  const dialogs = <>{dlg === 'export' && <ExportDialog d={d} lang={lang} onClose={() => setDlg(null)} />}{dlg === 'versions' && <Versions d={d} onClose={() => setDlg(null)} />}{dlg === 'find' && <Find {...{ d, lang, op }} onClose={() => setDlg(null)} />}{dlg === 'langs' && <LangsDialog {...{ d, op, run }} onClose={() => setDlg(null)} />}</>
  const accent = { '--a': KINDS[d.kind].color }
  if (!d.source_ok) return <div className="studio" style={accent}>{bar}<Empty title={t('The original file has moved')} text={doc.source.path}><Act kind="pri" run={async () => { const [x] = await native.pickFiles(); if (x) { await api(`/projects/${id}/relink`, { path: x }); load() } }}>{t('Find the file')}</Act></Empty><span /></div>
  if (!doc.segments.length) return <div className="studio" style={accent}>{bar}{job ? <JobView job={job} kind={d.kind} /> : <Empty art={KINDS[d.kind].art} title={t(voice ? 'Write something to voice' : 'Ready when you are')}>{voice ? <Button kind="pri" onClick={() => op('add', { text: t('Your first line') })}>{t('Add a line')}</Button> : <Act kind="pri" run={() => api(`/projects/${id}/run`, { type: d.kind })}>{t('Start')}</Act>}</Empty>}<span />{dialogs}</div>
  if (d.kind === 'shorts' && route.tab !== 'edit') return <div className="studio" style={accent}>{bar}{busy && !doc.clips.length ? <JobView job={job} kind="shorts" /> : <Clips {...{ d, op, lang, load, job }} />}<span />{dialogs}</div>
  return <div className="studio" style={accent}>{bar}
    <div className="body">
      <section className="pane">
        {p.picture && doc.media.video && <div className="player" ref={wrap}><video ref={p.v} src={bad || file(id, 'source')} muted={!!(isDub && p.dub)} preload="auto" playsInline onError={() => !bad && attempt(async () => setBad((await api(`/projects/${id}/proxy`, {})).url))} onClick={() => p.play(!p.on)} /><Caption cues={cues} now={p.now} st={st} box={box} /></div>}
        {p.picture && !doc.media.video && <video ref={p.v} src={file(id, 'source')} muted={!!(isDub && p.dub)} style={{ display: 'none' }} />}
        {!doc.media.video && <div className="card" style={{ display: 'grid', placeItems: 'center', background: 'var(--a)' }}><Art n={KINDS[d.kind].art} size={170} float={p.on} /></div>}
        <audio ref={p.a} src={isDub && p.dub ? file(id, p.dub) : undefined} preload="auto" /><audio ref={orig} src={d.audio_file ? file(id, d.audio_file) : undefined} preload="none" />
        <div className="trans"><IconBtn n={p.on ? 'pause' : 'play'} label={t(p.on ? 'Pause' : 'Play')} on onClick={() => p.play(!p.on)} /><time dir="ltr">{time(p.now)} / {time(dur)}</time>{isDub && !p.dub && spoken && <small>{t('Update to hear the new version')}</small>}</div>
        {busy && <div className="note"><span className="spin" /><p>{t(job.stages?.find(s => s.s === 'run')?.label || 'Waiting in line')} · {Math.round(job.progress * 100)}%{job.eta != null && ` · ${t(about(job.eta))} ${t('left')}`}</p><Button kind="sm" onClick={() => attempt(() => api(`/jobs/${job.id}/pause`, {}))}>{t('Pause')}</Button></div>}
        {job?.status === 'paused' && <div className="note"><p>{t('Processing is paused.')}</p><Act kind="sm pri" run={() => api(`/jobs/${job.id}/resume`, {})}>{t('Continue')}</Act></div>}
        {job?.status === 'review' && <div className="note warn"><p>{t('Check the translation. Speech is generated when you approve.')}</p><Act kind="pri" icon="check" run={() => api(`/jobs/${job.id}/approve`, {})}>{t('Approve and continue')}</Act></div>}
        {job?.status === 'failed' && <div className="note bad"><p>{job.error}</p><Act kind="sm" icon="redo" run={() => api(`/jobs/${job.id}/retry`, {})}>{t('Try again')}</Act></div>}
        {!busy && isDub && need > 0 && job?.status !== 'review' && <div className="note"><p>{need} {t(need === 1 ? 'line needs an update' : 'lines need an update')}</p><Act kind="pri" icon="redo" run={() => run([lang])}>{t('Update')}</Act></div>}
        {!busy && isDub && need === 0 && spoken && !p.dub && stale.mix !== undefined && <div className="note"><p>{t('Timing or sound settings changed.')}</p><Act kind="pri" icon="redo" run={() => run([lang], 'speech')}>{t('Update')}</Act></div>}
        {!busy && isDub && d.kind === 'subtitles' && !spoken && need === 0 && <div className="note" style={{ marginTop: 10 }}><p>{t('Want this spoken too?')}</p><Act kind="sm" run={() => run([lang], 'dub')}>{t('Dub it')}</Act></div>}
        {d.kind === 'shorts' && <Button icon="back" onClick={() => go('project', id)}>{t('Back to clips')}</Button>}
      </section>
      <section className={`pane ${two && isDub && !voice ? 'two' : ''}`}>
        <div className="acts" style={{ marginBottom: 14 }}><input type="search" dir="auto" style={{ flex: '1 1 130px', width: 0 }} placeholder={t('Search lines')} aria-label={t('Search lines')} value={q} onChange={e => setQ(e.target.value)} />{trouble > 0 && <Chip on={only} color="var(--yellow)" onClick={() => setOnly(!only)}>{t('To check')}<span>{trouble}</span></Chip>}{only && !trouble && <Chip on onClick={() => setOnly(false)}>{t('Show all')}</Chip>}
          {isDub && !voice && <IconBtn n="eye" label={t('Show the original next to the translation')} on={two} onClick={() => setTwo(!two)} />}<IconBtn n="redo" s={18} label={t('Redo')} onClick={() => undo(false)} /><span style={{ transform: 'scaleX(-1)' }}><IconBtn n="redo" s={18} label={t('Undo')} onClick={() => undo(true)} /></span>
          <Menu label={t('More')} items={[{ label: t('Find and replace'), icon: 'search', run: () => setDlg('find') }, isDub && lang !== doc.lang && { label: t('Translate everything again'), icon: 'wand', run: async () => { await op('retry', { lang, ids: doc.segments.map(s => s.id), what: 'text' }); attempt(() => run([lang])) } }, spoken && { label: t('Voice everything again'), icon: 'voice', run: async () => { await op('retry', { lang, ids: doc.segments.map(s => s.id) }); attempt(() => run([lang])) } }]} /></div>
        <div className="lines">{list.map((s, i) => <Line key={s.id} {...{ s, i, d, two, op, pick }} x={isDub ? T[s.id] : null} lang={isDub ? lang : null} on={sel === s.id} now={p.on && cur?.id === s.id} play={playLine} last={s === doc.segments[doc.segments.length - 1]} />)}{!list.length && <Empty art="done" title={t(only ? 'Everything is checked' : 'No matching lines')} />}
          {voice && <Button icon="plus" kind="ghost" onClick={() => op('add', { text: t('New line'), after: doc.segments[doc.segments.length - 1].id })}>{t('Add a line')}</Button>}</div>
      </section>
      <Panel {...{ d, lang, op, isDub, spoken, load, now: p.now, run }} />
    </div>
    <Timeline {...{ d, lang: isDub ? lang : null, dur, now: p.now, seek: p.seek, sel, pick, op }} />{dialogs}
  </div>
}
