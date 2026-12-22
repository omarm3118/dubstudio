import { useEffect, useState } from 'react'
import { about, api, attempt, bytes, go, native, time, toast, useStore } from '../api'
import { Act, Button, Field, IconBtn, Langs, Menu, Modal, Part, Seg, Select, Slider, Tile, Toggle, Toolbar } from '../ui'
import { Icon } from '../icons'
import { t } from '../i18n'
import { ProjectCard } from './library'

export const KINDS = {
  dub: { icon: 'dub', color: '#0a7aff', title: 'Dub a video', text: 'With natural voices' },
  subtitles: { icon: 'subtitles', color: '#f08a00', title: 'Add subtitles', text: 'Captions in any language' },
  voiceover: { icon: 'voice', color: '#e5284f', title: 'Voice a script', text: 'Type it, hear it spoken' },
  shorts: { icon: 'shorts', color: '#8944ab', title: 'Find short clips', text: 'The best moments, vertical' },
}
export const kindMenu = () => Object.entries(KINDS).map(([kind, k]) => ({ label: t(k.title), icon: k.icon, run: () => window.openCreate({ kind }) }))
const accept = ['mp4', 'mov', 'mkv', 'webm', 'avi', 'm4v', 'mp3', 'wav', 'm4a', 'aac', 'flac', 'ogg', 'opus']
export async function createDrop(paths, open, kind = 'dub') {
  const items = []
  for (const path of paths) { const r = await attempt(() => api('/inspect', { path })); if (r?.package) { const p = await attempt(() => api('/unpack', { path }), t('Project imported')); if (p) go('project', p.id) } else if (r) items.push(r) }
  if (items.length) open({ kind, items })
}

export default function Home() {
  const projects = (useStore(s => s.projects) || []).filter(p => !p.deleted), [url, set] = useState('')
  const paste = async () => { const r = await api('/inspect', { url: url.trim() }); set(''); window.openCreate({ kind: 'dub', items: r.playlist ? r.items : [r] }) }
  const choose = async () => { const f = await native.pickFiles(accept); f.length && createDrop(f, window.openCreate) }
  return <><Toolbar title=""><Menu label={t('New project')} icon="plus" s={20} items={kindMenu()} /></Toolbar><div className="page narrow">
    <div className="lead" style={{ paddingTop: 0 }}><h1>{t('Your voice, in every language.')}</h1><p>{t('Dub, caption and voice your videos. Everything stays on this computer.')}</p></div>
    <section className="well"><Icon n="film" s={44} /><h2>{t('Drop a video here')}</h2>
      <div className="pick"><input dir="ltr" value={url} onChange={e => set(e.target.value)} placeholder={t('or paste a YouTube link')} aria-label={t('Paste a YouTube link')} onKeyDown={e => e.key === 'Enter' && url && document.getElementById('go').click()} />{url ? <Act id="go" kind="pri" run={paste}>{t('Continue')}</Act> : <Button kind="pri" onClick={choose}>{t('Choose files')}</Button>}</div></section>
    <section className="kinds">{Object.entries(KINDS).map(([k, v]) => <button key={k} className="kind" onClick={() => window.openCreate({ kind: k })}><Tile n={v.icon} color={v.color} s={38} /><span><b>{t(v.title)}</b><small>{t(v.text)}</small></span></button>)}</section>
    {projects.length > 0 && <><div className="sec"><h2>{t('Recent')}</h2>{projects.length > 8 && <Button kind="ghost" onClick={() => go('library')}>{t('Show all')}</Button>}</div><div className="grid">{projects.slice(0, 8).map(p => <ProjectCard key={p.id} p={p} />)}</div></>}
  </div></>
}

function Trim({ item, onChange }) {
  const d = item.duration, [a, b] = item.trim || [0, d]
  return <><Slider label={t('Start')} min={0} max={d} step={.5} value={a} format={time} onChange={v => onChange(v < b - 2 ? [v, b] : [Math.max(0, b - 2), b])} /><Slider label={t('End')} min={0} max={d} step={.5} value={b} format={time} onChange={v => onChange(v > a + 2 ? [a, v] : [a, Math.min(d, a + 2)])} /></>
}

export function Create({ kind, items: i0 = [], onClose }) {
  const boot = useStore(s => s.boot), s = boot.settings, v = KINDS[kind]
  const [items, setItems] = useState(i0), [targets, setT] = useState(s.targets), [src, setSrc] = useState('auto'), [voices, setV] = useState('narrator'), [ok, setOk] = useState(false), [who, setWho] = useState('')
  const [review, setR] = useState(s.review), [url, setUrl] = useState(''), [trim, setTrim] = useState(-1), [est, setE] = useState(null), [presets, setP] = useState([]), [preset, usePreset] = useState(''), [len, setLen] = useState('20-60'), [script, setScript] = useState(''), [name, setName] = useState(''), [lang, setLang] = useState(s.ui.language === 'ar' ? 'ar' : 'en')
  useEffect(() => { api('/presets').then(setP, () => { }) }, [])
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
  return <Modal title={t(v.title)} tile={<Tile n={v.icon} color={v.color} s={28} />} wide onClose={onClose} foot={<>{est && total > 0 && kind !== 'voiceover' && <small style={{ marginInlineEnd: 'auto' }}>{t('Takes')} {t(about(est.seconds))}, {t('uses')} {bytes(est.bytes)}{est.bytes > est.free && <b className="err"> {t('Not enough free space')}</b>}</small>}
    {kind !== 'voiceover' && <Act icon="moon" disabled={!ready} run={() => start('tonight')}>{t('Tonight')}</Act>}<Act kind="pri" disabled={!ready} run={() => start()}>{t(kind === 'voiceover' ? 'Create voiceover' : 'Start')}</Act></>}>
    {kind === 'voiceover' ? <>
      <Field label={t('Your script')} hint={t('Start a line with a name and a colon to add another speaker, for example "Sara: Hello".')}><textarea dir="auto" data-focus style={{ minHeight: 190 }} value={script} onChange={e => setScript(e.target.value)} /></Field>
      <Part label={t('Also speak it in')} hint={t('Optional. DubStudio translates the script first.')}><Langs value={targets.filter(x => x !== lang)} source={lang} need="narrate" onChange={setT} /></Part>
      <section className="group"><div className="card"><Select label={t('The script is written in')} value={lang} onChange={setLang} options={Object.entries(boot.langs).filter(([, l]) => l.narrate).map(([c, l]) => [c, l.native])} /><Field label={t('Name')} row><input dir="auto" value={name} placeholder={t('Optional')} onChange={e => setName(e.target.value)} /></Field></div></section></> : <>
      <section className="group"><div className="card">{items.map((it, i) => <div key={i}><div className="field row"><Icon n="film" s={20} /><span className="lbl grow"><b dir="auto" className="clip" style={{ display: 'block' }}>{it.title}</b><small dir="ltr" style={{ display: 'inline-block' }}>{time(it.trim ? it.trim[1] - it.trim[0] : it.duration)}{it.height ? `, ${it.width}×${it.height}` : ''}</small></span><span style={{ display: 'flex' }}>{it.duration > 4 && <IconBtn n="cut" label={t('Trim')} on={trim === i} onClick={() => setTrim(trim === i ? -1 : i)} />}<IconBtn n="close" s={15} label={t('Remove')} onClick={() => setItems(items.filter((_, j) => j !== i))} /></span></div>{trim === i && <Trim item={it} onChange={x => setItems(items.map((y, j) => j === i ? { ...y, trim: x } : y))} />}</div>)}
        <div style={{ display: 'flex', gap: 8 }}><input dir="ltr" placeholder={t('Paste a YouTube link')} aria-label={t('Paste a YouTube link')} value={url} onChange={e => setUrl(e.target.value)} onKeyDown={e => e.key === 'Enter' && url && document.getElementById('add').click()} />{url ? <Act id="add" kind="pri" run={addUrl}>{t('Add')}</Act> : <Button onClick={addFiles}>{t(items.length ? 'Add more files' : 'Choose files')}</Button>}</div></div></section>
      {kind !== 'shorts' && <Part label={t(kind === 'dub' ? 'Dub into' : 'Translate subtitles into')} hint={kind === 'subtitles' ? t('Leave empty to caption the original language only.') : undefined}><Langs value={targets} source={src} onChange={setT} /></Part>}
      {kind === 'shorts' && <Part label={t('Clip length')}><Seg label={t('Clip length')} value={len} onChange={setLen} options={[['10-30', t('Up to 30 s')], ['20-60', t('20 to 60 s')], ['45-90', t('45 to 90 s')], ['60-180', t('1 to 3 min')]]} /></Part>}
      <section className="group"><div className="card">{kind === 'dub' && <Select label={t('Voices')} value={voices} onChange={setV} options={[['narrator', t('Use narrators')], ['clone', t('Keep the original voices')]]} />}
        {kind === 'dub' && voices === 'clone' && <div className="stack" style={{ gap: 8 }}><Toggle label={t('I have permission from everyone who speaks')} hint={t('Voices are cloned only on this computer. Cloning someone without their consent may be illegal.')} value={ok} onChange={setOk} />{ok && <input placeholder={t('Who gave permission? (optional)')} aria-label={t('Who gave permission? (optional)')} value={who} onChange={e => setWho(e.target.value)} />}</div>}
        <Select label={t('Spoken language')} value={src} onChange={setSrc} options={[['auto', t('Detect automatically')], ...Object.entries(boot.langs).map(([c, l]) => [c, l.native])]} />
        {kind === 'dub' && <Toggle label={t('Let me check the translation first')} hint={t('Pauses before any speech is generated.')} value={review} onChange={setR} />}
        {presets.length > 0 && <Select label={t('Preset')} value={preset} onChange={usePreset} options={[['', t('None')], ...presets.map(p => [p.id, p.name])]} />}</div></section></>}
  </Modal>
}
