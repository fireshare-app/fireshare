import { clock } from '../live/liveUi'
import { getPublicWatchUrl } from '../../common/utils'

/** The address links to this server start with: its own, or the domain set for sharing. */
export const shareOrigin = () => getPublicWatchUrl().replace(/\/w\/$/, '')

export const startText = (seconds) => clock(Math.max(0, Math.floor(seconds || 0)))

/** The seconds in "75", "1:15" or "1:02:03", or null when it is none of those. */
export const readStart = (text) => {
  const parts = text.trim().split(':')
  if (parts.length > 3 || parts.some((p) => !/^\d+$/.test(p))) return null
  return parts.reduce((total, p) => total * 60 + Number(p), 0)
}

const MINUTE = 60 * 1000
const HOUR = 60 * MINUTE
const DAY = 24 * HOUR
const count = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`

const daysAgo = (then, now) => {
  const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const days = Math.round((midnight(now) - midnight(then)) / DAY)
  return days <= 0 ? 'today' : days === 1 ? 'yesterday' : `${days} days ago`
}

/** "6 days left", "Expired yesterday" or "Turned off today". */
export const endText = (link, now = new Date()) => {
  const end = new Date(link.ended_at)
  const left = end - now
  if (link.state === 'off') return `Turned off ${daysAgo(end, now)}`
  if (link.state === 'expired' || left <= 0) return `Expired ${daysAgo(end, now)}`
  if (left > 1.5 * DAY) return `${count(Math.round(left / DAY), 'day')} left`
  if (left > 1.5 * HOUR) return `${count(Math.round(left / HOUR), 'hour')} left`
  return `${count(Math.max(1, Math.round(left / MINUTE)), 'minute')} left`
}

/** The page address of an embed, with only the options that are on. */
export const embedUrl = (origin, videoId, { start, autoplay, loop }) => {
  const query = [start && `t=${start}`, autoplay && 'autoplay=1', loop && 'loop=1'].filter(Boolean).join('&')
  return `${origin}/embed/${videoId}${query ? `?${query}` : ''}`
}
