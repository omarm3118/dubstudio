import { useState } from 'react'
import { GroupSheet } from '../app'
import { ago, api, attempt, file, go, native, time, toast, useStore } from '../api'
import { Act, Bar, Button, Confirm, Empty, Field, IconBtn, Menu, Modal, Tile, Toolbar } from '../ui'
import { t } from '../i18n'
import { kindMenu, KINDS } from './home'

const STATUS = { working: 'Working', review: 'Needs review', failed: 'Stopped', paused: 'Paused' }
export function ProjectCard({ p }) {
  const groups = useStore(s => s.groups), job = useStore(s => s.jobs).find(j => j.project === p.id && j.status === 'running'), langs = useStore(s => s.boot.langs), [dlg, set] = useState(null), k = KINDS[p.kind], [name, setName] = useState(p.name)
  const meta = m => attempt(() => api(`/projects/${p.id}/meta`, m)), open = () => p.deleted ? set('back') : go('project', p.id), back = () => api(`/projects/${p.id}/recover`, {})
  const folders = groups.filter(g => g.kind === 'folder'), sets = groups.filter(g => g.kind !== 'folder')
  const items = p.deleted ? [{ label: t('Put back'), icon: 'undo', run: () => attempt(back) }, { label: t('Delete forever'), icon: 'trash', danger: 1, run: () => set('forever') }] : [
    { label: t('Rename'), icon: 'pencil', run: () => set('name') }, { label: t('Duplicate'), icon: 'copy', run: () => attempt(() => api(`/projects/${p.id}/duplicate`, {}), t('Duplicated')) },
    { label: t('Export as one file'), icon: 'share', run: async () => { const f = await native.savePath(p.name + '.dubstudio'); if (f) { toast(t('Packing the project')); attempt(() => api(`/projects/${p.id}/pack`, { path: f }), t('Project file saved')) } } }, groups.length > 0 && '-',
    ...folders.map(g => ({ label: g.name, icon: 'folder', on: p.folder === g.id, run: () => meta({ folder: p.folder === g.id ? null : g.id }) })),
    ...sets.map(g => ({ label: g.name, icon: 'collection', on: p.collections.includes(g.id), run: () => attempt(() => api('/groups/member', { group: g.id, project: p.id, on: !p.collections.includes(g.id) })) })), '-',
    { label: t('Delete'), icon: 'trash', danger: 1, run: () => attempt(() => api(`/projects/${p.id}/delete`, {}), t('Moved to Recently deleted')) }]
  return <article className="proj" tabIndex={0} aria-label={p.name} onClick={open} onKeyDown={e => e.key === 'Enter' && e.target === e.currentTarget && open()}>
    <div className="th">{p.thumb ? <img src={file(p.id, p.thumb)} alt="" loading="lazy" /> : <Tile n={k.icon} color={k.color} s={52} />}{STATUS[p.status] ? <div className="st"><span>{job ? `${t('Working')} · ${Math.round(job.progress * 100)}%` : t(STATUS[p.status])}</span>{job && <Bar p={job.progress} label={t('Progress')} />}</div> : p.duration > 0 && <span className="len num">{time(p.duration)}</span>}</div>
    <div className="in"><div><b dir="auto" className="clip">{p.name}</b><small className="clip" style={{ display: 'block' }}>{[...p.targets.slice(0, 3).map(l => t(langs[l]?.name || l)), t(ago(p.updated))].join(' · ')}</small></div><IconBtn n="star" s={16} label={t('Favorite')} on={!!p.favorite} onClick={e => { e.stopPropagation(); meta({ favorite: p.favorite ? 0 : 1 }) }} /><Menu label={t('More')} items={items} /></div>
    <span onClick={e => e.stopPropagation()}>{dlg === 'name' && <Modal title={t('Rename')} onClose={() => set(null)} foot={<Act kind="pri" disabled={!name.trim()} run={async () => { await meta({ name: name.trim() }); set(null) }}>{t('Save')}</Act>}><Field label={t('Name')}><input dir="auto" data-focus value={name} onChange={e => setName(e.target.value)} /></Field></Modal>}
      {dlg === 'back' && <Confirm title={t('This project was deleted')} text={t('Put it back to open it again.')} yes={t('Put back')} run={back} onClose={() => set(null)} />}
      {dlg === 'forever' && <Confirm danger title={t('Delete this project forever?')} text={t('Its edits, generated speech and versions are removed. Files you exported to other folders are kept.')} yes={t('Delete forever')} run={() => api(`/projects/${p.id}/delete`, { forever: true })} onClose={() => set(null)} />}</span>
  </article>
}

const SORT = [['updated', 'Last edited'], ['created', 'Newest'], ['name', 'Name'], ['duration', 'Longest']], TYPE = { '': 'All types', dub: 'Dubs', subtitles: 'Subtitles', voiceover: 'Voiceovers', shorts: 'Shorts' }
export default function Library({ route }) {
  const f = route.id || 'all', all = useStore(s => s.projects) || [], groups = useStore(s => s.groups), [kind, setK] = useState(''), [sort, setS] = useState('updated'), [edit, setE] = useState(null), g = groups.find(x => x.id === f)
  const inView = p => f === 'trash' ? p.deleted : !p.deleted && (f === 'all' || (f === 'fav' ? p.favorite : g?.kind === 'folder' ? p.folder === f : p.collections.includes(f)))
  const list = all.filter(p => inView(p) && (!kind || p.kind === kind)).sort((a, b) => sort === 'name' ? a.name.localeCompare(b.name) : b[sort] - a[sort])
  const bring = async () => { const [x] = await native.pickFiles(['dubstudio']); if (x) { const r = await attempt(() => api('/unpack', { path: x }), t('Project imported')); r && go('project', r.id) } }
  const empty = { all: ['film', 'No projects yet', 'Drop a video anywhere in this window to begin.'], fav: ['star', 'No favorites yet', 'Mark a project with a star to keep it here.'], trash: ['trash', 'Nothing here', 'Deleted projects wait here until you remove them for good.'] }[f] || ['folder', 'This is empty', 'Open the menu on any project to add it here.']
  return <><Toolbar title={g ? <bdi>{g.name}</bdi> : t({ all: 'All projects', fav: 'Favorites', trash: 'Recently deleted' }[f])}>
    <Menu icon="sliders" label={t('Sort and filter')} items={[...SORT.map(([k, l]) => ({ label: t(l), on: sort === k, run: () => setS(k) })), '-', ...Object.entries(TYPE).map(([k, l]) => ({ label: t(l), on: kind === k, run: () => setK(k) }))]} />
    {g && <Menu label={t('More')} items={[{ label: t('Rename'), icon: 'pencil', run: () => setE(g) }, { label: t('Delete (projects are kept)'), icon: 'trash', danger: 1, run: () => { go('library'); attempt(() => api('/groups', { id: g.id, delete: true })) } }]} />}
    <Menu label={t('New project')} icon="plus" s={20} items={[...kindMenu(), '-', { label: t('Import project'), icon: 'import', run: bring }]} /></Toolbar>
    <div className="page">{list.length ? <div className="grid">{list.map(p => <ProjectCard key={p.id} p={p} />)}</div> : <Empty icon={empty[0]} title={t(kind ? 'Nothing of this type' : empty[1])} text={t(empty[2])} />}</div>{edit && <GroupSheet make={edit} onClose={() => setE(null)} />}</>
}
