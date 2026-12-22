import { useEffect, useState } from 'react'
import { api, go, time, useStore } from '../api'
import { useDialog } from '../ui'
import { Icon } from '../icons'
import { t } from '../i18n'
const Mark = ({ s, q }) => { const i = s.toLowerCase().indexOf(q.toLowerCase()); return i < 0 ? s : <>{s.slice(0, i)}<mark>{s.slice(i, i + q.length)}</mark>{s.slice(i + q.length)}</> }
export default function Search({ onClose }) {
  const d = useDialog(), [q, set] = useState(''), [r, setR] = useState([]), projects = useStore(s => s.projects) || []
  useEffect(() => { if (q.trim().length < 2) return setR([]); const x = setTimeout(() => api('/search?q=' + encodeURIComponent(q.trim())).then(setR, () => setR([])), 160); return () => clearTimeout(x) }, [q])
  const names = q.trim() ? projects.filter(p => !p.deleted && p.name.toLowerCase().includes(q.trim().toLowerCase())).slice(0, 5) : [], lines = r.filter(h => h.seg), open = (p, s) => { go('project', p, s); onClose() }
  const keys = e => { const m = { ArrowDown: 1, ArrowUp: -1 }[e.key]; const l = [...d.current.querySelectorAll('.hit')]; if (e.key === 'Enter' && e.target.tagName === 'INPUT') { l[0]?.click(); return } if (!m || !l.length) return; e.preventDefault(); const i = l.indexOf(document.activeElement) + m; i < 0 ? d.current.querySelector('input').focus() : l[Math.min(l.length - 1, i)].focus() }
  return <dialog ref={d} className="modal spot" aria-label={t('Search')} onKeyDown={keys} onCancel={e => { e.preventDefault(); onClose() }} onMouseDown={e => e.target === d.current && onClose()}><div className="mbox">
    <div className="q"><Icon n="search" s={24} /><input data-focus dir="auto" placeholder={t('Search projects and every spoken word')} aria-label={t('Search')} value={q} onChange={e => set(e.target.value)} /></div>
    {q.trim().length > 1 && <div className="res">{names.map(p => <button className="hit" key={p.id} onClick={() => open(p.id)}><Icon n="film" s={20} /><b dir="auto" className="clip grow"><Mark s={p.name} q={q.trim()} /></b><small>{t('Project')}</small></button>)}
      {lines.map((h, i) => <button className="hit" key={i} onClick={() => open(h.project, h.seg)}><time>{time(h.t)}</time><span className="grow" style={{ minWidth: 0 }}><span dir="auto" className="clip" style={{ display: 'block' }}><Mark s={h.text} q={q.trim()} /></span><small dir="auto">{h.name}</small></span></button>)}{!names.length && !lines.length && <p style={{ padding: 22, textAlign: 'center', margin: 'auto' }}>{t('No matches')}</p>}</div>}</div></dialog>
}
