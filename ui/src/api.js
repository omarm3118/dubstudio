import { useEffect, useState, useSyncExternalStore } from 'react'
const q = new URLSearchParams(location.search)
if (q.get('t')) { document.cookie = `dub=${q.get('t')};SameSite=Strict;path=/`; history.replaceState(null, '', location.pathname + location.hash) }
const token = (document.cookie.match(/dub=([^;]+)/) || [])[1] || ''

export async function api(path, body) {
  let r
  try { r = await fetch('/api' + path, body === undefined ? { headers: { 'x-token': token } } : { method: 'POST', headers: { 'x-token': token, 'content-type': 'application/json' }, body: JSON.stringify(body) }) }
  catch { throw new Error('The processing engine is not responding. It restarts by itself in a few seconds.') }
  const d = await r.json().catch(() => ({ error: 'Unexpected answer from the engine.' }))
  if (!r.ok) throw new Error(d.error || 'Something went wrong.')
  return d
}
export const file = (pid, rel) => `/files/${pid}/${rel}`

// One small store shared by every screen.
let state = { boot: null, projects: null, groups: [], jobs: [], live: {}, toasts: [], route: parse(), offline: false }
const subs = new Set()
export const get = () => state
export const set = p => { state = { ...state, ...(typeof p === 'function' ? p(state) : p) }; subs.forEach(f => f()) }
export const useStore = f => useSyncExternalStore(cb => (subs.add(cb), () => subs.delete(cb)), () => f(state))

function parse() { const [page = 'home', id, tab] = location.hash.slice(2).split('/'); return { page: page || 'home', id, tab } }
addEventListener('hashchange', () => set({ route: parse() }))
export const go = (...p) => { location.hash = '/' + p.filter(Boolean).join('/') }

let n = 0
export function toast(text, kind = 'info', action) { const id = ++n; set(s => ({ toasts: [...s.toasts.slice(-3), { id, text, kind, action }] })); setTimeout(() => dismiss(id), kind === 'error' ? 9000 : 5000) }
export const dismiss = id => set(s => ({ toasts: s.toasts.filter(t => t.id !== id) }))
/** Run something and show its error instead of failing silently. */
export const attempt = async (fn, ok) => { try { const r = await fn(); if (ok) toast(ok, 'good'); return r ?? true } catch (e) { toast(e.message, 'error'); return null } }

export const loadProjects = async () => { const r = await api('/projects'); set({ projects: r.projects, groups: r.groups }) }
export const loadJobs = async () => set({ jobs: await api('/jobs') })
export const loadBoot = async () => set({ boot: await api('/boot') })
export async function saveSettings(patch) { const settings = await api('/settings', { patch }); set(s => ({ boot: { ...s.boot, settings } })) }

const listeners = new Set()
export const onEvent = f => { listeners.add(f); return () => listeners.delete(f) }
let tp, tj
export function connect() {
  const es = new EventSource('/events')
  es.onopen = () => { if (state.offline) { set({ offline: false }); loadBoot().catch(() => { }); loadProjects().catch(() => { }); loadJobs().catch(() => { }) } }
  es.onerror = () => { set({ offline: true }); if (es.readyState === 2) setTimeout(connect, 2000) }
  es.onmessage = e => {
    const m = JSON.parse(e.data)
    if (m.type === 'projects') { clearTimeout(tp); tp = setTimeout(() => loadProjects().catch(() => { }), 150) }
    if (m.type === 'jobs') { clearTimeout(tj); tj = setTimeout(() => loadJobs().catch(() => { }), 100) }
    if (m.type === 'job') set(s => ({ jobs: s.jobs.map(j => j.id === m.id ? { ...j, status: 'running', progress: m.progress, eta: m.eta, stages: m.stages, detail: m.detail ?? j.detail } : j) }))
    if (['done', 'review', 'failed'].includes(m.type)) window.dispatchEvent(new CustomEvent('studio-news', { detail: m }))
    listeners.forEach(f => f(m))
  }
}

/** Load something, and reload it when a dependency changes. */
export function useLoad(fn, deps = []) {
  const [s, setS] = useState({ data: null, error: null })
  const [k, again] = useState(0)
  useEffect(() => { let on = true; fn().then(data => on && setS({ data, error: null }), e => on && setS(o => ({ ...o, error: e.message }))); return () => { on = false } }, [...deps, k])
  return [s.data, () => again(x => x + 1), s.error, d => setS({ data: d, error: null })]
}

// What only the desktop shell can do, with sensible stand-ins for a plain browser during development.
const ask = t => { const v = window.prompt(t); return v ? [v] : [] }
export const native = window.studio || { pickFiles: async () => ask('File path'), pickFolder: async () => ask('Folder path')[0], savePath: async n => ask('Save as ' + n)[0], reveal: () => { }, openExternal: u => window.open(u), filePath: () => null, notify: () => { }, restart: () => location.reload(), platform: 'web' }

export const time = s => { s = Math.max(0, Math.round(s || 0)); const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, x = String(s % 60).padStart(2, '0'); return h ? `${h}:${String(m).padStart(2, '0')}:${x}` : `${m}:${x}` }
export const about = s => s == null ? '' : s < 50 ? 'less than a minute' : s < 5400 ? `about ${Math.max(1, Math.round(s / 60))} min` : `about ${(s / 3600).toFixed(1)} h`
export const bytes = b => b == null ? '' : b >= 1e9 ? (b / 1e9).toFixed(1) + ' GB' : b >= 1e6 ? Math.round(b / 1e6) + ' MB' : Math.max(1, Math.round(b / 1e3)) + ' KB'
export const ago = t => { const d = Date.now() / 1000 - t; return d < 60 ? 'just now' : d < 3600 ? Math.floor(d / 60) + ' min ago' : d < 86400 ? Math.floor(d / 3600) + ' h ago' : d < 604800 ? Math.floor(d / 86400) + ' d ago' : new Date(t * 1000).toLocaleDateString() }
