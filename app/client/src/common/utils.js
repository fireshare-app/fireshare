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

// Extensions are stored as the file has them, and cameras and Steam's exporter write .MP4
// or .MKV, so compare them in lower case. Paths keep the stored case: that is the name on
// disk.
const hasExtension = (extension, ext) => extension?.toLowerCase() === ext

export const getVideoPath = (id, extension) => {
  if (hasExtension(extension, '.mkv')) {
    return `${id}-1.mp4`
  }
  return `${id}${extension}`
}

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

/**
 * Whether a server feature is on. A deployment can turn these off from the environment
 * (features.py); /api/config reports them under ui_config.features. Unknown or not yet
 * loaded reads as on, so the UI shows it and the server has the final say.
 */
export const featureOn = (name, uiConfig = getSetting('ui_config')) =>
  uiConfig?.features?.[name] !== false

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

// "Download (.mov)": a download keeps the format it was uploaded in, so say which.
export const downloadLabel = (extension) => (extension ? `Download (${extension.toLowerCase()})` : 'Download')

// What a card or modal calls a piece of media with no title: its file name.
export const mediaTitle = (media) =>
  media?.info?.title ||
  (media?.path
    ? media.path
        .split('/')
        .pop()
        .replace(/\.[^/.]+$/, '')
    : 'Untitled')

// Merges what the video details modal reports on close into a video.
export const applyVideoUpdate = (video, update) => ({
  ...video,
  recorded_at: update.recorded_at,
  uploader: update.uploader,
  game: update.game,
  tags: update.tags,
  info: {
    ...video.info,
    title: update.title,
    description: update.description,
    has_password: update.has_password,
  },
})

// Merges what the video modal reports while open into a video from a list: { details }
// from Edit details, and anything else as fields of the video's info ({ private }).
export const applyVideoModalUpdate = (video, { id, details, ...info }) => {
  if (video.video_id !== id) return video
  const updated = details ? applyVideoUpdate(video, details) : video
  return { ...updated, info: { ...updated.info, ...info } }
}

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
 * Where a collection's video is served from: by the id of its link in the
 * collection, never by the video's own id, which would open it at /w/ outside the
 * collection. The server looks the video up, and every file, stream, view, watch
 * record and password goes under here.
 * @param {string} collectionUuid - The collection's uuid
 * @param {string} linkId - The video's `id` in the collection's response
 * @returns {string} The base URL, without a trailing slash
 */
export const getCollectionVideoBase = (collectionUuid, linkId) =>
  `${getUrl()}/api/collections/${encodeURIComponent(collectionUuid)}/videos/${encodeURIComponent(linkId)}`

export const getCollectionPosterUrl = (collectionUuid, linkId) =>
  `${getCollectionVideoBase(collectionUuid, linkId)}/poster`

/**
 * The `urls` option of getVideoSources for a collection's video: its files and
 * live streams by its link's id (see getCollectionVideoBase). Behind nginx the
 * files come from /_content/collection/, which nginx serves itself after asking
 * the server, as it does a video's own files; Flask serves them otherwise.
 */
export const collectionVideoUrls = (collectionUuid, linkId) => {
  const base = getCollectionVideoBase(collectionUuid, linkId)
  const content = `${getUrl()}/_content/collection/${encodeURIComponent(collectionUuid)}/${encodeURIComponent(linkId)}`
  return {
    media: (quality) => (getServedBy() === 'nginx' ? `${content}/${quality}` : `${base}/media?quality=${quality}`),
    live: (height) => `${base}/live/${height}p.m3u8`,
  }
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
  // An edit's render replaces the crop file too, with no start or end of its own.
  if (videoInfo?.has_crop)
    parts.push(videoInfo.edit_summary?.version || `${videoInfo.start_time ?? 0}-${videoInfo.end_time ?? 'end'}`)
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
  return withVersion(`${URL}/api/video?id=${hasExtension(extension, '.mkv') ? `${videoId}&subid=1` : videoId}`, version)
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

// Transcodes are H.264 unless an admin has switched the encoder to AV1, and nothing
// records which one a given transcode used, so they are described as H.264. The
// description is only used to ask whether the device decodes that kind of file in
// hardware.
const TRANSCODE_CODEC = 'avc1.640033'

// Rough bits per pixel per frame, for a file that does not record its bitrate. The
// browser decides on codec, size and frame rate; the bitrate only has to be plausible.
const ESTIMATED_BITS_PER_PIXEL = 0.1

const describeMedia = (contentType, width, height, framerate, bitrate) => {
  if (!width || !height) return null
  const fps = framerate > 0 ? framerate : 30
  return {
    contentType,
    width,
    height,
    framerate: fps,
    bitrate: bitrate > 0 ? bitrate : Math.round(width * height * fps * ESTIMATED_BITS_PER_PIXEL),
  }
}

/**
 * What the source file is, in the terms navigator.mediaCapabilities asks for, so the
 * player can check it will play smoothly before starting on it.
 *
 * Null when that is unknown or must not matter: the editor always needs the uncut
 * original, and an .mkv's source is Fireshare's own H.264 conversion rather than the
 * file the stored codec describes.
 */
const getSourceMedia = (videoInfo, extension, { hasCrop, forceOriginal, hdrFormat }) => {
  if (forceOriginal || hasExtension(extension, '.mkv') || !videoInfo?.codec) return null
  // A crop is a stream copy into MP4, so it keeps the original's codec.
  const container = hasExtension(extension, '.webm') && !hasCrop ? 'video/webm' : 'video/mp4'
  const media = describeMedia(
    `${container}; codecs="${videoInfo.codec}"`,
    videoInfo.width,
    videoInfo.height,
    videoInfo.framerate,
    videoInfo.bitrate,
  )
  if (media && hdrFormat) {
    // So the browser answers for HDR playback specifically: a device that decodes the
    // codec but cannot present PQ/HLG on this display reports it as unsupported.
    media.colorGamut = 'rec2020'
    media.transferFunction = hdrFormat === 'hlg' ? 'hlg' : 'pq'
    if (hdrFormat !== 'hlg') media.hdrMetadataType = 'smpteSt2086'
  }
  return media
}

// Firefox answers the HDR media queries like any other browser but does not render HDR
// video to match: nothing on macOS and Linux, and on Windows only from Firefox 153 with
// mixed results, so a PQ original plays flat and grey. It gets the SDR copy unless the
// viewer picks the original by hand (see getHdrPreference).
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

// The player's volume on this device: half to begin with, then whatever the viewer last
// set it to, on every video.
const VOLUME_KEY = 'fireshare_volume'
export const DEFAULT_VOLUME = 0.5

export const getSavedVolume = () => {
  try {
    const raw = localStorage.getItem(VOLUME_KEY)
    const value = raw === null ? NaN : Number(raw)
    return Number.isFinite(value) && value >= 0 && value <= 1 ? value : DEFAULT_VOLUME
  } catch {
    return DEFAULT_VOLUME
  }
}

export const saveVolume = (value) => {
  try {
    if (Number.isFinite(value) && value >= 0 && value <= 1) localStorage.setItem(VOLUME_KEY, String(value))
  } catch {}
}

/**
 * Remember a quality the viewer chose by hand, when it is one of the Source variants of
 * a tone-mapped video. Transcodes say nothing about HDR and are not remembered.
 */
export const rememberSourceChoice = (source) => {
  if (source?.variant === 'hdr' || source?.variant === 'sdr') setHdrPreference(source.variant)
}

// Transcodes are scaled to the target height with the source's aspect ratio and frame
// rate, as ffmpeg's scale=-2:<height> does.
const getTranscodeMedia = (videoInfo, height) => {
  if (!videoInfo?.width || !videoInfo?.height) return null
  const width = Math.round((videoInfo.width * height) / videoInfo.height / 2) * 2
  return describeMedia(`video/mp4; codecs="${TRANSCODE_CODEC}"`, width, height, videoInfo.framerate)
}

const TRANSCODE_HEIGHTS = { '1080p': 1080, '720p': 720, '480p': 480 }

// Names this page to the server's live transcoding, which keeps one viewer's position
// apart from another's when they watch the same quality. Once per page load.
let liveSession = null
const getLiveSession = () => {
  if (!liveSession) {
    liveSession =
      (window.crypto?.randomUUID?.() || `${Math.random().toString(36).slice(2)}${Date.now().toString(36)}`).replace(
        /[^A-Za-z0-9_-]/g,
        '',
      )
  }
  return liveSession
}

/**
 * The heights a video is streamed at by live transcoding: those the server offers
 * (ui_config's live_transcode, from loadUiConfig) below the video's own height, except
 * ones it has a copy of, which play instead and spare the server the work. An HDR video
 * gets none until it has an SDR copy, which is what they are made from.
 */
export const liveHeights = (videoInfo, live) => {
  if (!live?.heights?.length || !videoInfo?.height) return []
  if (videoInfo.is_hdr && !videoInfo.has_sdr) return []
  return live.heights.filter((h) => videoInfo.height > h && !videoInfo[`has_${h}p`])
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
  return sources.map((s, i) => ({ ...s, selected: i === index }))
}

/**
 * Generates video sources array for Video.js player with quality options
 * Defaults to original quality (or the admin's default quality), with 720p and 1080p as alternatives. Each source
 * carries a `media` description so the player can move the default to a transcode
 * when this device cannot play the original smoothly.
 * @param {string} videoId - The video ID
 * @param {Object} videoInfo - Video info object containing has_720p, has_1080p flags
 * @param {string} extension - Video file extension (e.g., '.mp4', '.mkv')
 * @param {Object} [options]
 * @param {boolean} [options.forceOriginal] - Only the uncut original selected (the editor)
 * @param {string} [options.defaultQuality] - ui_config's default_quality
 * @param {Object} [options.live] - ui_config's live_transcode: the heights streamed as they're watched
 * @param {Object} [options.urls] - Where the files are instead of under the video's own id:
 *   { media(quality), live(height) } (collectionVideoUrls). Not with forceOriginal.
 * @returns {Array} Array of video sources for Video.js
 */
export const getVideoSources = (
  videoId,
  videoInfo,
  extension,
  { forceOriginal = false, defaultQuality, live, urls } = {},
) => {
  const sources = []
  const URL = getUrl()
  const SERVED_BY = getServedBy()

  const has480p = videoInfo?.has_480p
  const has720p = videoInfo?.has_720p
  const has1080p = videoInfo?.has_1080p
  const hasCrop = videoInfo?.has_crop
  const hasSdr = videoInfo?.has_sdr
  const version = getMediaVersion(videoInfo)

  const derivedUrl = (name, quality) =>
    withVersion(
      urls
        ? urls.media(quality)
        : SERVED_BY === 'nginx'
          ? `${URL}/_content/derived/${videoId}/${videoId}-${name}.mp4`
          : `${URL}/api/video?id=${videoId}&quality=${quality}`,
      version,
    )

  // forceOriginal bypasses the crop and the SDR copy — used by the editor so admins see
  // the full uncut video. Otherwise the crop stands in for the original. Both nginx and
  // Flask serve the crop at the original's own URL, so each has a separate path for the
  // uncut file, which needs edit permission on the video. A collection's video has one
  // URL for both: the server sends the crop when there is one, else the original.
  const originalUrl = forceOriginal
    ? SERVED_BY === 'nginx'
      ? `${URL}/_content/video-raw/${videoId}${extension}`
      : `${URL}/api/video/original?id=${hasExtension(extension, '.mkv') ? `${videoId}&subid=1` : videoId}`
    : hasCrop || urls
      ? derivedUrl('cropped', 'cropped')
      : getVideoUrl(videoId, 'original', extension, version)

  if (hasSdr && !forceOriginal) {
    // A tone-mapped video has two sources: the SDR copy, and the HDR original (or its
    // crop) for displays that can show it. The player starts on the first source the
    // browser can decode smoothly, so the one this display should get is listed first.
    // On an SDR display the original carries no media description, so it is never
    // picked automatically and stays a manual choice in the quality menu. A variant the
    // viewer picked by hand before, on this device, wins over the detection.
    const preference = getHdrPreference()
    const hdrDisplay = preference ? preference === 'hdr' : displaySupportsHdr()
    const sdrSource = {
      src: derivedUrl('sdr', 'sdr'),
      type: 'video/mp4',
      label: 'Source',
      variant: 'sdr',
      selected: !hdrDisplay,
      // The SDR copy is encoded like a transcode, at the source's size.
      media: getTranscodeMedia(videoInfo, videoInfo.height),
    }
    const hdrSource = {
      src: originalUrl,
      type: 'video/mp4',
      label: 'Source (HDR)',
      variant: 'hdr',
      selected: hdrDisplay,
      media: hdrDisplay
        ? getSourceMedia(videoInfo, extension, { hasCrop, forceOriginal, hdrFormat: videoInfo.hdr_format })
        : null,
    }
    sources.push(...(hdrDisplay ? [hdrSource, sdrSource] : [sdrSource, hdrSource]))
  } else {
    sources.push({
      src: originalUrl,
      type: 'video/mp4',
      label: 'Source',
      selected: true,
      media: getSourceMedia(videoInfo, extension, { hasCrop, forceOriginal }),
    })
  }

  // A copy plays where there is one; live transcoding streams the rest it offers.
  const streamed = forceOriginal ? [] : liveHeights(videoInfo, live)
  for (const [height, has] of [
    [1080, has1080p],
    [720, has720p],
    [480, has480p],
  ]) {
    if (has) {
      sources.push({
        src: urls
          ? withVersion(urls.media(`${height}p`), version)
          : getVideoUrl(videoId, `${height}p`, extension, version),
        type: 'video/mp4',
        label: `${height}p`,
        media: getTranscodeMedia(videoInfo, height),
      })
    } else if (streamed.includes(height)) {
      sources.push({
        src: `${urls ? urls.live(height) : `${URL}/api/video/${videoId}/live/${height}p.m3u8`}?s=${getLiveSession()}`,
        type: 'application/x-mpegurl',
        label: `${height}p`,
        hls: true,
        media: getTranscodeMedia(videoInfo, height),
      })
    }
  }

  // The editor always shows the original.
  if (forceOriginal) return sources
  return applyDefaultQuality(sources, videoInfo?.height, defaultQuality)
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
