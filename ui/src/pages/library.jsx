import { useState } from 'react'
import { ago, api, attempt, file, go, native, time, toast, useStore } from '../api'
import { Act, Art, Button, Chip, Confirm, Empty, Field, IconBtn, Menu, Modal, Pattern, Seg } from '../ui'
import { t } from '../i18n'
import { KINDS } from './home'

const STATUS = { working: 'Working', review: 'Needs review', failed: 'Stopped', paused: 'Paused' }
export function ProjectCard({ p }) {
  const groups = useStore(s => s.groups), job = useStore(s => s.jobs).find(j => j.project === p.id && j.status === 'running'), [dlg, set] = useState(null), k = KINDS[p.kind], [name, setName] = useState(p.name)
  const meta = m => attempt(() => api(`/projects/${p.id}/meta`, m)), open = () => go('project', p.id)
  const items = p.deleted ? [{ label: t('Put back'), icon: 'redo', run: () => attempt(() => api(`/projects/${p.id}/recover`, {})) }, { label: t('Delete forever'), icon: 'trash', danger: 1, run: () => set('forever') }] : [
    { label: t('Rename'), icon: 'gear', run: () => set('name') }, { label: t('Duplicate'), icon: 'copy', run: () => attempt(() => api(`/projects/${p.id}/duplicate`, {}), t('Duplicated')) },
    { label: t('Export as one file'), icon: 'dl', run: async () => { const f = await native.savePath(p.name + '.dubstudio'); if (f) { toast(t('Packing the project')); attempt(() => api(`/projects/${p.id}/pack`, { path: f }), t('Project file saved')) } } }, '-',
    ...groups.filter(g => g.kind === 'folder').map(g => ({ label: g.name, icon: 'folder', on: p.folder === g.id, run: () => meta({ folder: p.folder === g.id ? null : g.id }) })),
    ...groups.filter(g => g.kind === 'collection').map(g => ({ label: g.name, icon: 'star', on: p.collections.includes(g.id), run: () => attempt(() => api('/groups/member', { group: g.id, project: p.id, on: !p.collections.includes(g.id) })) })), groups.length > 0 && '-',
    { label: t('Delete'), icon: 'trash', danger: 1, run: () => attempt(() => api(`/projects/${p.id}/delete`, {}), t('Moved to Deleted')) }]
  return <article className="proj" style={{ '--a': k.color }} tabIndex={0} aria-label={p.name} onClick={open} onKeyDown={e => e.key === 'Enter' && e.target === e.currentTarget && open()}>
    <div className="th">{p.thumb ? <img src={file(p.id, p.thumb)} alt="" loading="lazy" /> : <><Pattern v={Object.keys(KINDS).indexOf(p.kind)} /><Art n={k.art} size={130} float={false} /></>}{STATUS[p.status] && <span className="tag l">{job ? `${Math.round(job.progress * 100)}%` : t(STATUS[p.status])}</span>}{p.duration > 0 && <span className="tag">{time(p.duration)}</span>}</div>
    <div className="in"><div><b dir="auto">{p.name}</b><small>{p.targets.length ? p.targets.join(', ').toUpperCase() + ' · ' : ''}{t(ago(p.updated))}</small></div><IconBtn n="star" s={18} label={t('Favorite')} on={!!p.favorite} onClick={e => { e.stopPropagation(); meta({ favorite: p.favorite ? 0 : 1 }) }} /><Menu label={t('More')} items={items} /></div>
    <span onClick={e => e.stopPropagation()}>{dlg === 'name' && <Modal title={t('Rename')} onClose={() => set(null)} foot={<Act kind="pri" run={async () => { await meta({ name }); set(null) }}>{t('Save')}</Act>}><input dir="auto" autoFocus aria-label={t('Name')} value={name} onChange={e => setName(e.target.value)} /></Modal>}
      {dlg === 'forever' && <Confirm danger title={t('Delete this project forever?')} text={t('Its edits, generated speech and versions are removed. Files you exported to other folders are kept.')} yes={t('Delete forever')} run={() => api(`/projects/${p.id}/delete`, { forever: true })} onClose={() => set(null)} />}</span>
  </article>
}

export default function Library() {
  const all = useStore(s => s.projects) || [], groups = useStore(s => s.groups), [f, set] = useState('all'), [kind, setK] = useState(''), [sort, setS] = useState('updated'), [make, setM] = useState(null)
  const g = groups.find(x => x.id === f), trash = all.filter(p => p.deleted)
  const list = (f === 'trash' ? trash : all.filter(p => !p.deleted && (f === 'all' || (f === 'fav' ? p.favorite : g?.kind === 'folder' ? p.folder === f : p.collections.includes(f))))).filter(p => !kind || p.kind === kind).sort((a, b) => sort === 'name' ? a.name.localeCompare(b.name) : b[sort] - a[sort])
  return <div className="page"><div className="head"><h1>{t('Projects')}</h1><Menu label={t('Sort')} items={[['updated', 'Last edited'], ['created', 'Newest'], ['name', 'Name'], ['duration', 'Longest']].map(([k, l]) => ({ label: t(l), on: sort === k, run: () => setS(k) }))}>{t('Sort')}</Menu><Button icon="dl" onClick={async () => { const [x] = await native.pickFiles(['dubstudio']); if (x) { const r = await attempt(() => api('/unpack', { path: x }), t('Project imported')); r && go('project', r.id) } }}>{t('Import project')}</Button><Button icon="folder" onClick={() => setM({ kind: 'folder', name: '' })}>{t('New folder')}</Button><Button icon="star" onClick={() => setM({ kind: 'collection', name: '' })}>{t('New collection')}</Button></div>
    <div className="chips" style={{ marginBottom: 14 }}><Chip on={f === 'all'} onClick={() => set('all')}>{t('Everything')}</Chip><Chip on={f === 'fav'} onClick={() => set('fav')}>{t('Favorites')}</Chip>{groups.map(x => <Chip key={x.id} on={f === x.id} color={x.color} onClick={() => set(x.id)}>{x.name}<span>{t(x.kind === 'folder' ? 'Folder' : 'Collection')}</span></Chip>)}{trash.length > 0 && <Chip on={f === 'trash'} onClick={() => set('trash')}>{t('Deleted')}<span>{trash.length}</span></Chip>}{g && <Menu label={t('More')} items={[{ label: t('Rename'), icon: 'gear', run: () => setM(g) }, { label: t('Delete (projects are kept)'), icon: 'trash', danger: 1, run: () => { set('all'); attempt(() => api('/groups', { id: g.id, delete: true })) } }]} />}</div>
    <div style={{ marginBottom: 24 }}><Seg label={t('Type')} value={kind} onChange={setK} options={[['', t('All types')], ...Object.entries(KINDS).map(([k]) => [k, t({ dub: 'Dubs', subtitles: 'Subtitles', voiceover: 'Voiceovers', shorts: 'Shorts' }[k])])]} /></div>
    {list.length ? <div className="grid">{list.map(p => <ProjectCard key={p.id} p={p} />)}</div> : <Empty title={t('Nothing here yet')} text={t('Projects you add to this view will show up here.')} />}
    {make && <Modal title={t(make.id ? 'Rename' : make.kind === 'folder' ? 'New folder' : 'New collection')} onClose={() => setM(null)} foot={<Act kind="pri" disabled={!make.name.trim()} run={async () => { await api('/groups', { id: make.id, name: make.name, kind: make.kind, color: make.color || ['#ffb800', '#4a70ff', '#12bf83', '#ff7dbb'][groups.length % 4] }); setM(null) }}>{t('Save')}</Act>}><Field label={t('Name')}><input dir="auto" autoFocus value={make.name} onChange={e => setM({ ...make, name: e.target.value })} /></Field></Modal>}
  </div>
}
