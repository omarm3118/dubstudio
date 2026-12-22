import { useEffect, useState } from 'react'
import { api, attempt, connect, dismiss, get, go, loadBoot, loadJobs, loadProjects, native, set, toast, useStore } from './api'
import { Art, Button, IconBtn, Modal } from './ui'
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

const NAV = [['home', 'home', 'Home'], ['library', 'folder', 'Projects'], ['voices', 'voice', 'Voices'], ['queue', 'queue', 'Queue']]
const PAGES = { home: Home, library: Library, project: Studio, queue: Queue, voices: Voices, settings: Settings }

export const combo = e => [e.ctrlKey || e.metaKey ? 'Ctrl' : '', e.shiftKey ? 'Shift' : '', e.altKey ? 'Alt' : '', e.key === ' ' ? 'Space' : e.key.length === 1 ? e.key.toUpperCase() : e.key].filter(Boolean).join('+')
export const keyFor = id => get().boot?.settings.shortcuts[id] || SHORTCUTS[id][1]

export default function App() {
  const boot = useStore(s => s.boot), route = useStore(s => s.route), jobs = useStore(s => s.jobs), toasts = useStore(s => s.toasts), offline = useStore(s => s.offline)
  const [find, setFind] = useState(false), [make, setMake] = useState(null), [drag, setDrag] = useState(false), [err, setErr] = useState('')
  useEffect(() => { let stop; const f = () => Promise.all([loadBoot(), loadProjects(), loadJobs()]).then(connect).catch(e => { setErr(e.message); stop = setTimeout(f, 1500) }); f(); return () => clearTimeout(stop) }, [])
  useEffect(() => { window.openCreate = setMake; window.openSearch = () => setFind(true) }, [])
  useEffect(() => {
    const k = e => {
      if (!get().boot) return
      const c = combo(e), typing = /INPUT|TEXTAREA|SELECT/.test(e.target.tagName) && !(e.ctrlKey || e.metaKey)
      if (typing) return
      const id = Object.keys(SHORTCUTS).find(x => keyFor(x) === c); if (!id) return
      if (id === 'search') { e.preventDefault(); setFind(true) } else if (id === 'new') { e.preventDefault(); setMake({ kind: 'dub' }) } else if (id === 'settings') { e.preventDefault(); go('settings') } else if (id === 'queue') { e.preventDefault(); go('queue') } else window.dispatchEvent(new CustomEvent('studio-key', { detail: { id, e } }))
    }
    const n = ({ detail: m }) => {
      const open = { label: t('Open'), run: () => go('project', m.project) }
      if (m.type === 'done') { toast(`${m.name}: ${t(m.job === 'export' ? 'export finished' : 'ready')}`, 'good', open); native.notify(m.name, t(m.job === 'export' ? 'export finished' : 'ready')) }
      if (m.type === 'review') { toast(`${m.name}: ${t('the translation is ready for your review')}`, 'info', open); native.notify(m.name, t('the translation is ready for your review')) }
      if (m.type === 'failed') toast(m.error, 'error', open)
    }
    addEventListener('keydown', k); addEventListener('studio-news', n); return () => { removeEventListener('keydown', k); removeEventListener('studio-news', n) }
  }, [])
  const ui = boot?.settings.ui
  useEffect(() => { // the same font files the exporter uses, so the live preview matches the video
    for (const f of boot?.fonts || []) for (const w of f.bold ? ['Regular', 'Bold'] : ['Regular']) if (f.name !== 'Rubik') { const x = new FontFace(f.name, `url(/fonts/${f.name}-${w}.ttf)`, { weight: w === 'Bold' ? '700' : '400' }); x.load().then(y => document.fonts.add(y), () => { }) }
  }, [!!boot])
  if (boot) setLang(ui.language)
  useEffect(() => { if (!ui) return; const d = document.documentElement; d.lang = ui.language; d.dir = ui.language === 'ar' ? 'rtl' : 'ltr'; d.style.setProperty('--scale', ui.scale); d.classList.toggle('still', !ui.motion); d.classList.toggle('contrast', ui.contrast) }, [ui])
  useEffect(() => {
    let n = 0
    const over = e => { if (e.dataTransfer?.types.includes('Files')) { e.preventDefault(); setDrag(true); clearTimeout(n); n = setTimeout(() => setDrag(false), 180) } }
    const drop = e => { if (!e.dataTransfer?.files.length) return; e.preventDefault(); setDrag(false); const f = [...e.dataTransfer.files].map(native.filePath).filter(Boolean); if (f.length) createDrop(f, setMake) }
    addEventListener('dragover', over); addEventListener('drop', drop); return () => { removeEventListener('dragover', over); removeEventListener('drop', drop) }
  }, [])
  if (!boot) return <div className="busy"><Art n="dub" size={200} /><h2>DubStudio</h2><p>{err || 'Starting the studio'}</p></div>
  const wait = jobs.filter(j => ['running', 'queued', 'review'].includes(j.status)).length, Page = PAGES[route.page] || Home
  return <>
    {!boot.onboarded ? <Setup /> : <div className="app">
      <nav className="rail" aria-label={t('Main')}><img className="logo" src="/art/logo.png" alt="DubStudio" />
        {NAV.map(([k, i, l]) => <button key={k} className={route.page === k ? 'on' : ''} aria-current={route.page === k ? 'page' : undefined} onClick={() => go(k)}><Icon n={i} s={23} />{t(l)}{k === 'queue' && wait > 0 && <span className="badge">{wait}</span>}</button>)}
        <button onClick={() => setFind(true)}><Icon n="search" s={23} />{t('Search')}</button><span className="sp" />
        <button className={route.page === 'settings' ? 'on' : ''} onClick={() => go('settings')}><Icon n="gear" s={23} />{t('Settings')}</button></nav>
      <main className="main" key={route.page + (route.id || '')}><Page route={route} /></main></div>}
    {find && <Search onClose={() => setFind(false)} />}{make && <Create {...make} onClose={() => setMake(null)} />}
    {drag && <div className="over-drop"><Art n="dub" size={220} /><h1>{t('Drop to start')}</h1></div>}
    {offline && <div className="toasts" style={{ insetInline: 'auto', left: 22 }}><div className="toast error"><span>{t('Reconnecting to the engine')}</span><span className="spin" /></div></div>}
    <div className="toasts" role="status" aria-live="polite">{toasts.map(x => <div key={x.id} className={`toast ${x.kind}`}><span>{x.text}</span>{x.action && <Button kind="sm" onClick={() => { x.action.run(); dismiss(x.id) }}>{x.action.label}</Button>}<IconBtn n="close" s={16} label={t('Dismiss')} onClick={() => dismiss(x.id)} /></div>)}</div>
  </>
}
