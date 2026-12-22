import { useState } from 'react'
import { about, ago, api, attempt, bytes, file, go, time, useLoad, useStore } from '../api'
import { Bar, Button, Empty, Group, IconBtn, Menu, Seg, Tile, Toolbar } from '../ui'
import { Icon } from '../icons'
import { t } from '../i18n'
import { KINDS } from './home'

const TYPE = { dub: 'Dubbing', subtitles: 'Subtitles', shorts: 'Finding clips', voiceover: 'Voiceover', speech: 'Updating speech', export: 'Export' }
const STATE = { queued: 'Waiting', scheduled: 'Scheduled', paused: 'Paused', review: 'Needs your review', failed: 'Stopped', done: 'Finished', cancelled: 'Cancelled' }

function Job({ j, drag, over, set, drop }) {
  const act = (a, value) => attempt(() => api(`/jobs/${j.id}/${a}`, { value })), live = j.status === 'running', open = ['queued', 'scheduled', 'paused'].includes(j.status), k = KINDS[j.kind] || KINDS.dub, langs = (j.stages || []).filter(s => s.lang).reduce((m, s) => { m[s.lang] = (m[s.lang] ?? true) && s.s === 'done'; return m }, {})
  const state = live ? [t(j.stages?.find(s => s.s === 'run')?.label || 'Starting'), j.eta != null && `${t(about(j.eta))} ${t('left')}`] : [t(STATE[j.status]) + (j.status === 'scheduled' ? ' ' + new Date(j.scheduled * 1000).toLocaleString([], { weekday: 'short', hour: '2-digit', minute: '2-digit' }) : ''), j.finished && t(ago(j.finished)), j.stats?.seconds && `${t('took')} ${time(j.stats.seconds)}`]
  return <article className={`job ${over ? 'over' : ''} ${open || live ? '' : 'past'}`} draggable={open} onDragStart={() => set(j.id)} onDragOver={e => { if (drag && open) { e.preventDefault(); drop(j.id, false) } }} onDrop={e => { e.preventDefault(); drop(j.id, true) }}>
    {(open || live) && <span className="grip" style={{ visibility: open ? 'visible' : 'hidden' }}><Icon n="grip" /></span>}<div className="th">{j.thumb ? <img src={file(j.project, j.thumb)} alt="" /> : <Tile n={k.icon} color={k.color} s={28} />}</div>
    <div className="stack" style={{ gap: 4 }}><b dir="auto" className="clip">{j.project_name || t('Deleted project')}</b><small>{[t(TYPE[j.type]), ...state].filter(Boolean).join(' · ')}</small>
      {(live || (open && j.progress > 0)) && <Bar p={j.progress} label={t('Progress')} />}{j.error && <small className="err">{j.error}</small>}{(live || open) && Object.keys(langs).length > 1 && <div className="acts" style={{ gap: 5 }}>{Object.entries(langs).map(([l, done]) => <span key={l} className={`tag ${done ? 'good' : ''}`}>{done && <Icon n="check" s={11} />}{l.toUpperCase()}</span>)}</div>}</div>
    <div className="acts" style={{ gap: 2, flexWrap: 'nowrap' }}>{(live || j.status === 'queued') && <IconBtn n="pause" fill label={t('Pause')} onClick={() => act('pause')} />}{['paused', 'scheduled'].includes(j.status) && <IconBtn n="play" fill label={t('Start now')} onClick={() => act('resume')} />}{j.status === 'review' && <Button kind="sm pri" onClick={() => go('project', j.project)}>{t('Review')}</Button>}{['failed', 'cancelled'].includes(j.status) && <IconBtn n="retry" label={t('Try again')} onClick={() => act('retry')} />}
      <Menu label={t('More')} items={[{ label: t('Open project'), icon: 'film', off: !j.project_name, run: () => go('project', j.project) }, open && { label: t('Do this first'), icon: 'up', run: () => act('priority', 10) }, open && j.priority !== 0 && { label: t('Normal priority'), run: () => act('priority', 0) }, open && { label: t('Run tonight'), icon: 'moon', run: () => act('schedule', 'tonight') }, '-', live || open || j.status === 'review' ? { label: t('Cancel'), icon: 'close', danger: 1, run: () => act('cancel') } : { label: t('Remove from list'), icon: 'trash', run: () => act('remove') }]} /></div></article>
}

function History() {
  const [s] = useLoad(() => api('/stats')), names = useStore(x => x.boot.stages)
  if (!s) return <div className="busy"><span className="spin" /></div>
  if (!s.jobs.length) return <Empty icon="speed" title={t('No finished work yet')} text={t('Processing times are collected here, so estimates get better the more you use DubStudio.')} />
  const R = Object.entries(s.rates).filter(([, r]) => r.runs)
  return <div className="stack" style={{ gap: 26 }}><section className="group"><h3>{t('Finished jobs')}</h3><div className="jobs"><table><thead><tr><th>{t('Project')}</th><th>{t('Work')}</th><th>{t('Took')}</th><th>{t('Video length')}</th><th>{t('Slowest step')}</th></tr></thead><tbody>{s.jobs.map(j => { const slow = Object.entries(j.stats.stages || {}).sort((a, b) => b[1] - a[1])[0]; return <tr key={j.id}><td dir="auto">{j.name || t('Deleted project')}</td><td>{t(TYPE[j.type])}</td><td>{time(j.stats.seconds)}</td><td>{j.stats.duration ? time(j.stats.duration) : ''}</td><td>{slow ? `${t(names[slow[0].split(':')[0]] || slow[0])}, ${time(slow[1])}` : ''}</td></tr> })}</tbody></table></div></section>
    {R.length > 0 && <Group title={t('Speed on this computer')} foot={t('Seconds of work for each second of video or speech, learned from your own jobs.')}>{R.map(([k, r]) => <div className="field row" key={k}><span className="lbl">{t(names[k] || (k === 'narrate' ? 'Narrator speech' : k))}</span><output><bdi dir="ltr">{r.rate.toFixed(2)} s</bdi> · {r.runs} {t(r.runs === 1 ? 'run' : 'runs')}</output></div>)}</Group>}</div>
}

export default function Queue() {
  const jobs = useStore(s => s.jobs), [tab, setTab] = useState('now'), [drag, setDrag] = useState(null), [over, setOver] = useState(null)
  const active = jobs.filter(j => !['done', 'cancelled'].includes(j.status)), past = jobs.filter(j => ['done', 'cancelled'].includes(j.status)), q = a => attempt(() => api('/queue', { action: a }))
  const drop = (id, final) => { if (!final) return setOver(id); if (drag && drag !== id) { const ids = active.filter(j => ['queued', 'scheduled', 'paused'].includes(j.status)).map(j => j.id), from = ids.indexOf(drag), to = ids.indexOf(id); ids.splice(from, 1); ids.splice(to, 0, drag); attempt(() => api('/queue', { action: 'reorder', ids })) } setDrag(null); setOver(null) }
  return <><Toolbar title={t('Queue')}>{active.some(j => ['running', 'queued'].includes(j.status)) && <Button onClick={() => q('pause')}>{t('Pause all')}</Button>}{active.some(j => j.status === 'paused') && <Button onClick={() => q('resume')}>{t('Continue all')}</Button>}<Seg label={t('View')} value={tab} onChange={setTab} options={[['now', t('Jobs')], ['stats', t('Statistics')]]} /></Toolbar>
    <div className="page narrow">{tab === 'stats' ? <History /> : <div onDragEnd={() => { setDrag(null); setOver(null) }}>{active.length > 0 ? <div className="jobs">{active.map(j => <Job key={j.id} {...{ j, drag, drop }} set={setDrag} over={over === j.id && drag !== j.id} />)}</div> : <Empty icon="queue" title={t('Nothing in line')} text={t('Start a few videos and they will run here one after another, even if you restart the app.')} />}
      {past.length > 0 && <><div className="sec"><h2>{t('Finished')}</h2><Button kind="ghost" onClick={() => q('clear')}>{t('Clear list')}</Button></div><div className="jobs">{past.slice(0, 30).map(j => <Job key={j.id} j={j} set={() => { }} drop={() => { }} />)}</div></>}</div>}</div></>
}
