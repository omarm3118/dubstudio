import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { Icon } from './icons'
import { t } from './i18n'
import { attempt, useStore } from './api'

/** White symbol on a coloured rounded square, used to tell kinds of work and settings apart. */
export const Tile = ({ n, color, s = 36 }) => <span className="tile" style={{ '--c': color, width: s, height: s }}><Icon n={n} s={Math.round(s * .58)} fill /></span>
/** Sticky bar at the top of a page. It doubles as the window's title bar. */
export const Toolbar = ({ title, children }) => <header className="tb"><div className="t clip">{title}</div>{children}</header>
export const Group = ({ title, foot, children }) => <section className="group">{title && <h3>{title}</h3>}<div className="card">{children}</div>{foot && <p className="foot">{foot}</p>}</section>

export const Button = ({ children, icon, kind = '', busy, ...p }) => <button type="button" className={`btn ${kind}`} {...p} disabled={busy || p.disabled}>{busy ? <span className="spin" /> : icon && <Icon n={icon} s={16} fill={icon === 'play' || icon === 'pause'} />}{children && <span>{children}</span>}</button>
export const IconBtn = ({ n, label, on, s = 18, fill, ...p }) => <button type="button" className={`ibtn ${on ? 'on' : ''}`} title={label} aria-label={label} aria-pressed={on === undefined ? undefined : !!on} {...p}><Icon n={n} s={s} fill={fill || on} /></button>
/** Button that shows it is working until its action settles. */
export function Act({ run, ok, ...p }) { const [b, set] = useState(false), on = useRef(true); useEffect(() => { on.current = true; return () => { on.current = false } }, []); return <Button {...p} busy={b} onClick={async () => { set(true); await attempt(run, ok); on.current && set(false) }} /> }

export const Field = ({ label, hint, children, row }) => <label className={`field ${row ? 'row' : ''}`}>{label && <span className="lbl">{label}{hint && <small>{hint}</small>}</span>}{children}</label>
/** Titled block for controls made of several buttons. */
export const Part = ({ label, hint, children }) => <div className="field" role="group" aria-label={label}><span className="lbl">{label}{hint && <small>{hint}</small>}</span>{children}</div>
export const Toggle = ({ label, hint, value, onChange, disabled }) => <label className={`field row toggle ${disabled ? 'off' : ''}`}><span className="lbl">{label}{hint && <small>{hint}</small>}</span><input type="checkbox" role="switch" checked={!!value} disabled={disabled} onChange={e => onChange(e.target.checked)} /><i /></label>
export function Slider({ label, hint, value, min, max, step = 1, unit = '', format, onChange, marks }) {
  const [v, set] = useState(value); useEffect(() => set(value), [value])
  const save = () => v !== value && onChange(v)
  return <div className="field" style={{ gap: 4 }}><div className="spread"><span>{label}</span><output>{format ? format(v) : `${v}${unit}`}</output></div>{hint && <small className="hint" style={{ margin: 0 }}>{hint}</small>}
    <input type="range" aria-label={label} min={min} max={max} step={step} value={v} style={{ '--p': `${(v - min) / (max - min) * 100}%` }} onChange={e => set(+e.target.value)} onPointerUp={save} onKeyUp={save} onBlur={save} />{marks && <div className="marks">{marks.map(m => <span key={m}>{m}</span>)}</div>}</div>
}
export const Pick = ({ label, value, options, onChange }) => <span className="sel"><select aria-label={label} value={value ?? ''} onChange={e => onChange(e.target.value)}>{options.map(o => <option key={o[0]} value={o[0]} disabled={o[2]}>{o[1]}</option>)}</select><Icon n="down" s={14} /></span>
export const Select = ({ label, hint, row = true, ...p }) => <Field label={label} hint={hint} row={row}><Pick {...p} label={label} /></Field>
export function Text({ label, hint, value = '', onSave, area, row, ...p }) { const [v, set] = useState(value); useEffect(() => set(value), [value]); const C = area ? 'textarea' : 'input'; return <Field label={label} hint={hint} row={row}><C value={v} dir="auto" onChange={e => set(e.target.value)} onBlur={() => v !== value && onSave(v)} onKeyDown={e => { if (e.key === 'Enter' && !area) e.target.blur() }} {...p} /></Field> }
export const Seg = ({ label, value, options, onChange }) => <div className="seg" role="radiogroup" aria-label={label}>{options.map(([k, l, off]) => <button type="button" key={k} role="radio" aria-checked={value === k} disabled={off} className={value === k ? 'on' : ''} onClick={() => onChange(k)}>{l}</button>)}</div>
export const Bar = ({ p = 0, label }) => <div className="bar" role="progressbar" aria-label={label} aria-valuenow={Math.round(p * 100)} aria-valuemin={0} aria-valuemax={100}><i style={{ transform: `scaleX(${Math.min(1, p)})` }} /></div>
export const Ring = ({ p = 0 }) => <div className="ring" role="progressbar" aria-label={t('Progress')} aria-valuenow={Math.round(p * 100)} aria-valuemin={0} aria-valuemax={100}><svg viewBox="0 0 132 132"><circle cx="66" cy="66" r="60" /><circle cx="66" cy="66" r="60" strokeDasharray="377" strokeDashoffset={377 * (1 - Math.max(.004, Math.min(1, p)))} /></svg><b className="num" dir="ltr">{Math.round(p * 100)}%</b></div>
export const Chip = ({ on, children, ...p }) => <button type="button" className={`chip ${on ? 'on' : ''}`} aria-pressed={!!on} {...p}>{on && <Icon n="check" s={13} />}{children}</button>
export const Empty = ({ icon = 'folder', title, text, children }) => <div className="empty"><Icon n={icon} s={52} /><h2>{title}</h2>{text && <p>{text}</p>}{children && <div className="acts">{children}</div>}</div>

export function useDialog() { const r = useRef(); useEffect(() => { const d = r.current; if (!d.open) d.showModal(); (d.querySelector('[data-focus]') || d).focus(); return () => d.open && d.close() }, []); return r }
export function Modal({ title, onClose, children, foot, wide, tile }) {
  const r = useDialog(), id = useId()
  return <dialog ref={r} tabIndex={-1} className={`modal ${wide ? 'wide' : ''}`} aria-labelledby={id} onCancel={e => { e.preventDefault(); onClose() }} onMouseDown={e => e.target === r.current && onClose()}>
    <div className="mbox"><header>{tile}<h2 id={id} className="clip" dir="auto">{title}</h2><IconBtn n="close" s={16} label={t('Close')} onClick={onClose} /></header><div className="mbody">{children}</div>{foot && <footer>{foot}</footer>}</div></dialog>
}
export function Confirm({ title, text, yes, danger, run, onClose }) { return <Modal title={title} onClose={onClose} foot={<><Button onClick={onClose}>{t('Cancel')}</Button><Act kind={danger ? 'danger' : 'pri'} run={async () => { await run(); onClose() }}>{yes}</Act></>}><p>{text}</p></Modal> }

/** Pop-up menu in the browser's top layer, so panes and sheets never clip it. */
export function Menu({ items, label, icon = 'dots', children, kind = '', s }) {
  const id = useId(), pop = useRef(), btn = useRef(), [o, set] = useState(false), list = o ? items.filter(Boolean) : [], icons = list.some(i => i.icon || i.on !== undefined)
  useLayoutEffect(() => {
    if (!o) return
    const p = pop.current, b = btn.current.getBoundingClientRect(), w = p.offsetWidth, h = p.offsetHeight, rtl = document.documentElement.dir === 'rtl'
    const x = rtl ? b.left : b.right - w, y = b.bottom + 5 + h > innerHeight - 8 ? Math.max(8, b.top - h - 5) : b.bottom + 5
    p.style.left = Math.min(innerWidth - w - 8, Math.max(8, x)) + 'px'; p.style.top = y + 'px'; p.style.visibility = 'visible'
  }, [o])
  const keys = e => { const d = { ArrowDown: 1, ArrowUp: -1 }[e.key]; if (!d) return; e.preventDefault(); e.stopPropagation(); const l = [...pop.current.querySelectorAll('button:not(:disabled)')], i = l.indexOf(document.activeElement); l[(i + d + l.length) % l.length]?.focus() }
  const p = { popoverTarget: id, 'aria-expanded': o, 'aria-haspopup': 'menu' }
  return <span ref={btn} style={{ display: 'inline-flex' }} onClick={e => e.stopPropagation()} onKeyDown={keys}>{children ? <Button kind={kind} icon={icon === 'dots' ? null : icon} {...p}>{children}</Button> : <IconBtn n={icon} s={s} label={label} {...p} />}
    <div ref={pop} id={id} popover="auto" className="pop" role="menu" aria-label={label} style={{ visibility: 'hidden' }} onToggle={e => { if (e.newState !== 'open') pop.current && (pop.current.style.visibility = 'hidden'); set(e.newState === 'open') }}>{list.map((i, k) => i === '-' ? <hr key={k} /> : <button key={k} role="menuitem" type="button" disabled={i.off} className={i.danger ? 'danger' : ''} onClick={() => { pop.current.hidePopover(); i.run() }}>{i.icon ? <Icon n={i.icon} s={16} /> : icons && <span className="blank" />}<span className="clip" dir="auto">{i.label}</span>{i.on && <Icon n="check" s={14} />}</button>)}</div></span>
}

export function Langs({ value, onChange, source, need }) {
  const langs = useStore(s => s.boot.langs), [q, set] = useState(''), [all, setAll] = useState(false)
  const main = ['ar', 'en', 'es', 'fr', 'de', 'it', 'pt'], list = Object.entries(langs).filter(([k, l]) => k !== source && (q ? (l.name + l.native + t(l.name)).toLowerCase().includes(q.toLowerCase()) : all || main.includes(k) || value.includes(k)))
  return <div className="langs">{all && <input type="search" placeholder={t('Find a language')} aria-label={t('Find a language')} value={q} onChange={e => set(e.target.value)} />}<div className="chips">{list.map(([k, l]) => <Chip key={k} on={value.includes(k)} disabled={need && !l[need]} title={t(l.name)} onClick={() => onChange(value.includes(k) ? value.filter(x => x !== k) : [...value, k])}><bdi>{l.native}</bdi></Chip>)}
    {!all && !q && <button type="button" className="btn ghost" onClick={() => setAll(true)}>{t('More languages')}</button>}</div></div>
}

let playing
export function Sample({ url, load, label, icon }) {
  const [s, set] = useState('idle')
  const go = async e => {
    e?.stopPropagation()
    if (s === 'play') { playing?.pause(); return }
    playing?.pause(); set('load')
    const u = url || (await attempt(load))?.url; if (!u) return set('idle')
    const a = playing = new Audio(u); a.onended = a.onpause = () => set('idle'); a.onerror = () => set('idle'); a.play().then(() => set('play'), () => set('idle'))
  }
  if (icon) return <button type="button" className="ibtn" title={label} aria-label={label} onClick={go}>{s === 'load' ? <span className="spin" /> : <Icon n={s === 'play' ? 'pause' : 'play'} s={icon} fill />}</button>
  return <Button kind="sm" icon={s === 'play' ? 'pause' : 'play'} busy={s === 'load'} onClick={go}>{label}</Button>
}
export const Swatch = ({ value, onChange, label }) => <Field label={label} row><span className="swatch" style={{ background: value }}><input type="color" value={value} onChange={e => onChange(e.target.value)} /></span></Field>
