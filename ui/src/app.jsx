import { useEffect, useState } from 'react'
import { api, attempt, connect, dismiss, get, go, loadBoot, loadJobs, loadProjects, native, set, toast, useStore } from './api'
import { Act, Bar, Button, Field, IconBtn, Modal } from './ui'
import { Icon } from './icons'
import { setLang, t } from './i18n'
import Home, { Create, createDrop } from './pages/home'
import Library from './pages/library'
import Studio from './pages/studio'
import Queue from './pages/queue'
import Voices from './pages/voices'
import Settings, { SHORTCUTS } from './pages/settings'
import Setup from './pages/setup'
import Search from './pages/search'

const PAGES = { home: Home, library: Library, project: Studio, queue: Queue, voices: Voices, settings: Settings }
export const combo = e => [e.ctrlKey || e.metaKey ? 'Ctrl' : '', e.shiftKey ? 'Shift' : '', e.altKey ? 'Alt' : '', e.key === ' ' ? 'Space' : e.key.length === 1 ? e.key.toUpperCase() : e.key].filter(Boolean).join('+')
export const keyFor = id => get().boot?.settings.shortcuts[id] || SHORTCUTS[id][1]
/** Shortcut as people on this system write it. */
export const showKey = k => native.platform === 'darwin' ? k.replace('Ctrl+', '⌘').replace('Shift+', '⇧').replace('Alt+', '⌥').replace('Arrow', '') : k.replace('Arrow', '')

function Item({ to, icon, children, badge }) {
  const r = useStore(s => s.route), on = r.page === to[0] && (to[0] !== 'library' || (r.id || 'all') === (to[1] || 'all'))
  return <button className={`ni ${on ? 'on' : ''}`} aria-current={on ? 'page' : undefined} onClick={() => go(...to)}><Icon n={icon} s={18} fill={on} /><span className="clip" dir="auto">{children}</span>{badge > 0 && <span className="badge num">{badge}</span>}</button>
}
export function GroupSheet({ make, onClose }) {
  const [name, setName] = useState(make.name || '')
  return <Modal title={t(make.id ? 'Rename' : make.kind === 'folder' ? 'New folder' : 'New collection')} onClose={onClose} foot={<Act kind="pri" disabled={!name.trim()} run={async () => { await api('/groups', { id: make.id, name, kind: make.kind, color: make.color || '#007AFF' }); onClose() }}>{t('Save')}</Act>}>
    <Field label={t('Name')} hint={make.id ? undefined : t(make.kind === 'folder' ? 'A project lives in one folder.' : 'A project can be in many collections.')}><input dir="auto" data-focus value={name} onChange={e => setName(e.target.value)} /></Field></Modal>
}
function Sidebar({ openSearch }) {
  const jobs = useStore(s => s.jobs), groups = useStore(s => s.groups), projects = useStore(s => s.projects) || [], [make, setMake] = useState(null)
  const run = jobs.find(j => j.status === 'running'), wait = jobs.filter(j => ['running', 'queued', 'review'].includes(j.status)).length, folders = groups.filter(g => g.kind === 'folder'), sets = groups.filter(g => g.kind !== 'folder')
  return <aside className="side"><div className="brand"><img src="/icon.png" width="22" height="22" alt="" /><span>DubStudio</span></div>
    <button className="sfield" onClick={openSearch}><Icon n="search" s={15} />{t('Search')}<kbd dir="ltr">{showKey(keyFor('search'))}</kbd></button>
    <nav className="nav" aria-label={t('Main')}><Item to={['home']} icon="home">{t('Home')}</Item><Item to={['voices']} icon="voice">{t('Voices')}</Item><Item to={['queue']} icon="queue" badge={wait}>{t('Queue')}</Item>
      <h4>{t('Library')}</h4><Item to={['library']} icon="film">{t('All projects')}</Item><Item to={['library', 'fav']} icon="star">{t('Favorites')}</Item>{projects.some(p => p.deleted) && <Item to={['library', 'trash']} icon="trash">{t('Recently deleted')}</Item>}
      <h4>{t('Folders')}<IconBtn n="plus" s={14} label={t('New folder')} onClick={() => setMake({ kind: 'folder' })} /></h4>{folders.map(g => <Item key={g.id} to={['library', g.id]} icon="folder">{g.name}</Item>)}
      <h4>{t('Collections')}<IconBtn n="plus" s={14} label={t('New collection')} onClick={() => setMake({ kind: 'collection' })} /></h4>{sets.map(g => <Item key={g.id} to={['library', g.id]} icon="collection">{g.name}</Item>)}</nav>
    {run && <button className="live" onClick={() => go('project', run.project)}><span className="spread"><b className="clip" dir="auto">{run.project_name}</b><small className="num">{Math.round(run.progress * 100)}%</small></span><Bar p={run.progress} label={t('Progress')} /></button>}
    <Item to={['settings']} icon="gear">{t('Settings')}</Item>{make && <GroupSheet make={make} onClose={() => setMake(null)} />}</aside>
}

export default function App() {
  const boot = useStore(s => s.boot), route = useStore(s => s.route), toasts = useStore(s => s.toasts), offline = useStore(s => s.offline)
  const [find, setFind] = useState(false), [make, setMake] = useState(null), [drag, setDrag] = useState(false), [err, setErr] = useState('')
  useEffect(() => { let stop; const f = () => Promise.all([loadBoot(), loadProjects(), loadJobs()]).then(connect).catch(e => { setErr(e.message); stop = setTimeout(f, 1500) }); f(); return () => clearTimeout(stop) }, [])
  useEffect(() => { window.openCreate = setMake; window.openSearch = () => setFind(true) }, [])
  useEffect(() => {
    const k = e => {
      if (!get().boot) return
      const c = combo(e), typing = /INPUT|TEXTAREA|SELECT/.test(e.target.tagName) && !(e.ctrlKey || e.metaKey)
      if (typing || (e.target.closest?.('dialog,[popover]') && !(e.ctrlKey || e.metaKey))) return
      const id = Object.keys(SHORTCUTS).find(x => keyFor(x) === c); if (!id) return
      if (id === 'search') { e.preventDefault(); setFind(true) } else if (id === 'new') { e.preventDefault(); setMake({ kind: 'dub' }) } else if (id === 'settings') { e.preventDefault(); go('settings') } else if (id === 'queue') { e.preventDefault(); go('queue') } else window.dispatchEvent(new CustomEvent('studio-key', { detail: { id, e } }))
    }
    const n = ({ detail: m }) => {
      const open = { label: t('Open'), run: () => go('project', m.project) }
      if (m.type === 'done') { if (m.job === 'export' || !location.hash.includes(m.project)) toast(`${m.name}: ${t(m.job === 'export' ? 'export finished' : 'ready')}`, 'good', open); native.notify(m.name, t(m.job === 'export' ? 'export finished' : 'ready')) }
      if (m.type === 'review') { toast(`${m.name}: ${t('the translation is ready for your review')}`, 'info', open); native.notify(m.name, t('the translation is ready for your review')) }
      if (m.type === 'failed') toast(m.error, 'error', open)
    }
    addEventListener('keydown', k); addEventListener('studio-news', n); return () => { removeEventListener('keydown', k); removeEventListener('studio-news', n) }
  }, [])
  const ui = boot?.settings.ui
  useEffect(() => { // the same font files the exporter uses, so the live preview matches the video
    for (const f of boot?.fonts || []) for (const w of f.bold ? ['Regular', 'Bold'] : ['Regular']) { const x = new FontFace(f.name, `url(/fonts/${f.name}-${w}.ttf)`, { weight: w === 'Bold' ? '700' : '400' }); x.load().then(y => document.fonts.add(y), () => { }) }
  }, [!!boot])
  if (boot) setLang(ui.language)
  useEffect(() => {
    const d = document.documentElement, dark = matchMedia('(prefers-color-scheme:dark)')
    const paint = () => { const on = (ui?.theme || 'auto') === 'auto' ? dark.matches : ui.theme === 'dark'; d.dataset.theme = on ? 'dark' : 'light'; native.theme?.(ui?.theme || 'auto', on) }
    d.classList.toggle('mac', native.platform === 'darwin'); d.classList.toggle('win', native.platform === 'win32')
    if (ui) { d.lang = ui.language; d.dir = ui.language === 'ar' ? 'rtl' : 'ltr'; d.style.setProperty('--scale', ui.scale); d.classList.toggle('still', !ui.motion); d.classList.toggle('contrast', ui.contrast) }
    paint(); dark.addEventListener('change', paint); return () => dark.removeEventListener('change', paint)
  }, [ui])
  useEffect(() => {
    let n = 0
    const over = e => { if (e.dataTransfer?.types.includes('Files')) { e.preventDefault(); setDrag(true); clearTimeout(n); n = setTimeout(() => setDrag(false), 180) } }
    const drop = e => { if (!e.dataTransfer?.files.length) return; e.preventDefault(); setDrag(false); const f = [...e.dataTransfer.files].map(native.filePath).filter(Boolean); if (f.length) createDrop(f, setMake) }
    addEventListener('dragover', over); addEventListener('drop', drop); return () => { removeEventListener('dragover', over); removeEventListener('drop', drop) }
  }, [])
  if (!boot) return <div className="busy"><img src="/icon.png" width="96" height="96" alt="" /><h2>DubStudio</h2><p>{err || 'Starting'}</p></div>
  const Page = PAGES[route.page] || Home, page = <Page key={route.page + (route.page === 'settings' ? '' : route.id || '')} route={route} />
  return <>
    {!boot.onboarded ? <Setup /> : route.page === 'project' ? page : <div className="app"><Sidebar openSearch={() => setFind(true)} /><main className="main">{page}</main></div>}
    {find && <Search onClose={() => setFind(false)} />}{make && <Create key={make.kind} {...make} onClose={() => setMake(null)} />}
    {drag && <div className="over-drop"><Icon n="import" s={64} /><h1>{t('Drop to start')}</h1></div>}
    <div className="toasts" role="status" aria-live="polite">{offline && <div className="toast"><span className="spin" /><span>{t('Reconnecting to the engine')}</span></div>}{toasts.map(x => <div key={x.id} className={`toast ${x.kind}`}><Icon n={{ good: 'done', error: 'warn' }[x.kind] || 'info'} s={20} fill /><span dir="auto">{x.text}</span>{x.action && <Button kind="sm" onClick={() => { x.action.run(); dismiss(x.id) }}>{x.action.label}</Button>}<IconBtn n="close" s={13} label={t('Dismiss')} onClick={() => dismiss(x.id)} /></div>)}</div>
  </>
}
