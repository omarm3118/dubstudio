import ar from './ar.json'
let lang = 'en'
export const setLang = l => { lang = l }
/** English text is its own key, so a missing translation can only ever fall back to readable English. */
export const t = s => {
  if (lang !== 'ar' || !s) return s
  if (ar[s]) return ar[s]
  const m = /^(about )?([\d.]+) (min|h|d)( ago)?$/.exec(s)
  if (m) { const u = { min: 'دقيقة', h: 'ساعة', d: 'يوم' }[m[3]]; return `${m[1] ? 'حوالي ' : m[4] ? 'قبل ' : ''}${m[2]} ${u}` }
  return s
}
