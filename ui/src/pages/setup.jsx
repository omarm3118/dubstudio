import { useState } from 'react'
import { about, api, bytes, saveSettings, set, useStore } from '../api'
import { Act, Bar, Button, Seg } from '../ui'
import { Icon } from '../icons'
import { t } from '../i18n'
import { mb, ModelRow, useModels } from './models'

const POINTS = [['translate', 'Speaks your language', 'Dub and caption videos in Arabic, English and many more.'], ['lock', 'Private by design', 'Videos and voices never leave this computer.'], ['wand', 'Ready in one step', 'One download, then it works without internet.']]
export default function Setup() {
  const boot = useStore(s => s.boot), [ms, refresh, busy] = useModels(), h = boot.hardware, rec = ms.filter(m => boot.recommended.includes(m.id)), need = rec.filter(m => !m.installed), all = rec.reduce((n, m) => n + m.size, 0), got = rec.reduce((n, m) => n + (m.installed ? m.size : (m.state?.done || 0) / 1e6), 0), speed = ms.reduce((n, m) => n + (m.state?.status === 'downloading' ? m.state.speed || 0 : 0), 0), [more, setMore] = useState(false)
  const free = boot.disk_free, finish = async () => { await api('/onboarded', {}); set(s => ({ boot: { ...s.boot, onboarded: true } })) }, short = free && need.reduce((n, m) => n + m.size * 1e6, 0) > free - 2e9, started = got > 1 && got < all, error = need.map(m => m.state?.error).find(Boolean)
  return <div className="setup"><div className="w"><img src="/icon.png" width="104" height="104" alt="" /><h1>{t('Welcome to DubStudio')}</h1>
    <Seg label={t('App language')} value={boot.settings.ui.language} onChange={language => saveSettings({ ui: { language } })} options={[['en', 'English'], ['ar', 'العربية']]} />
    <div className="feat">{POINTS.map(([i, a, b]) => <div key={a}><Icon n={i} s={34} /><b>{t(a)}</b><span className="mut">{t(b)}</span></div>)}</div>
    {need.length > 0 ? <div className="stack" style={{ width: '100%', gap: 10 }}>{(busy || started) && <><Bar p={got / all} label={t('Progress')} /><div className="spread"><small dir="ltr">{mb(got)} / {mb(all)}</small><small>{speed ? `${t(about((all - got) * 1e6 / speed))} ${t('left')}` : ''}</small></div></>}
      {busy ? <Act kind="big" icon="pause" run={async () => { for (const m of need) if (m.state?.status === 'downloading') await api(`/models/${m.id}/pause`, {}); refresh() }}>{t('Pause')}</Act> : <Act kind="pri big" disabled={short} run={async () => { await api('/models-setup', { ids: need.map(m => m.id) }); refresh() }}>{t(started ? 'Continue' : 'Download')} {!started && <bdi>({mb(all - got)})</bdi>}</Act>}
      {short && <small className="err">{t('There is not enough free space on this disk.')} {t('Free')}: <bdi>{bytes(free)}</bdi></small>}{error && <small className="err">{error}</small>}<small style={{ textAlign: 'center' }}>{t('The AI models were chosen for this computer. You can pause or close the app, and the download continues where it stopped.')}</small></div> : <Act kind="pri big" run={finish}>{t('Get started')}</Act>}
    <div className="acts"><Button kind="ghost" onClick={() => setMore(!more)} aria-expanded={more}>{t(more ? 'Hide models' : 'Choose models myself')}</Button>{need.length > 0 && <Act kind="ghost" run={finish}>{t('Skip for now')}</Act>}</div>
    {more && <section className="group all"><div className="card">{ms.map(m => <ModelRow key={m.id} m={m} refresh={refresh} rec={boot.recommended.includes(m.id)} ram={h.ram} />)}</div></section>}</div></div>
}
