import { getSetting } from './utils'

// Who can use the website, and what everyone else sees (server: website.py).
//
// The admin config has them under app_config: website_access and website_front_page, which
// are null until someone chooses. Until then the two settings from before say it.

export const EVERYONE = 'everyone'
export const ACCOUNTS = 'accounts'
export const ADMINS = 'admins'

/** { access, front } by the admin config, a front page that is turned off being the sign-in page. */
export const websiteOf = (config, hearth = getSetting('ui_config')?.hearth) => {
  const app = config?.app_config || {}
  const quick = config?.quick_share || {}
  const access =
    app.website_access || (app.require_login_to_browse || (quick.enabled && quick.only) ? ACCOUNTS : EVERYONE)
  const front = app.website_front_page || (quick.only ? 'quick_share' : 'login')
  const off = (front === 'quick_share' && !quick.enabled) || (front === 'hearth' && hearth === 'off')
  return { access, front: off ? 'login' : front }
}

/** The admin config with these chosen. Always both: one alone would leave the other to the old settings. */
export const withWebsite = (config, { access, front }) => ({
  ...config,
  app_config: { ...config.app_config, website_access: access, website_front_page: front },
})

const shown = (uiConfig) => uiConfig?.website || {}

/** Whether visitors get a page of their own instead of the library, by the public config. */
export const visitorsHaveOwnPage = (uiConfig = getSetting('ui_config')) => {
  const { access, front } = shown(uiConfig)
  return access === ADMINS || (access === ACCOUNTS && front !== 'login')
}

/** Whether signing in here is for administrators, so no page asks a visitor to. */
export const adminsOnly = (uiConfig = getSetting('ui_config')) => shown(uiConfig).access === ADMINS
