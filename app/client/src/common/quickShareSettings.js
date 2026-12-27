// What a server starts with (constants.py DEFAULT_CONFIG has the same).
const DEFAULTS = {
  enabled: false,
  only: false,
  show_login: true,
  accept: 'both',
  max_size_mb: 250,
  max_minutes: 10,
  expire_days: 14,
  uploads_per_hour: 10,
  storage: 'local',
  storage_gb: 20,
  daily_gb: 20,
  monthly_gb: 500,
  embed_sites: [],
  embed_only: false,
  embed_css: '',
}

/** The longest CSS the server keeps for the upload box on other sites (quick_share.py). */
export const EMBED_CSS_MAX = 20000

/** The quick_share section of config.json with every setting in it. */
export const clean = (section) => ({ ...DEFAULTS, ...section })

/** A site as the server keeps one (quick_share.py site): scheme and host. Null for anything else. */
export const siteOf = (text) => {
  const typed = text.trim().toLowerCase()
  const [scheme, , host] = (typed.includes('://') ? typed : `https://${typed}`).split('/')
  const site = `${scheme}//${host}`
  return /^https?:\/\/(\*\.)?[a-z0-9-]+(\.[a-z0-9-]+)*(:[0-9]{1,5})?$/.test(site) ? site : null
}
