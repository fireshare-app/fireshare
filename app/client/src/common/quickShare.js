import { getSetting } from './utils'

export const QUICK_SHARE_PATH = '/quick'
// With a dash, so it is never a link's code.
export const QUICK_SHARE_ADMIN_PATH = '/quick/all-uploads'

const VIDEO_EXTENSIONS = ['mp4', 'm4v', 'mov', 'webm']
const IMAGE_EXTENSIONS = ['jpg', 'jpeg', 'png', 'webp', 'gif', 'avif']

export const quickShareOn = (uiConfig = getSetting('ui_config')) => uiConfig?.quick_share?.enabled === true

/** Whether signed-out visitors get nothing but Quick Share. */
export const quickShareOnly = (uiConfig = getSetting('ui_config')) => quickShareOn(uiConfig) && uiConfig.quick_share.only === true

/** Whether only the upload box on other sites takes uploads, and /quick just lists the visitor's own. */
export const quickShareEmbedOnly = (uiConfig = getSetting('ui_config')) => quickShareOn(uiConfig) && uiConfig.quick_share.embed_only === true

/** The way to upload, as a button's label and where it goes: this server's page, or the site with
 * the upload box. Null when there is none to name. */
export const uploadAction = (label, uiConfig = getSetting('ui_config')) => {
  if (!quickShareOn(uiConfig)) return null
  if (!quickShareEmbedOnly(uiConfig)) return { label, to: QUICK_SHARE_PATH }
  const site = uiConfig.quick_share.upload_site
  return site ? { label, href: site } : null
}

/** The address to give people: on the server's share link domain, when it has one. That may be
 * typed without https://. */
export const quickShareUrl = (code) => {
  const chosen = getSetting('ui_config')?.shareable_link_domain?.trim()
  const domain = (chosen ? (/^https?:\/\//i.test(chosen) ? chosen : `https://${chosen}`) : window.location.origin).replace(/\/+$/, '')
  return code ? `${domain}/q/${code}` : `${domain}${QUICK_SHARE_PATH}`
}
/** What to paste into another site's page. The box fills whatever height it is given. From this
 * server itself: a share link domain may only forward the links. */
export const embedCode = () =>
  `<iframe src="${window.location.origin}${QUICK_SHARE_PATH}/embed" title="Upload a video or image" width="100%" height="420" style="border:0;max-width:640px" allow="clipboard-write"></iframe>`
export const withoutScheme = (url) => url.replace(/^https?:\/\//, '')

/** 'video', 'image' or null, by the file's name. */
export const kindOf = (name) => {
  const extension = String(name || '').split('.').pop().toLowerCase()
  if (VIDEO_EXTENSIONS.includes(extension)) return 'video'
  return IMAGE_EXTENSIONS.includes(extension) ? 'image' : null
}
export const accepted = (accept) =>
  [...(accept === 'images' ? [] : VIDEO_EXTENSIONS), ...(accept === 'videos' ? [] : IMAGE_EXTENSIONS)]
    .map((e) => `.${e}`)
    .join(',')
/** "video or image", as this server takes them. */
export const takes = (accept) => ({ videos: 'video', images: 'image' })[accept] || 'video or image'

const DAY = 24 * 60 * 60 * 1000
/** "Deleted in 13 days", "Deleted tomorrow", "Deleted in 3 hours", or null when it is kept. */
export const deletedIn = (expiresAt) => {
  if (!expiresAt) return null
  const left = new Date(expiresAt).getTime() - Date.now()
  if (left > 2 * DAY) return `Deleted in ${Math.round(left / DAY)} days`
  if (left > DAY) return 'Deleted tomorrow'
  const hours = Math.round(left / (60 * 60 * 1000))
  return hours > 1 ? `Deleted in ${hours} hours` : 'Deleted within the hour'
}

export const views = (count) => `${(count || 0).toLocaleString()} view${count === 1 ? '' : 's'}`

export const clock = (seconds) => {
  const total = Math.max(0, Math.round(seconds || 0))
  const parts = [Math.floor(total / 3600), Math.floor(total / 60) % 60, total % 60]
  const shown = parts[0] ? parts : parts.slice(1)
  return shown.map((v, i) => (i ? String(v).padStart(2, '0') : v)).join(':')
}

// ---- The uploads this browser made: [{ code, key }], newest first ----

const STORE = 'quick_shares'
export const remembered = () => {
  try {
    const list = JSON.parse(localStorage.getItem(STORE))
    return Array.isArray(list) ? list.filter((s) => s?.code && s?.key) : []
  } catch {
    return []
  }
}
// Those of this page's own uploads, for when the browser wouldn't store them.
const keys = new Map()
/** What this browser was given to change or delete one it uploaded, if it did. */
export const keyOf = (code) => remembered().find((s) => s.code === code)?.key ?? keys.get(code)
const save = (list) => {
  try {
    localStorage.setItem(STORE, JSON.stringify(list.slice(0, 100)))
  } catch {
    // Storage is off or full: the link still works, this browser just won't list it.
  }
}
export const remember = ({ code, key }) => {
  keys.set(code, key)
  save([{ code, key }, ...remembered().filter((s) => s.code !== code)])
}
export const forgetAll = (codes) => {
  codes.forEach((code) => keys.delete(code))
  save(remembered().filter((s) => !codes.includes(s.code)))
}
export const forget = (code) => forgetAll([code])
