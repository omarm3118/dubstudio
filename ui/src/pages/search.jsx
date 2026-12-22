import { useEffect, useState } from 'react'
import { api, go, time, useStore } from '../api'
import { Art, Modal } from '../ui'
import { t } from '../i18n'
const Mark = ({ s, q }) => { const i = s.toLowerCase().indexOf(q.toLowerCase()); return i < 0 ? s : <>{s.slice(0, i)}<mark>{s.slice(i, i + q.length)}</mark>{s.slice(i + q.length)}</> }
export default function Search({ onClose }) {
  const [q, set] = useState(''), [r, setR] = useState([]), projects = useStore(s => s.projects) || []
  useEffect(() => { if (q.trim().length < 2) return setR([]); const x = setTimeout(() => api('/search?q=' + encodeURIComponent(q.trim())).then(setR, () => setR([])), 160); return () => clearTimeout(x) }, [q])
  const names = q.trim() ? projects.filter(p => !p.deleted && p.name.toLowerCase().includes(q.toLowerCase())).slice(0, 5) : [], open = (p, s) => { go('project', p, s); onClose() }
  return <Modal wide title={t('Search everything')} onClose={onClose}><input type="search" autoFocus dir="auto" placeholder={t('Project names and every spoken word')} aria-label={t('Search')} value={q} onChange={e => set(e.target.value)} /><div>{names.map(p => <button className="hit" key={p.id} onClick={() => open(p.id)}><b dir="auto"><Mark s={p.name} q={q} /></b><small>{t('Project')}</small></button>)}{r.filter(h => h.seg).map((h, i) => <button className="hit" key={i} onClick={() => open(h.project, h.seg)}><time>{time(h.t)}</time><span style={{ flex: 1 }}><span dir="auto" style={{ display: 'block' }}><Mark s={h.text} q={q} /></span><small dir="auto">{h.name}</small></span></button>)}{!names.length && !r.length && <div className="empty" style={{ padding: 20 }}><Art n="search" size={130} /><p>{t(q.trim().length > 1 ? 'No matches' : 'Find a line anyone said, in any language, and jump to that moment.')}</p></div>}</div></Modal>
}
