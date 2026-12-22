import { useEffect, useState } from 'react'
import { about, api, attempt, bytes, file, get, go, native, time, toast, useStore } from '../api'
import { Act, Art, Button, Empty, Field, IconBtn, Langs, Modal, Pattern, Seg, Select, Slider, Text, Toggle } from '../ui'
import { t } from '../i18n'
import { ProjectCard } from './library'

export const KINDS = {
  dub: { art: 'dub', color: '#ff4b2b', title: 'Dub a video', text: 'Any language, natural voices' },
  subtitles: { art: 'subtitles', color: '#12bf83', title: 'Add subtitles', text: 'Captions in any language' },
  voiceover: { art: 'voiceover', color: '#ffb800', title: 'Voice a script', text: 'Type it, hear it spoken' },
  shorts: { art: 'shorts', color: '#9a78ff', title: 'Find short clips', text: 'The best moments, vertical' },
}
const accept = ['mp4', 'mov', 'mkv', 'webm', 'avi', 'm4v', 'mp3', 'wav', 'm4a', 'aac', 'flac', 'ogg', 'opus']
export async function createDrop(paths, open, kind = 'dub') {
  const items = []
  for (const path of paths) { const r = await attempt(() => api('/inspect', { path })); if (r?.package) { const p = await attempt(() => api('/unpack', { path }), t('Project imported')); if (p) go('project', p.id) } else if (r) items.push(r) }
  if (items.length) open({ kind, items })
}

export default function Home() {
  const projects = useStore(s => s.projects)?.filter(p => !p.deleted) || [], [url, set] = useState('')
  const paste = async () => { const r = await api('/inspect', { url: url.trim() }); set(''); window.openCreate({ kind: 'dub', items: r.playlist ? r.items : [r] }) }
  return <div className="page">
    <section className="hero"><div><h1>{t('Make every voice at home everywhere.')}</h1><p>{t('Translate, dub and caption your videos. Everything runs on this computer, so nothing is uploaded.')}</p>
      <div className="drop"><input dir="ltr" value={url} onChange={e => set(e.target.value)} placeholder={t('Paste a YouTube link')} aria-label={t('Paste a YouTube link')} onKeyDown={e => e.key === 'Enter' && url && document.getElementById('go').click()} />{url ? <Act id="go" run={paste}>{t('Open')}</Act> : <Button icon="plus" onClick={async () => { const f = await native.pickFiles(accept); f.length && createDrop(f, window.openCreate) }}>{t('Choose files')}</Button>}</div></div><img src="/art/hero.webp" alt="" draggable="false" /></section>
    <section className="kinds">{Object.entries(KINDS).map(([k, v], i) => <button key={k} className="kind" style={{ '--a': v.color }} onClick={() => window.openCreate({ kind: k })}><Pattern v={i} /><Art n={v.art} size={180} /><b>{t(v.title)}</b><span>{t(v.text)}</span></button>)}</section>
    <div className="head"><h2 style={{ marginInlineEnd: 'auto' }}>{t('Recent')}</h2>{projects.length > 8 && <Button kind="ghost sm" onClick={() => go('library')}>{t('All projects')}</Button>}</div>
    {projects.length ? <div className="grid">{projects.slice(0, 8).map(p => <ProjectCard key={p.id} p={p} />)}</div> : <Empty title={t('Your projects will appear here')} text={t('Drop a video anywhere in this window to begin.')} />}
  </div>
}

function Trim({ item, onChange }) {
  const d = item.duration, [a, b] = item.trim || [0, d]
  return <div className="stack" style={{ gap: 4 }}><Slider label={t('Start')} min={0} max={d} step={.5} value={a} format={time} onChange={v => onChange(v < b - 2 ? [v, b] : [Math.max(0, b - 2), b])} /><Slider label={t('End')} min={0} max={d} step={.5} value={b} format={time} onChange={v => onChange(v > a + 2 ? [a, v] : [a, Math.min(d, a + 2)])} /></div>
}

export function Create({ kind: k0, items: i0 = [], onClose }) {
  const boot = useStore(s => s.boot), s = boot.settings, v = KINDS[k0]
  const [items, setItems] = useState(i0), [kind, setKind] = useState(k0), [targets, setT] = useState(s.targets), [src, setSrc] = useState('auto'), [voices, setV] = useState('narrator'), [ok, setOk] = useState(false), [who, setWho] = useState('')
  const [review, setR] = useState(s.review), [url, setUrl] = useState(''), [trim, setTrim] = useState(-1), [est, setE] = useState(null), [presets, setP] = useState([]), [preset, usePreset] = useState(''), [len, setLen] = useState('20-60'), [script, setScript] = useState(''), [name, setName] = useState(''), [lang, setLang] = useState(s.ui.language === 'ar' ? 'ar' : 'en')
  useEffect(() => { api('/presets').then(setP) }, [])
  const total = items.reduce((n, i) => n + (i.trim ? i.trim[1] - i.trim[0] : i.duration || 0), 0)
  useEffect(() => { if (total && kind !== 'voiceover') api('/projects/new/estimate', { kind, duration: total, targets: Math.max(1, targets.length), narrated: voices === 'narrator' }).then(setE, () => { }) }, [total, targets.length, kind, voices])
  const addFiles = async () => createDrop(await native.pickFiles(accept), x => setItems(o => [...o, ...x.items]), kind)
  const addUrl = async () => { const r = await api('/inspect', { url: url.trim() }); setItems(o => [...o, ...(r.playlist ? r.items : [r])]); setUrl('') }
  const start = async at => {
    if (kind === 'voiceover') { const r = await api('/voiceover', { name, script, lang, targets: targets.filter(x => x !== lang) }); await api(`/projects/${r.id}/run`, { type: 'voiceover' }); onClose(); return go('project', r.id) }
    const base = presets.find(p => p.id === preset)?.settings || {}
    const settings = { ...base, source_lang: src, review, voice: { ...base.voice, mode: voices } }
    const r = await api('/projects', { items, kind, targets: kind === 'shorts' ? [] : targets, settings, at, consent: voices === 'clone' ? { voice: ok, who } : null, params: kind === 'shorts' ? { length: len.split('-').map(Number) } : {} })
    onClose(); at ? toast(t('Scheduled for tonight'), 'good') : null; r.ids.length > 1 ? go('queue') : go('project', r.ids[0])
  }
  const ready = kind === 'voiceover' ? script.trim() : items.length && (kind === 'shorts' || kind === 'subtitles' || targets.length) && (kind !== 'dub' || voices !== 'clone' || ok)
  return <Modal title={t(v.title)} accent={v.color} wide onClose={onClose} foot={<>{est && kind !== 'voiceover' && <span className="mut" style={{ marginInlineEnd: 'auto' }}>{t('Takes')} {t(about(est.seconds))}, {t('uses')} {bytes(est.bytes)}{est.bytes > est.free && <b style={{ color: 'var(--red)' }}> {t('Not enough free space')}</b>}</span>}
    {kind !== 'voiceover' && <Act kind="ghost" icon="moon" disabled={!ready} run={() => start('tonight')}>{t('Tonight')}</Act>}<Act kind="pri" disabled={!ready} run={() => start()}>{t(kind === 'voiceover' ? 'Create voiceover' : 'Start')}</Act></>}>
    {kind === 'voiceover' ? <>
      <Field label={t('Your script')} hint={t('Start a line with a name and a colon to add another speaker, for example "Sara: Hello".')}><textarea dir="auto" autoFocus style={{ minHeight: 210 }} value={script} onChange={e => setScript(e.target.value)} /></Field>
      <Select label={t('The script is written in')} value={lang} onChange={setLang} options={Object.entries(boot.langs).filter(([, l]) => l.narrate).map(([c, l]) => [c, l.native])} />
      <Field label={t('Also speak it in')} hint={t('Optional. DubStudio translates the script first.')}><Langs value={targets.filter(x => x !== lang)} source={lang} need="narrate" onChange={setT} /></Field>
      <Field label={t('Name')} row><input dir="auto" value={name} onChange={e => setName(e.target.value)} /></Field></> : <>
      {items.map((it, i) => <div className="note" key={i}><div style={{ flex: 1, minWidth: 0 }}><b dir="auto" style={{ display: 'block', overflow: 'hidden', textOverflow: 'ellipsis' }}>{it.title}</b><small>{time(it.trim ? it.trim[1] - it.trim[0] : it.duration)}{it.height ? `, ${it.width}×${it.height}` : ''}</small></div>{it.duration > 4 && <Button kind="sm" icon="cut" onClick={() => setTrim(trim === i ? -1 : i)}>{t('Trim')}</Button>}<IconBtn n="close" label={t('Remove')} onClick={() => setItems(items.filter((_, j) => j !== i))} />{trim === i && <div style={{ flexBasis: '100%' }}><Trim item={it} onChange={x => setItems(items.map((y, j) => j === i ? { ...y, trim: x } : y))} /></div>}</div>)}
      <div className="acts"><Button icon="plus" onClick={addFiles}>{t(items.length ? 'Add more files' : 'Choose files')}</Button><input dir="ltr" style={{ flex: 1, minWidth: 220 }} placeholder={t('or paste a YouTube link')} aria-label={t('Paste a YouTube link')} value={url} onChange={e => setUrl(e.target.value)} />{url && <Act kind="pri" run={addUrl}>{t('Add')}</Act>}</div>
      {kind !== 'shorts' && <Field label={t(kind === 'dub' ? 'Dub into' : 'Translate subtitles into')} hint={kind === 'subtitles' ? t('Leave empty to caption the original language only.') : undefined}><Langs value={targets} source={src} onChange={setT} /></Field>}
      {kind === 'shorts' && <Field label={t('Clip length')}><Seg label={t('Clip length')} value={len} onChange={setLen} options={[['10-30', t('Up to 30 s')], ['20-60', t('20 to 60 s')], ['45-90', t('45 to 90 s')], ['60-180', t('1 to 3 min')]]} /></Field>}
      {kind === 'dub' && <><Field label={t('Voices')}><Seg label={t('Voices')} value={voices} onChange={setV} options={[['narrator', t('Use narrators')], ['clone', t('Keep the original voices')]]} /></Field>
        {voices === 'clone' && <div className="note"><Toggle label={t('I have permission from everyone who speaks')} hint={t('Voices are cloned only on this computer. Cloning someone without their consent may be illegal.')} value={ok} onChange={setOk} />{ok && <input placeholder={t('Who gave permission? (optional)')} aria-label={t('Who gave permission? (optional)')} value={who} onChange={e => setWho(e.target.value)} />}</div>}
        <Toggle label={t('Let me check the translation first')} hint={t('Pauses before any speech is generated.')} value={review} onChange={setR} /></>}
      <Select label={t('Spoken language')} value={src} onChange={setSrc} options={[['auto', t('Detect automatically')], ...Object.entries(boot.langs).map(([c, l]) => [c, l.native])]} />
      {presets.length > 0 && <Select label={t('Preset')} value={preset} onChange={usePreset} options={[['', t('None')], ...presets.map(p => [p.id, p.name])]} />}</>}
  </Modal>
}
