import React from 'react'
import { useMediaQuery, useTheme } from '@mui/material'

import { dialogPaperSx, fullScreenDialogPaperSx } from './modalStyles'

let isLocalhost =
  (window.location.hostname.indexOf('localhost') >= 0 || window.location.hostname.indexOf('127.0.0.1') >= 0) &&
  window.location.port !== ''
export const getServedBy = () => {
  // When running `vite` over LAN IP, hostname is not localhost
  // but static content is still served by the dev server proxy, not nginx.
  const isDevClient = process.env.NODE_ENV === 'development' && window.location.port !== ''
  return isLocalhost || isDevClient ? 'flask' : 'nginx'
}

export const getUrl = () => {
  const portWithColon = window.location.port ? `:${window.location.port}` : ''
  return isLocalhost
    ? `http://${window.location.hostname}:${import.meta.env.VITE_SERVER_PORT || window.location.port}`
    : `${window.location.protocol}//${window.location.hostname}${portWithColon}`
}

export const getPublicWatchUrl = () => {
  const shareableLinkDomain = getSetting('ui_config')?.['shareable_link_domain']
  if (shareableLinkDomain) {
    return `${shareableLinkDomain}/w/`
  }
  const portWithColon = window.location.port ? `:${window.location.port}` : ''
  return isLocalhost
    ? `http://${window.location.hostname}:${import.meta.env.VITE_SERVER_PORT || window.location.port}/w/`
    : `${window.location.protocol}//${window.location.hostname}${portWithColon}/w/`
}

// Paths keep the extension's stored case: that is the name on disk. Cameras and Steam's
// exporter write .MP4 or .MKV, so anything that compares extensions lower-cases them.
export const getVideoPath = (id, extension) => `${id}${extension}`

// The video files Fireshare takes (the server's VIDEO_MIME_TYPES): every container the
// player's FFmpeg reads, not only those a browser's own <video> opens.
export const VIDEO_MIME_TYPES = {
  '.mp4': 'video/mp4',
  '.m4v': 'video/mp4',
  '.mov': 'video/quicktime',
  '.webm': 'video/webm',
  '.mkv': 'video/x-matroska',
  '.avi': 'video/x-msvideo',
  '.ts': 'video/mp2t',
  '.m2ts': 'video/mp2t',
  '.mts': 'video/mp2t',
}

export const VIDEO_EXTENSIONS = Object.keys(VIDEO_MIME_TYPES)

/** For a file input's accept: by extension, since browsers give .mkv and .ts files
 *  differing types, or none. */
export const VIDEO_ACCEPT = VIDEO_EXTENSIONS.join(',')

/** Whether a picked or dropped file is a video Fireshare takes, by its extension. */
export const isVideoFile = (file) => {
  const dot = file?.name?.lastIndexOf('.') ?? -1
  return dot >= 0 && file.name.slice(dot).toLowerCase() in VIDEO_MIME_TYPES
}

const videoMimeType = (extension) => VIDEO_MIME_TYPES[extension?.toLowerCase()] || 'video/mp4'

export const useDebounce = (value, delay) => {
  const [debouncedValue, setDebouncedValue] = React.useState(value)

  React.useEffect(() => {
    const timer = setTimeout(() => setDebouncedValue(value), delay)
    return () => {
      clearTimeout(timer)
    }
  }, [value, delay])

  return debouncedValue
}

// Dialogs that carry a real form are cramped when centred on a phone, so below
// the sm breakpoint they take over the screen. Spread the result onto a Dialog:
// it swaps in the edge-to-edge paper style along with fullScreen, so the two
// can never drift apart.
export const useMobileFullScreenDialog = () => {
  const theme = useTheme()
  const fullScreen = useMediaQuery(theme.breakpoints.down('sm'))

  return {
    fullScreen,
    PaperProps: { sx: fullScreen ? fullScreenDialogPaperSx : dialogPaperSx },
  }
}

export const getSetting = (setting) =>
  localStorage.getItem('config') && JSON.parse(localStorage.getItem('config'))[setting]

/** Whether uploads are open: to an account that may upload when show_admin_upload is on, to anyone else when allow_public_upload is. */
export const uploadsAllowed = (authenticated, uiConfig = getSetting('ui_config')) =>
  authenticated ? !!uiConfig?.show_admin_upload : !!uiConfig?.allow_public_upload
export const setSetting = (setting, value) => {
  if (localStorage.getItem('config')) {
    const settings = JSON.parse(localStorage.getItem('config'))
    localStorage.setItem('config', JSON.stringify({ ...settings, [setting]: value }))
  } else {
    localStorage.setItem('config', JSON.stringify({ [setting]: value }))
  }
}

export const toHHMMSS = (secs) => {
  var sec_num = parseInt(secs, 10)
  var hours = Math.floor(sec_num / 3600)
  var minutes = Math.floor(sec_num / 60) % 60
  var seconds = sec_num % 60

  return [hours, minutes, seconds]
    .map((v) => (v < 10 ? '0' + v : v))
    .filter((v, i) => v !== '00' || i > 0)
    .join(':')
}

export const copyToClipboard = (textToCopy) => {
  // navigator clipboard api needs a secure context (https)
  if (navigator.clipboard && window.isSecureContext) {
    return navigator.clipboard.writeText(textToCopy)
  }
  // Over plain HTTP, copy from an offscreen textarea. It goes inside the open
  // modal or menu, if there is one: a modal's focus trap pulls focus back out of
  // anything appended to <body>, and the copy then silently copies nothing.
  const host = document.activeElement?.closest?.('[role="presentation"], [role="dialog"]') || document.body
  const textArea = document.createElement('textarea')
  textArea.value = textToCopy
  textArea.setAttribute('readonly', '')
  textArea.style.position = 'fixed'
  textArea.style.left = '-999999px'
  textArea.style.top = '-999999px'
  host.appendChild(textArea)
  const previouslyFocused = document.activeElement
  textArea.focus()
  textArea.select()
  return new Promise((res, rej) => {
    let copied = false
    try {
      copied = document.execCommand('copy')
    } catch (_) {
      copied = false
    }
    textArea.remove()
    previouslyFocused?.focus?.({ preventScroll: true })
    copied ? res() : rej(new Error('copy failed'))
  })
}

// Copies a share link and says whether it worked. The toast used to report
// success even when the browser had refused the copy.
export const copyLink = (url, alertHandler) =>
  Promise.resolve()
    .then(() => copyToClipboard(url))
    .then(
      () => alertHandler?.({ type: 'info', message: 'Link copied to clipboard', open: true }),
      () => alertHandler?.({ type: 'error', message: "Couldn't copy the link. Your browser blocked it.", open: true }),
    )

// Saves a same-origin file through the browser's download flow.
export const downloadFile = (url, filename = '') => {
  const a = document.createElement('a')
  // A file kept in an S3 bucket is fetched through a redirect to the bucket, and the
  // browser drops the download name across that hop. ?download= asks the server to
  // have the bucket send it as an attachment under this name instead.
  a.href = filename ? `${url}${url.includes('?') ? '&' : '?'}download=${encodeURIComponent(filename)}` : url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
}

// The name a download is saved under: the title where there is one, without
// characters a file system would refuse, plus the file's own extension.
export const downloadName = (title, extension) => {
  const safe = (title || '').replace(/[/\\?%*:|"<>\x00-\x1F]/g, '-').trim()
  return safe ? `${safe}${extension || ''}` : ''
}

// What a card or modal calls a piece of media with no title: its file name.
export const mediaTitle = (media) =>
  media?.info?.title ||
  (media?.path
    ? media.path
        .split('/')
        .pop()
        .replace(/\.[^/.]+$/, '')
    : 'Untitled')

// Merges what the image modal reports on close into an image from a list.
export const applyImageUpdate = (image, update) => {
  if (!update) return image
  return {
    ...image,
    info: {
      ...image.info,
      ...(update.title !== undefined && { title: update.title }),
      ...(update.description !== undefined && { description: update.description }),
      ...(update.private !== undefined && { private: update.private }),
    },
    ...(update.game !== undefined && { game: update.game }),
    ...(update.tags !== undefined && { tags: update.tags }),
    ...(update.created_at !== undefined && { created_at: update.created_at }),
    ...(update.uploader !== undefined && { uploader: update.uploader }),
  }
}

/**
 * Gets the URL for a video's poster/thumbnail image.
 * When served by nginx, uses a static route that tries custom_poster.webp first, then poster.jpg.
 * @param {string} videoId - The video ID
 * @param {string|number} [cacheBuster] - Optional cache-busting value appended as a query param
 * @returns {string} Poster URL
 */
export const getPosterUrl = (videoId, cacheBuster) => {
  const baseUrl = getUrl()
  const SERVED_BY = getServedBy()
  if (SERVED_BY === 'nginx') {
    const url = `${baseUrl}/_content/derived/${videoId}/thumbnail`
    return cacheBuster ? `${url}?v=${cacheBuster}` : url
  }
  const url = `${baseUrl}/api/video/poster?id=${videoId}`
  return cacheBuster ? `${url}&v=${cacheBuster}` : url
}

/**
 * A version for the URLs of a video's crop, its SDR copy and the transcodes made from
 * them. They are rebuilt under the same names whenever the video is re-cropped or tone
 * mapped again, so without one the browser plays the previous files from its cache.
 * Empty when the video is neither cropped nor tone mapped: its transcodes are then made
 * from the original, which never changes.
 * @param {Object} videoInfo - Video info object containing has_crop, start_time, end_time, has_sdr, tonemap
 * @returns {string} Version to pass to getVideoUrl
 */
export const getMediaVersion = (videoInfo) => {
  const parts = []
  if (videoInfo?.has_crop) parts.push(`${videoInfo.start_time ?? 0}-${videoInfo.end_time ?? 'end'}`)
  if (videoInfo?.has_sdr) parts.push(`sdr-${videoInfo.tonemap}`)
  return parts.join('_')
}

const withVersion = (url, version) =>
  version ? `${url}${url.includes('?') ? '&' : '?'}v=${encodeURIComponent(version)}` : url

/**
 * Gets the URL for a specific video quality
 * @param {string} videoId - The video ID
 * @param {string} quality - Quality ('720p', '1080p', or 'original')
 * @param {string} extension - Video file extension (e.g., '.mp4', '.mkv')
 * @param {string} [version] - From getMediaVersion
 * @returns {string} Video URL
 */
export const getVideoUrl = (videoId, quality, extension, version) => {
  const URL = getUrl()
  const SERVED_BY = getServedBy()

  if (quality === '480p' || quality === '720p' || quality === '1080p') {
    if (SERVED_BY === 'nginx') {
      return withVersion(`${URL}/_content/derived/${videoId}/${videoId}-${quality}.mp4`, version)
    }
    return withVersion(`${URL}/api/video?id=${videoId}&quality=${quality}`, version)
  }

  // Original quality
  if (SERVED_BY === 'nginx') {
    const videoPath = getVideoPath(videoId, extension)
    return withVersion(`${URL}/_content/video/${videoPath}`, version)
  }
  return withVersion(`${URL}/api/video?id=${videoId}`, version)
}

/**
 * Gets the public share URL for an image (/i/<image_id>)
 * @returns {string} Base URL ending with /i/
 */
export const getPublicImageUrl = () => {
  const shareableLinkDomain = getSetting('ui_config')?.['shareable_link_domain']
  if (shareableLinkDomain) {
    return `${shareableLinkDomain}/i/`
  }
  const portWithColon = window.location.port ? `:${window.location.port}` : ''
  return isLocalhost
    ? `http://${window.location.hostname}:${import.meta.env.VITE_SERVER_PORT || window.location.port}/i/`
    : `${window.location.protocol}//${window.location.hostname}${portWithColon}/i/`
}

/**
 * Gets the URL for a game asset (hero, banner, logo, icon).
 * In nginx/prod mode uses /_content/game_assets/; in dev uses /api/game/assets/.
 * @param {number} steamgriddbId - SteamGridDB game ID
 * @param {string} slot - Asset slot name, e.g. 'hero_1', 'logo_1', 'icon_1'
 * @param {string|number} [cacheBuster] - Optional cache-busting value
 * @returns {string} Asset URL
 */
export const getGameAssetUrl = (steamgriddbId, slot, cacheBuster) => {
  const SERVED_BY = getServedBy()
  const base =
    SERVED_BY === 'nginx'
      ? `/_content/game_assets/${steamgriddbId}`
      : `/api/game/assets/${steamgriddbId}`
  const url = `${base}/${slot}.webp`
  return cacheBuster ? `${url}?v=${cacheBuster}` : url
}

/**
 * Gets the thumbnail URL for an image
 */
export const getImageThumbnailUrl = (imageId, cacheBuster) => {
  const baseUrl = getUrl()
  const SERVED_BY = getServedBy()
  if (SERVED_BY === 'nginx') {
    const url = `${baseUrl}/_content/derived/${imageId}/thumbnail.webp`
    return cacheBuster ? `${url}?v=${cacheBuster}` : url
  }
  const url = `${baseUrl}/api/image/thumbnail?id=${imageId}`
  return cacheBuster ? `${url}&v=${cacheBuster}` : url
}

/**
 * Gets the full-quality URL for an image
 */
export const getImageUrl = (imageId) => {
  const baseUrl = getUrl()
  const SERVED_BY = getServedBy()
  if (SERVED_BY === 'nginx') {
    return `${baseUrl}/_content/derived/${imageId}/image.webp`
  }
  return getImageApiUrl(imageId)
}

/**
 * The full image through the API, which serves the original when there is no WebP:
 * one that failed to encode, or is still encoding just after an upload.
 */
export const getImageApiUrl = (imageId) => `${getUrl()}/api/image?id=${imageId}`

// Transcodes are H.264 unless an admin has switched the encoder to AV1. The server
// records which each one is (derived_codecs) as it is made; one made before that is
// taken for H.264 until the scheduled transcode run fills it in.
const TRANSCODE_CODEC = 'avc1.640033'

// The containers a browser's own <video> opens. MoviPlayer reads the rest (MKV, AVI,
// MPEG-TS) itself, with FFmpeg.
const BROWSER_VIDEO_EXTENSIONS = ['.mp4', '.m4v', '.mov', '.webm']

// The context MoviPlayer draws video into, with the attributes it asks for.
const MOVI_WEBGL_ATTRIBUTES = {
  alpha: true,
  premultipliedAlpha: true,
  desynchronized: false,
  antialias: false,
  depth: false,
  preserveDrawingBuffer: true,
}

let moviPlayerWorksAnswer

/**
 * Whether MoviPlayer can show video in this browser. It decodes with WebCodecs, which
 * browsers only give a secure context (HTTPS, or localhost), and draws with WebGL2,
 * which a browser refuses when its GPU driver is blocklisted or fails (Firefox on some
 * Windows machines: "Exhausted GL driver options"). Without either it plays the sound
 * over a black frame and says nothing. Where this is false the player hands playback
 * to the browser's own <video> instead (MoviVideoPlayer), and only files that can play
 * there are offered (getVideoSources). Asked once per page.
 */
export const moviPlayerWorks = () => {
  if (moviPlayerWorksAnswer !== undefined) return moviPlayerWorksAnswer
  moviPlayerWorksAnswer = (() => {
    if (typeof window === 'undefined' || !window.isSecureContext) return false
    if (typeof window.VideoDecoder !== 'function' || typeof window.VideoFrame !== 'function') return false
    try {
      const gl = document.createElement('canvas').getContext('webgl2', MOVI_WEBGL_ATTRIBUTES)
      if (!gl) return false
      gl.getExtension('WEBGL_lose_context')?.loseContext()
      return true
    } catch {
      return false
    }
  })()
  return moviPlayerWorksAnswer
}

/**
 * Whether the browser's own <video> can play a file: one in a container it opens
 * (`extension`, or an MP4 crop) whose codec it plays. `native` is the server's word on
 * the codec (source_native, or the original's), null when it doesn't know, which is
 * taken as yes.
 */
const browserPlays = (extension, native, { isMp4 = false } = {}) =>
  (isMp4 || BROWSER_VIDEO_EXTENSIONS.includes((extension || '').toLowerCase())) && native !== false

// Rough bits per pixel per frame, for a file that does not record its bitrate. The
// player only compares bitrates against each other and against the link, so they have
// to be plausible and in the right order, not exact.
const ESTIMATED_BITS_PER_PIXEL = 0.1

const estimateBitrate = (width, height, fps) => Math.round(width * height * fps * ESTIMATED_BITS_PER_PIXEL)

/**
 * A rendition in the terms MoviPlayer's canPlaySmoothly asks about (codec, size, frame
 * rate, bitrate), so the player can check it will play smoothly before starting on it.
 */
const describeMedia = (codec, width, height, framerate, bitrate) => {
  if (!codec || !width || !height) return null
  const fps = framerate > 0 ? framerate : 30
  return { codec, width, height, fps, bitrate: bitrate > 0 ? bitrate : estimateBitrate(width, height, fps) }
}

/**
 * What the source file is, so the player can check it will play smoothly before
 * starting on it.
 *
 * Null when that is unknown or must not matter: the editor always needs the uncut
 * original. videoInfo.codec describes the file that plays: the original, or its crop
 * (a stream copy, or H.264 when the original's codec can't go in an MP4).
 */
const getSourceMedia = (videoInfo, { forceOriginal }) => {
  if (forceOriginal || !videoInfo?.codec) return null
  return describeMedia(videoInfo.codec, videoInfo.width, videoInfo.height, videoInfo.framerate, videoInfo.bitrate)
}

// MoviPlayer shows HDR only where the browser can draw a canvas in an HDR colour space,
// which Firefox cannot: there it tone maps the original to SDR in a shader. That plays
// correctly, but no better than the SDR copy, which is lighter to decode. So Firefox
// starts on the SDR copy unless the viewer picks the original by hand (see
// getHdrPreference).
const isFirefox = typeof navigator !== 'undefined' && /firefox/i.test(navigator.userAgent)

/**
 * Whether this browser will show HDR video on this display. Chrome reports
 * `dynamic-range: high` only while the display is in HDR mode, and Safari only on EDR
 * displays, so the query is a fair signal for them. `video-dynamic-range` would be the
 * precise one, but Chrome keeps it behind a flag and Safari lacks it, so it is only
 * a bonus. False where the queries are unknown, so an old browser is treated as SDR.
 */
export const displaySupportsHdr = () =>
  !isFirefox &&
  typeof window !== 'undefined' &&
  typeof window.matchMedia === 'function' &&
  (window.matchMedia('(video-dynamic-range: high)').matches || window.matchMedia('(dynamic-range: high)').matches)

// Which Source variant the viewer picked by hand on this device: 'hdr', 'sdr', or null
// when they never have. The detection above is only a guess; a choice beats it.
const HDR_PREFERENCE_KEY = 'fireshare_hdr_source'

export const getHdrPreference = () => {
  try {
    const value = localStorage.getItem(HDR_PREFERENCE_KEY)
    return value === 'hdr' || value === 'sdr' ? value : null
  } catch {
    return null
  }
}

export const setHdrPreference = (value) => {
  try {
    if (value === 'hdr' || value === 'sdr') localStorage.setItem(HDR_PREFERENCE_KEY, value)
    else localStorage.removeItem(HDR_PREFERENCE_KEY)
  } catch {}
}

/**
 * Remember a quality the viewer chose by hand, when it is one of the Source variants of
 * a tone-mapped video. Transcodes say nothing about HDR and are not remembered.
 */
export const rememberSourceChoice = (source) => {
  if (source?.variant === 'hdr' || source?.variant === 'sdr') setHdrPreference(source.variant)
}

/** The codec of a transcode ('1080p') or of the SDR copy ('sdr'). */
const derivedCodec = (videoInfo, name) => videoInfo?.derived_codecs?.[name] || TRANSCODE_CODEC

// Transcodes are scaled to the target height with the source's aspect ratio and frame
// rate, as ffmpeg's scale=-2:<height> does.
const getTranscodeMedia = (videoInfo, height, codec) => {
  if (!videoInfo?.width || !videoInfo?.height) return null
  const width = Math.round((videoInfo.width * height) / videoInfo.height / 2) * 2
  return describeMedia(codec, width, height, videoInfo.framerate)
}

const TRANSCODE_HEIGHTS = { '1080p': 1080, '720p': 720, '480p': 480 }

// MoviPlayer's own guess at an H.264 rendition's bitrate at these heights, which it
// uses for a rendition that declares none.
const TRANSCODE_BITRATE = { 1080: 5_000_000, 720: 2_800_000, 480: 1_400_000 }

/**
 * The bitrate a rendition is declared at, for the player's Auto quality, which picks
 * the highest bitrate the measured link carries. Nothing records a transcode's real
 * bitrate, so it is the player's own guess, but never more than the source scaled down
 * to that size: a heavily compressed source must still rank above its transcodes, or
 * Auto would pick a 1080p transcode over a 1440p source that costs less to stream.
 */
const transcodeBitrate = (height, sourceHeight, sourceBitrate) => {
  const guess = TRANSCODE_BITRATE[height]
  if (!sourceBitrate || !sourceHeight) return guess
  return Math.min(guess, Math.round(sourceBitrate * (height / sourceHeight) ** 2))
}

/**
 * Move `selected` to the quality an admin set videos to start at (ui_config's
 * default_quality, which callers load with loadUiConfig): the best source no taller
 * than it. Transcodes are only made
 * below the source's height, so a video already that size or smaller keeps its
 * source, and so does one with nothing that small yet (not transcoded).
 */
const applyDefaultQuality = (sources, sourceHeight, quality) => {
  const target = TRANSCODE_HEIGHTS[quality]
  if (!target || (sourceHeight && sourceHeight <= target)) return sources
  const index = sources.findIndex((s) => TRANSCODE_HEIGHTS[s.label] <= target)
  if (index < 0) return sources
  return sources.map((s, i) => ({ ...s, selected: i === index, pinned: i === index }))
}

/**
 * The player's quality ladder for a video: the source first (for a tone-mapped video,
 * its SDR copy and the HDR original, the one this display should get first; each marked
 * `isSource`), then the transcodes from 1080p down. `selected` is where playback starts
 * when the viewer is not on Auto quality: the source, or the admin's starting quality
 * (which also marks it `pinned`, so the player starts there rather than on Auto). Each
 * source carries a `media` description so the player can move the start to a transcode
 * when this device cannot play the original smoothly, a `height` and `bitrate` for Auto
 * quality, and the `codec` and `fps` the player screens renditions by.
 *
 * A source this browser can't play is left out when there is something else to play:
 * one in a codec the player has no decoder for (DivX 3, WMV), and, where the player
 * can't run (moviPlayerWorks), one the browser's own <video> can't open (MKV, AVI,
 * MPEG-TS, or MPEG-4 Part 2 in an MP4).
 *
 * The editor (forceOriginal) gets the uncut original, on the original's timeline: with
 * the transcodes when the video has no crop, and alone when it has (they are cut to the
 * crop). Where this browser can't play the original, an uncropped video's best
 * transcode stands in; a cropped one keeps the original, marked `unplayable`.
 * @param {string} videoId - The video ID
 * @param {Object} videoInfo - Video info object containing has_720p, has_1080p flags
 * @param {string} extension - Video file extension (e.g., '.mp4', '.mkv')
 * @param {Object} [options]
 * @param {boolean} [options.forceOriginal] - Only the uncut original selected (the editor)
 * @param {string} [options.defaultQuality] - ui_config's default_quality
 * @returns {Array} The sources, best first
 */
export const getVideoSources = (videoId, videoInfo, extension, { forceOriginal = false, defaultQuality } = {}) => {
  const sources = []
  const URL = getUrl()
  const SERVED_BY = getServedBy()
  const nativeOnly = !moviPlayerWorks()

  const has480p = videoInfo?.has_480p
  const has720p = videoInfo?.has_720p
  const has1080p = videoInfo?.has_1080p
  const hasCrop = videoInfo?.has_crop
  const hasSdr = videoInfo?.has_sdr
  const version = getMediaVersion(videoInfo)
  const sourceHeight = videoInfo?.height || 0
  const fps = videoInfo?.framerate > 0 ? videoInfo.framerate : undefined
  const sourceBitrate =
    videoInfo?.bitrate > 0
      ? videoInfo.bitrate
      : videoInfo?.width && sourceHeight
        ? estimateBitrate(videoInfo.width, sourceHeight, videoInfo.framerate > 0 ? videoInfo.framerate : 30)
        : 0

  const derivedUrl = (name, quality) =>
    withVersion(
      SERVED_BY === 'nginx'
        ? `${URL}/_content/derived/${videoId}/${videoId}-${name}.mp4`
        : `${URL}/api/video?id=${videoId}&quality=${quality}`,
      version,
    )

  // forceOriginal bypasses the crop and the SDR copy — used by the editor so admins see
  // the full uncut video. Otherwise the crop stands in for the original. Both nginx and
  // Flask serve the crop at the original's own URL, so each has a separate path for the
  // uncut file, which needs edit permission on the video.
  const originalUrl = forceOriginal
    ? SERVED_BY === 'nginx'
      ? `${URL}/_content/video-raw/${videoId}${extension}`
      : `${URL}/api/video/original?id=${videoId}`
    : hasCrop
      ? derivedUrl('cropped', 'cropped')
      : getVideoUrl(videoId, 'original', extension, version)
  // A crop is always an MP4, whatever the original's container.
  const originalType = !forceOriginal && hasCrop ? 'video/mp4' : videoMimeType(extension)
  // What is at originalUrl: the crop when there is one, unless this is the editor.
  // videoInfo.original describes the uncut file, which differs from the crop when the
  // crop had to be re-encoded.
  const uncut = videoInfo?.original || {}
  const sourceCodec = (forceOriginal ? uncut.codec : videoInfo?.codec) || undefined
  const sourcePlays = forceOriginal
    ? uncut.decodable !== false && (!nativeOnly || browserPlays(extension, uncut.native))
    : videoInfo?.source_decodable !== false &&
      (!nativeOnly || browserPlays(extension, videoInfo?.source_native, { isMp4: hasCrop }))

  if (hasSdr && !forceOriginal) {
    // A tone-mapped video has two sources: the SDR copy, and the HDR original (or its
    // crop) for displays that can show it. The one this display should get is listed
    // first and starts, unless this device cannot play it smoothly and can play the
    // other (an HEVC original where there is no HEVC decoder; the SDR copy is H.264).
    // On an SDR display the original carries no media description, so it is never
    // picked automatically. A variant the viewer picked before, on this device, wins
    // over the detection. The player puts one of the two in its quality menu and
    // switches between them with its HDR button (see MoviVideoPlayer's buildLadder).
    const preference = getHdrPreference()
    const hdrDisplay = preference ? preference === 'hdr' : displaySupportsHdr()
    const sdrCodec = derivedCodec(videoInfo, 'sdr')
    const sdrSource = {
      src: derivedUrl('sdr', 'sdr'),
      type: 'video/mp4',
      label: 'Source',
      variant: 'sdr',
      isSource: true,
      height: sourceHeight,
      bitrate: sourceBitrate,
      codec: sdrCodec,
      fps,
      selected: !hdrDisplay,
      // The SDR copy is encoded like a transcode, at the source's size.
      media: getTranscodeMedia(videoInfo, sourceHeight, sdrCodec),
    }
    const hdrSource = {
      src: originalUrl,
      type: originalType,
      label: 'Source (HDR)',
      variant: 'hdr',
      isSource: true,
      hdr: true,
      height: sourceHeight,
      bitrate: sourceBitrate,
      // Declared even where `media` is not, so the player still screens it out on a
      // device that can't decode it.
      codec: sourceCodec,
      fps,
      selected: hdrDisplay,
      media: hdrDisplay ? getSourceMedia(videoInfo, { forceOriginal }) : null,
    }
    sources.push(...(hdrDisplay ? [hdrSource, sdrSource] : [sdrSource, hdrSource]))
  } else {
    sources.push({
      src: originalUrl,
      type: originalType,
      label: 'Source',
      isSource: true,
      hdr: Boolean(videoInfo?.is_hdr),
      height: sourceHeight,
      bitrate: sourceBitrate,
      codec: sourceCodec,
      fps,
      selected: true,
      media: getSourceMedia(videoInfo, { forceOriginal }),
    })
  }

  const transcodes = [
    [has1080p, '1080p', 1080],
    [has720p, '720p', 720],
    [has480p, '480p', 480],
  ]
  for (const [has, label, height] of transcodes) {
    if (!has) continue
    const codec = derivedCodec(videoInfo, label)
    sources.push({
      src: getVideoUrl(videoId, label, extension, version),
      type: 'video/mp4',
      label,
      height,
      bitrate: transcodeBitrate(height, sourceHeight, sourceBitrate),
      codec,
      fps,
      media: getTranscodeMedia(videoInfo, height, codec),
    })
  }

  if (forceOriginal) {
    const timeline = hasCrop ? sources.filter((s) => s.isSource) : sources
    if (sourcePlays) return timeline
    const stand = timeline.filter((s) => !s.isSource)
    if (stand.length) return stand.map((s, i) => ({ ...s, selected: i === 0 }))
    return timeline.map((s) => (s.isSource ? { ...s, unplayable: true } : s))
  }

  // A source that would only buffer, or show a black frame, is left out when there is
  // a transcode or an SDR copy to play.
  if (!sourcePlays) {
    const playable = sources.filter((s) => s.src !== originalUrl)
    if (playable.length) {
      const start = playable.some((s) => s.selected) ? playable : playable.map((s, i) => ({ ...s, selected: i === 0 }))
      return applyDefaultQuality(start, sourceHeight, defaultQuality)
    }
  }
  return applyDefaultQuality(sources, sourceHeight, defaultQuality)
}

/**
 * The file a link preview should embed, as the server picks it for the /w/ page
 * (VideoInfo.embed_file): the source when a browser's own <video> plays it, else the
 * best transcode, else null. { url, type, width, height }.
 */
export const getEmbedFile = (videoId, videoInfo, extension) => {
  const URL = getUrl()
  const nginx = getServedBy() === 'nginx'
  if (browserPlays(extension, videoInfo?.source_native, { isMp4: videoInfo?.has_crop })) {
    return {
      url: nginx ? `${URL}/_content/video/${videoId}${extension}` : `${URL}/api/video?id=${videoId}`,
      type: videoInfo?.has_crop ? 'video/mp4' : videoMimeType(extension),
      width: videoInfo?.width,
      height: videoInfo?.height,
    }
  }
  for (const [label, height] of Object.entries(TRANSCODE_HEIGHTS)) {
    if (!videoInfo?.[`has_${label}`]) continue
    return {
      url: nginx
        ? `${URL}/_content/derived/${videoId}/${videoId}-${label}.mp4`
        : `${URL}/api/video?id=${videoId}&quality=${label}`,
      type: 'video/mp4',
      width:
        videoInfo.width && videoInfo.height ? Math.round((videoInfo.width * height) / videoInfo.height / 2) * 2 : undefined,
      height,
    }
  }
  return null
}

export const formatSize = (bytes) => {
  if (bytes == null || bytes === 0) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`
}

export const formatTableDate = (isoString) => {
  if (!isoString) return '—'
  try {
    return new Date(isoString).toLocaleDateString(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
    })
  } catch {
    return '—'
  }
}

export const formatDuration = (seconds) => {
  if (seconds == null || isNaN(seconds)) return '—'
  const s = Math.floor(seconds)
  const hrs = Math.floor(s / 3600)
  const mins = Math.floor((s % 3600) / 60)
  const secs = s % 60
  if (hrs > 0) {
    return `${hrs}:${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
  }
  return `${mins}:${String(secs).padStart(2, '0')}`
}

export const formatResolution = (width, height) => {
  if (!width || !height) return '—'
  const shortSide = Math.min(width, height)
  if (shortSide >= 2160) return '4K'
  if (shortSide >= 1440) return '1440p'
  if (shortSide >= 1080) return '1080p'
  if (shortSide >= 720) return '720p'
  if (shortSide >= 480) return '480p'
  return `${width}×${height}`
}

// The name shown for an uploader, matching what UploaderMention renders so a
// sort on the Uploader column orders by the text actually on screen.
export const uploaderLabel = (uploader) => (uploader ? uploader.name || uploader.username : '')

// Sort key for the Uploader column. Unattributed media sorts as though it were
// greater than every name, so it clusters at the end ascending and at the top
// descending — finding it is the whole point of the column, so it has to be
// reachable by one click rather than scattered through the list.
export const uploaderSortKey = (uploader) => (uploader ? uploaderLabel(uploader).toLowerCase() : '￿')

// The option label for the uploader pickers: "Name (@username)", or just
// "@username" when the account has no distinct display name.
export const uploaderOptionLabel = (u) =>
  u.name && u.name !== u.username ? `${u.name} (@${u.username})` : `@${u.username}`

// The plain-text reason a failed upload's response gives (a folder the server
// cannot write to, say), or null. An HTML error page from nginx, or a JSON body,
// is not worth putting in a toast.
export const uploadErrorReason = (err) => {
  const data = err?.response?.data
  if (typeof data !== 'string') return null
  const text = data.trim()
  return text && !text.startsWith('<') ? text : null
}

// Send the file's original modified time with an upload, when the browser reports
// one, so the server can date a file that carries no date of its own by it rather
// than by the moment the upload finished.
export const appendLastModified = (formData, file) => {
  if (Number.isFinite(file?.lastModified)) formData.append('lastModified', String(file.lastModified))
}
