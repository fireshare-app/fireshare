import { mediaTitle } from '../../common/utils'

// How a video or an image is described, in words.

const ASPECTS = [
  [16 / 9, '16:9'],
  [21 / 9, '21:9'],
  [64 / 27, '21:9'],
  [32 / 9, '32:9'],
  [4 / 3, '4:3'],
  [3 / 2, '3:2'],
  [1, '1:1'],
  [9 / 16, '9:16'],
  [3 / 4, '3:4'],
  [2 / 3, '2:3'],
  [16 / 10, '16:10'],
]

export const aspectName = (w, h) => {
  if (!w || !h) return null
  const r = w / h
  const hit = ASPECTS.find(([v]) => Math.abs(v - r) / v < 0.02)
  return hit ? hit[1] : null
}

export const aspectRatioOf = (info) => Number(((info?.width || 16) / (info?.height || 9)).toFixed(6))

/** Taller than wide enough that the space beside it is worth more than the space under it. */
export const isTall = (info) => aspectRatioOf(info) < 0.9

export const plural = (n, word) => `${n.toLocaleString()} ${word}${n === 1 ? '' : 's'}`

/** "1440p", or "1080p vertical". */
export const linesOf = (width, height) =>
  width && height ? `${Math.min(width, height)}p${isTall({ width, height }) ? ' vertical' : ''}` : null

/** "5 megapixels", with a decimal while that says something. */
export const megapixels = (width, height) => {
  const mp = (width * height) / 1e6
  if (!mp) return null
  const shown = mp >= 10 ? Math.round(mp) : Number(mp.toFixed(1))
  return shown < 0.1 ? null : `${shown} megapixel${shown === 1 ? '' : 's'}`
}

const DATE = { month: 'short', day: 'numeric' }
const TIME = { hour: 'numeric', minute: '2-digit' }

/** "Feb 12, 9:14 PM", with the year when it isn't this one. */
export const dateAndTime = (iso) => {
  const d = new Date(iso)
  const year = d.getFullYear() === new Date().getFullYear() ? {} : { year: 'numeric' }
  return `${d.toLocaleDateString(undefined, { ...DATE, ...year })}, ${timeOf(iso)}`
}

export const timeOf = (iso) => new Date(iso).toLocaleTimeString(undefined, TIME)

/** "8:47 to 9:41 PM". */
export const timeSpan = (from, to) => {
  const [a, b] = [timeOf(from), timeOf(to)]
  if (a === b) return a
  const half = (text) => text.match(/\s?[AP]M$/i)?.[0]
  return `${half(a) && half(a) === half(b) ? a.slice(0, -half(a).length) : a} to ${b}`
}

export const partOfDay = (iso) => {
  const hour = new Date(iso).getHours()
  return hour < 5 || hour >= 22 ? 'night' : hour < 12 ? 'morning' : hour < 17 ? 'afternoon' : 'evening'
}

export const titleOf = mediaTitle
