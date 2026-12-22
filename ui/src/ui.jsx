import { useEffect, useId, useRef, useState } from 'react'
import { Icon } from './icons'
import { t } from './i18n'
import { api, attempt, useStore } from './api'

export const Art = ({ n, size = 160, float = true, className = '' }) => <img className={`art ${float ? 'float' : ''} ${className}`} src={`/art/${n}.webp`} width={size} height={size} alt="" draggable="false" />

/** Bauhaus tiles behind colour cards. `v` picks one of four fixed arrangements. */
export function Pattern({ v = 0 }) {
  const u = 60, S = { q: 'M0 0H60A60 60 0 0 1 0 60Z', h: 'M0 0H60V30A30 30 0 0 1 0 30Z', c: 'M30 0A30 30 0 1 1 30 60 30 30 0 1 1 30 0Z', k: 'M0 0H30V30H0ZM30 30H60V60H30Z', a: 'M0 60V30A30 30 0 0 1 60 30V60H42V30A12 12 0 0 0 18 30V60Z' }
  const L = [['q', 'c', 'h', 'k', 'a', 'q'], ['k', 'h', 'q', 'a', 'c', 'k'], ['a', 'q', 'k', 'c', 'q', 'h'], ['h', 'k', 'a', 'q', 'k', 'c']][v % 4]
  return <svg className="pattern" viewBox="0 0 180 120" preserveAspectRatio="xMaxYMax slice" aria-hidden="true">{L.map((k, i) => <path key={i} d={S[k]} transform={`translate(${i % 3 * u} ${Math.floor(i / 3) * u}) rotate(${(i * v * 90 + i * 90) % 360} 30 30)`} />)}</svg>
}

export const Button = ({ children, icon, kind = '', busy, ...p }) => <button type="button" className={`btn ${kind}`} disabled={busy || p.disabled} {...p}>{busy ? <span className="spin" /> : icon && <Icon n={icon} s={18} />}{children && <span>{children}</span>}</button>
export const IconBtn = ({ n, label, on, s = 20, ...p }) => <button type="button" className={`ibtn ${on ? 'on' : ''}`} title={label} aria-label={label} aria-pressed={on === undefined ? undefined : !!on} {...p}><Icon n={n} s={s} /></button>
/** Button that shows it is working until its action settles. */
export function Act({ run, ok, ...p }) { const [b, set] = useState(false), on = useRef(true); useEffect(() => () => { on.current = false }, []); return <Button {...p} busy={b} onClick={async () => { set(true); await attempt(run, ok); on.current && set(false) }} /> }

export const Field = ({ label, hint, children, row }) => <label className={`field ${row ? 'row' : ''}`}><span className="lbl">{label}{hint && <small>{hint}</small>}</span>{children}</label>
export const Toggle = ({ label, hint, value, onChange, disabled }) => <label className={`field row toggle ${disabled ? 'off' : ''}`}><span className="lbl">{label}{hint && <small>{hint}</small>}</span><input type="checkbox" role="switch" checked={!!value} disabled={disabled} onChange={e => onChange(e.target.checked)} /><i /></label>
export function Slider({ label, hint, value, min, max, step = 1, unit = '', format, onChange, marks }) {
  const [v, set] = useState(value); useEffect(() => set(value), [value])
  return <div className="field"><div className="lbl spread"><span>{label}</span><output>{format ? format(v) : `${v}${unit}`}</output></div>{hint && <small className="hint">{hint}</small>}
    <input type="range" aria-label={label} min={min} max={max} step={step} value={v} style={{ '--p': `${(v - min) / (max - min) * 100}%` }} onChange={e => set(+e.target.value)} onPointerUp={() => v !== value && onChange(v)} onKeyUp={() => v !== value && onChange(v)} onBlur={() => v !== value && onChange(v)} />{marks && <div className="marks">{marks.map(m => <span key={m}>{m}</span>)}</div>}</div>
}
export const Select = ({ label, hint, value, options, onChange, row = true }) => <Field label={label} hint={hint} row={row}><span className="sel"><select value={value ?? ''} onChange={e => onChange(e.target.value)}>{options.map(o => Array.isArray(o) ? <option key={o[0]} value={o[0]} disabled={o[2]}>{o[1]}</option> : <option key={o} value={o}>{o}</option>)}</select><Icon n="down" s={16} /></span></Field>
export function Text({ label, hint, value = '', onSave, area, row, ...p }) { const [v, set] = useState(value); useEffect(() => set(value), [value]); const C = area ? 'textarea' : 'input'; return <Field label={label} hint={hint} row={row}><C value={v} dir="auto" onChange={e => set(e.target.value)} onBlur={() => v !== value && onSave(v)} onKeyDown={e => { if (e.key === 'Enter' && !area) e.target.blur() }} {...p} /></Field> }
export const Seg = ({ label, value, options, onChange }) => <div className="seg" role="radiogroup" aria-label={label}>{options.map(([k, l, off]) => <button type="button" key={k} role="radio" aria-checked={value === k} disabled={off} className={value === k ? 'on' : ''} onClick={() => onChange(k)}>{l}</button>)}</div>
export const Bar = ({ p = 0, label }) => <div className="bar" role="progressbar" aria-label={label} aria-valuenow={Math.round(p * 100)} aria-valuemin={0} aria-valuemax={100}><i style={{ transform: `scaleX(${Math.min(1, p)})` }} /></div>
export const Chip = ({ on, color, children, ...p }) => <button type="button" className={`chip ${on ? 'on' : ''}`} aria-pressed={!!on} style={color ? { '--a': color } : undefined} {...p}>{children}</button>
export const Empty = ({ art = 'empty', title, text, children }) => <div className="empty"><Art n={art} size={180} /><h3>{title}</h3>{text && <p>{text}</p>}{children && <div className="acts">{children}</div>}</div>

export function Modal({ title, onClose, children, foot, wide, accent }) {
  const r = useRef(), id = useId()
  useEffect(() => { const d = r.current; d.showModal(); return () => d.open && d.close() }, [])
  return <dialog ref={r} className={`modal ${wide ? 'wide' : ''}`} style={accent ? { '--a': accent } : undefined} aria-labelledby={id} onCancel={e => { e.preventDefault(); onClose() }} onMouseDown={e => e.target === r.current && onClose()}>
    <div className="mbox"><header><h2 id={id}>{title}</h2><IconBtn n="close" label={t('Close')} onClick={onClose} /></header><div className="mbody">{children}</div>{foot && <footer>{foot}</footer>}</div></dialog>
}
export function Confirm({ title, text, yes, danger, run, onClose }) { return <Modal title={title} onClose={onClose} foot={<><Button onClick={onClose}>{t('Cancel')}</Button><Act kind={danger ? 'danger' : 'pri'} run={async () => { await run(); onClose() }}>{yes}</Act></>}><p>{text}</p></Modal> }
export function Menu({ items, label, icon = 'dots', children }) {
  const [o, set] = useState(false), r = useRef()
  useEffect(() => { if (!o) return; const f = e => { if (!r.current?.contains(e.target)) set(false) }, k = e => e.key === 'Escape' && set(false); addEventListener('pointerdown', f); addEventListener('keydown', k); return () => { removeEventListener('pointerdown', f); removeEventListener('keydown', k) } }, [o])
  return <div className="menu" ref={r} onClick={e => e.stopPropagation()}>{children ? <Button kind="sm" onClick={() => set(!o)} aria-expanded={o}>{children}</Button> : <IconBtn n={icon} label={label} aria-expanded={o} onClick={() => set(!o)} />}{o && <div className="pop" role="menu">{items.filter(Boolean).map((i, k) => i === '-' ? <hr key={k} /> : <button key={i.label} role="menuitem" type="button" disabled={i.off} className={i.danger ? 'danger' : ''} onClick={() => { set(false); i.run() }}>{i.icon && <Icon n={i.icon} s={17} />}{i.label}{i.on && <Icon n="check" s={15} />}</button>)}</div>}</div>
}

export function Langs({ value, onChange, source, need }) {
  const langs = useStore(s => s.boot.langs), [q, set] = useState(''), [all, setAll] = useState(false)
  const main = ['ar', 'en', 'es', 'fr', 'de', 'it', 'pt'], list = Object.entries(langs).filter(([k, l]) => k !== source && (q ? (l.name + l.native).toLowerCase().includes(q.toLowerCase()) : all || main.includes(k) || value.includes(k)))
  return <div className="langs"><div className="chips">{list.map(([k, l]) => <Chip key={k} on={value.includes(k)} disabled={need && !l[need]} onClick={() => onChange(value.includes(k) ? value.filter(x => x !== k) : [...value, k])}><b dir="auto">{l.native}</b><span>{t(l.name)}</span></Chip>)}
    {!all && !q && <Chip onClick={() => setAll(true)}>{t('More languages')}</Chip>}</div>{all && <input type="search" placeholder={t('Find a language')} aria-label={t('Find a language')} value={q} onChange={e => set(e.target.value)} />}</div>
}

let playing
export function Sample({ url, load, label, small }) {
  const [s, set] = useState('idle')
  const go = async () => {
    if (s === 'play') { playing?.pause(); return }
    playing?.pause(); set('load')
    const u = url || (await attempt(load))?.url; if (!u) return set('idle')
    const a = playing = new Audio(u); a.onended = a.onpause = () => set('idle'); a.onerror = () => set('idle'); a.play().then(() => set('play'), () => set('idle'))
  }
  return <Button kind={small ? 'sm' : ''} icon={s === 'play' ? 'pause' : 'play'} busy={s === 'load'} onClick={go}>{label}</Button>
}
export const Swatch = ({ value, onChange, label }) => <Field label={label} row><span className="swatch" style={{ background: value }}><input type="color" value={value} onChange={e => onChange(e.target.value)} /></span></Field>
