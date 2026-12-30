import _ from 'lodash'
import { isIpAddress } from './hearth'

// Settings save themselves as they are changed (views/Settings.js). What decides which
// changes may, and how they are laid over what the server holds, is here.

/** Every leaf path where two configs differ. Arrays count as one value. */
export const changedPaths = (a, b, prefix = []) => {
  if (_.isEqual(a, b)) return []
  const nested = (v) => v === undefined || _.isPlainObject(v)
  if (nested(a) && nested(b)) {
    const keys = _.union(Object.keys(a || {}), Object.keys(b || {}))
    return keys.flatMap((k) => changedPaths(a?.[k], b?.[k], [...prefix, k]))
  }
  return [prefix]
}

/** `onto` with the given paths as they are in `from`. Neither is changed. */
export const withPaths = (onto, from, paths) => {
  const result = _.cloneDeep(onto)
  for (const path of paths) {
    const value = _.get(from, path)
    if (value === undefined) _.unset(result, path)
    else _.setWith(result, path, _.cloneDeep(value), (v) => (_.isPlainObject(v) ? v : {}))
  }
  return result
}

/** `onto` with what was changed between `base` and `edited`. */
export const rebase = (base, edited, onto) => withPaths(onto, edited, changedPaths(base, edited))

export const isValidDiscordWebhook = (url) => /^https:\/\/discord\.com\/api\/webhooks\/\d{17,20}\/[\w-]{60,}$/.test(url)
export const isValidGenericWebhook = (url) => /^https?:\/\/[^\s/$.?#].[^\s]*$/.test(url)

// Fewer days than before deletes things for good, so it waits for a click. For VODs and
// Hearth's messages 0 is forever; for the trash it is no trash at all.
const shorter = (next, saved, forever) => {
  const span = (v) => (forever && !Number(v) ? Infinity : Number(v))
  return span(next) < span(saved)
}

const RULES = {
  'integrations.discord_webhook_url': (url) => (url && !isValidDiscordWebhook(url) ? 'invalid' : null),
  'integrations.generic_webhook_url': (url) => (url && !isValidGenericWebhook(url) ? 'invalid' : null),
  'app_config.trash_retention_days': (days, saved) =>
    days === '' ? 'invalid' : shorter(days, saved ?? 30, false) ? 'confirm' : null,
  'live_streaming.vod_retention_days': (days, saved) => (shorter(days, saved, true) ? 'confirm' : null),
  'hearth.keep_messages_days': (days, saved) => (shorter(days, saved, true) ? 'confirm' : null),
  'hearth.private_keep_days': (days, saved) => (shorter(days, saved ?? 14, false) ? 'confirm' : null),
  'hearth.public_ip': (ip) => (ip && !isIpAddress(ip) ? 'invalid' : null),
}

/**
 * The changes in a draft: `ready` to be saved, `confirm` for those that delete things and
 * wait for a click, and `invalid` for those that can't be saved as they are. Each a list of
 * paths.
 */
export const sortChanges = (saved, draft) => {
  const sorted = { ready: [], confirm: [], invalid: [] }
  for (const path of changedPaths(saved, draft)) {
    const held = RULES[path.join('.')]?.(_.get(draft, path), _.get(saved, path))
    sorted[held || 'ready'].push(path)
  }
  return sorted
}
