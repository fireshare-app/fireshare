// What the editor says about an edit before and while it renders, and where its
// preview plays from: pure functions of the edit, the video and the server's facts.
import { TRANSITION_NAMES, audioForServer, fmt, fmtShort, frameSize, isPlainSegment, layout, sourceKeys, speedOf } from './editModel'
import { andList, codecName } from './ui'
import { getVideoSources } from '../../common/utils'
import { TONEMAP_LABELS } from '../modal/TonemapCompareModal'

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`

/** Whether nothing is done to the picture but cutting it. */
const isPlain = (edit) => edit.segments.length === 1 && isPlainSegment(edit.segments[0]) && !edit.frame && !edit.texts?.some((t) => t.text.trim())

/** Whether the edit plays the whole video as it is: one segment end to end, its own
 * sound. Rendering it is a revert. */
export const isWhole = (edit, tracks, duration) =>
  isPlain(edit) &&
  edit.segments[0].in <= 0.01 &&
  edit.segments[0].out >= duration - 0.01 &&
  !audioForServer(edit.audio, tracks)

/** Whether the server makes a plain crop of it (a stream copy, no re-encode). */
export const isPlainCrop = (edit, tracks) => isPlain(edit) && !audioForServer(edit.audio, tracks)

/** The audio of an edit in words: "Game, Microphone and Discord mixed into one track". */
export const audioText = (view, tracks, { short = false } = {}) => {
  const audio = audioForServer(view, tracks)
  if (!audio) return null
  if (audio.mode === 'one') return short ? tracks[audio.one]?.name : `track ${audio.one + 1}, ${tracks[audio.one]?.name}, only`
  const names = audio.tracks.filter((t) => t.on).map((t) => tracks[t.index]?.name)
  let text = names.length > 1 ? `${andList(names)} mixed${short ? '' : ' into one track'}` : names.length ? `${names[0]}${short ? '' : ' at its own level'}` : 'Silent'
  if (!short && audio.loudnorm) text += ', loudness evened out'
  if (!short && audio.keep_originals) text += '; the original tracks kept after it'
  return text
}

/** The details that differ from the saved ones, as words: "new title and 3 tags". */
export const detailChanges = (saved, details, thumbnail) => {
  if (!saved || !details) return []
  const out = []
  if (details.title.trim() !== saved.title.trim()) out.push('new title')
  if (details.description !== saved.description) out.push('description')
  const tagKey = (tags) =>
    tags
      .map((t) => t.name.toLowerCase())
      .sort()
      .join(',')
  if (tagKey(details.tags) !== tagKey(saved.tags)) out.push(plural(details.tags.length, 'tag'))
  if ((details.game?.id ?? null) !== (saved.game?.id ?? null)) out.push(details.game ? 'game' : 'no game')
  if (details.date !== saved.date || (details.date && details.time !== saved.time)) out.push('recorded date')
  if (details.uploader !== saved.uploader) out.push('uploader')
  if (details.private !== saved.private) out.push(details.private ? 'private' : 'public')
  if (details.commentsOff !== saved.commentsOff) out.push(details.commentsOff ? 'comments off' : 'comments on')
  if (JSON.stringify(details.viewerTracks) !== JSON.stringify(saved.viewerTracks))
    out.push(details.viewerTracks ? 'audio choice' : 'no audio choice')
  if (thumbnail) out.push('thumbnail')
  return out
}

/** The bullet points of the confirm dialog: [[bold, rest], ...]. */
export const confirmItems = ({ edit, tracks, source, tonemap, tonemapChanged, details }) => {
  const items = []
  const lay = layout(edit)
  if (isWhole(edit, tracks, source.duration)) items.push(['The whole video', `, ${fmt(source.duration)}, as it was uploaded`])
  else items.push([plural(edit.segments.length, 'segment'), `, ${fmt(lay.total)} cut from ${fmtShort(source.duration)}`])
  const joined = edit.transitions.filter((t) => t.type !== 'cut')
  if (joined.length)
    items.push([plural(joined.length, 'transition'), `: ${[...new Set(joined.map((t) => TRANSITION_NAMES[t.type].toLowerCase()))].join(', ')}`])
  const paced = edit.segments.filter((s) => speedOf(s) !== 1)
  if (paced.length) items.push(['Speed', `: ${paced.length === 1 ? `one segment at ${speedOf(paced[0])}×` : `${plural(paced.length, 'segment')} slowed down or sped up`}`])
  if (edit.frame) items.push([edit.frame.shape, `: ${edit.frame.mode === 'fill' ? 'cropped to fill the frame' : 'the whole picture over a blurred copy'}`])
  const texts = (edit.texts || []).filter((t) => t.text.trim())
  if (texts.length) items.push([plural(texts.length, 'text'), ' on the video'])
  const muted = edit.segments.filter((s) => s.audio === false).length
  const audio = audioText(edit.audio, tracks)
  if (audio || muted) items.push(['Audio', `: ${[audio, muted ? `${plural(muted, 'segment')} muted` : null].filter(Boolean).join('; ')}`])
  if (source.is_hdr && (tonemapChanged || tonemap)) items.push(tonemap ? ['Tone mapped', ` to SDR with ${TONEMAP_LABELS[tonemap]}`] : ['Kept in HDR', ', no SDR copy'])
  if (details.length) items.push(['Details', `: ${andList(details)}. These save right away.`])
  return items
}

/** Roughly how long the render takes and how big the file is. */
export const estimate = ({ edit, tracks, source, state, tonemap }) => {
  const lay = layout(edit)
  const length = lay.total
  const out = frameSize(edit, source.width || 1920, source.height || 1080)
  const megapixels = (out.width * out.height) / 1e6
  const work = length * megapixels
  const crop = isPlainCrop(edit, tracks)
  const speeds = state.speeds
  const tonemapping = source.is_hdr && tonemap
  let seconds = 2
  if (!crop) seconds += work / Math.max(speeds.render, 0.01)
  if (tonemapping) seconds += work / Math.max(speeds.tonemap, 0.01)
  // Measured over the whole step, all its copies, by the original's size.
  if (state.heights?.length) seconds += work / Math.max(speeds.copies, 0.01)
  const hevc = /hevc|265/.test(state.encoder_name || '')
  let size
  if (crop) size = source.size && source.duration ? (source.size * length) / source.duration : null
  else {
    const fps = source.fps || 30
    const bitsPerSecond = out.width * out.height * fps * 0.07 * (hevc ? 0.6 : 1) + 192000
    size = (bitsPerSecond * length) / 8
  }
  return {
    seconds,
    size,
    codec: crop ? codecName(source.codec) : hevc ? 'HEVC' : 'H.264',
    // The same render on the CPU, for the failed panel's "Try again on the CPU".
    cpu: crop ? seconds : (work / Math.max(speeds.render, 0.01)) * (state.gpu ? 4 : 1) + (tonemapping ? work / Math.max(speeds.tonemap, 0.01) : 0),
  }
}

const PREVIEW_DESCRIPTIONS = {
  '720': 'Smooth on any machine. Uses the 720p copy Fireshare already made.',
  '1080': 'Sharper. Also already made, a little more to stream.',
  sdr: 'Full size and tone mapped, so it looks right on any screen.',
}

/**
 * Where the preview can play from: the copies of the whole video, while it has no crop
 * or edit of its own (theirs would not match the original's times), and the original.
 */
export const previewOptions = (videoId, video) => {
  const info = video.info || {}
  const ext = video.extension
  const options = []
  if (!info.has_crop) {
    const sources = getVideoSources(videoId, info, ext)
    const at = (label) => sources.find((s) => s.label === label && !s.hls)
    const sdr = sources.find((s) => s.variant === 'sdr')
    const toneMapped = Boolean(info.is_hdr && info.has_sdr)
    if (at('720p')) options.push({ key: '720', name: '720p copy', short: '720p', desc: PREVIEW_DESCRIPTIONS['720'], url: at('720p').src, sdr: toneMapped })
    if (at('1080p'))
      options.push({ key: '1080', name: '1080p copy', short: '1080p', desc: PREVIEW_DESCRIPTIONS['1080'], url: at('1080p').src, sdr: toneMapped })
    if (sdr) options.push({ key: 'sdr', name: 'SDR copy', short: 'SDR', desc: PREVIEW_DESCRIPTIONS.sdr, url: sdr.src, sdr: true })
  }
  const original = getVideoSources(videoId, info, ext, { forceOriginal: true })[0]
  const heavy = info.is_hdr || (info.original_height || info.height || 0) > 1440
  options.push({
    key: 'orig',
    name: `Original ${info.original_width || info.width}×${info.original_height || info.height}${info.is_hdr ? ' HDR' : ''}`,
    short: 'original',
    desc: heavy ? 'Full detail, but heavy: a large or 10-bit file may stutter in some browsers.' : 'Full detail, straight from the file.',
    url: original?.src,
    sdr: false,
  })
  return options
}

/** "Every clip is fitted to 1920×1080 at 60 fps. …", what joining the clips does to them. */
export const montageNote = (edit, clips, size, fps, base) => {
  const all = sourceKeys(edit)
    .filter((k) => k || edit.segments.some((s) => !s.source))
    .map((k) => clips[k])
    .filter((c) => c && !c.gone)
  const hdr = all.filter((c) => c.is_hdr)
  const lines = [`Every clip is fitted to ${size.width}×${size.height}${fps ? ` at ${Math.round(fps)} fps` : ''}.`]
  if (hdr.length && hdr.length < all.length)
    lines.push(`${andList(hdr.map((c) => `“${c.title}”`))} ${hdr.length > 1 ? 'are HDR and become' : 'is HDR and becomes'} SDR to match the others.`)
  if (base && !base.editable) lines.push(`You can’t edit “${base.title}”, so this is the version viewers see.`)
  return lines.join(' ')
}

/** The rendered file, for the done panel's viewer: the SDR copy where there is one. */
export const renderedUrl = (videoId, video) => {
  const sources = getVideoSources(videoId, video.info, video.extension).filter((s) => !s.hls)
  return (sources.find((s) => s.variant === 'sdr') || sources.find((s) => s.selected) || sources[0])?.src
}
