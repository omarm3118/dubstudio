import { useEffect, useState } from 'react'
import { about, api, attempt, bytes, set, toast, useStore } from '../api'
import { Act, Bar, Button, Confirm, IconBtn, Modal } from '../ui'
import { t } from '../i18n'

const ROLE = { asr: 'Listening', llm: 'Translation', clone: 'Voice cloning', narrator: 'Narrators', speakers: 'Telling speakers apart', separator: 'Separating voices from music', denoise: 'Noise reduction', faces: 'Face tracking', lipsync: 'Lip sync' }
export const mb = n => bytes(n * 1e6)
/** Live model list. Polls quickly only while something is downloading. */
export function useModels() {
  const m = useStore(s => s.boot.models), busy = m.some(x => ['downloading', 'installing', 'checking'].includes(x.state?.status)), [k, kick] = useState(0)
  useEffect(() => { let on = true; const f = () => api('/models').then(models => on && set(s => ({ boot: { ...s.boot, models } })), () => { }); f(); if (!busy) return () => { on = false }; const i = setInterval(f, 800); return () => { on = false; clearInterval(i) } }, [busy, k])
  return [m, () => kick(x => x + 1), busy]
}
export function ModelRow({ m, refresh, rec, ram }) {
  const s = m.state || {}, live = ['downloading', 'installing', 'checking'].includes(s.status), [ask, setAsk] = useState(null), act = (a, b = {}) => attempt(async () => { await api(`/models/${m.id}/${a}`, b); refresh() })
  return <div className="model"><div><b>{m.name}</b>{rec && <span className="tag" style={{ background: 'var(--a)', color: 'var(--ink)', marginInlineStart: 8 }}>{t('Recommended')}</span>}<small style={{ display: 'block' }}>{t(m.note)}</small><small>{mb(m.size)}, {t('needs')} {m.ram} GB {t('memory')}, {m.license}{ram && m.ram > ram ? `. ${t('Too large for this computer')}` : ''}</small>{s.error && <small style={{ color: '#ff9d8b', display: 'block' }}>{s.error}</small>}</div>
    <div className="acts">{live ? <IconBtn n="pause" label={t('Pause')} onClick={() => act('pause')} /> : m.installed ? <><span className="mut">{t('Installed')}</span><IconBtn n="trash" label={t('Remove')} onClick={() => setAsk('remove')} /></> : <Button kind={rec ? 'pri' : ''} icon="dl" onClick={() => m.noncommercial ? setAsk('terms') : act('download')}>{t(m.partial ? 'Continue' : 'Download')}</Button>}</div>
    {live && <><Bar p={s.total ? s.done / s.total : 0} label={m.name} /><small style={{ gridColumn: '1/-1' }}>{s.status === 'downloading' ? `${bytes(s.done)} ${t('of')} ${bytes(s.total)}${s.speed ? `, ${bytes(s.speed)}/s` : ''}${s.eta ? `, ${t(about(s.eta))} ${t('left')}` : ''}` : t(s.detail || 'Finishing')}</small></>}
    {ask === 'remove' && <Confirm danger title={`${t('Remove')} ${m.name}?`} text={t('You can download it again at any time.')} yes={t('Remove')} run={() => act('remove')} onClose={() => setAsk(null)} />}{ask === 'terms' && <Confirm title={m.name} text={`${m.license}. ${t(m.terms)}`} yes={t('I accept, download')} run={() => act('download', { accept: true })} onClose={() => setAsk(null)} />}</div>
}
export default function Models() {
  const [ms, refresh] = useModels(), boot = useStore(s => s.boot), roles = [...new Set(ms.map(m => m.role))]
  return <div className="stack">{roles.map(r => <div className="card" key={r}><h3>{t(ROLE[r] || r)}</h3>{ms.filter(m => m.role === r).map(m => <ModelRow key={m.id} m={m} refresh={refresh} rec={boot.recommended.includes(m.id)} ram={boot.hardware.ram} />)}</div>)}</div>
}
