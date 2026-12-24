import { VideoService } from '../services'
import { sizeLabel } from './trash'
import { getSetting } from './utils'

// The server stages an upload's parts on its disk and joins them, which takes one
// part's size more for a moment (upload_limits.py).
const JOIN_BYTES = 90 * 1024 * 1024
const POLL_MS = 15 * 1000
// After this long the upload is sent anyway, and the server says what is wrong.
const GIVE_UP_MS = 30 * 60 * 1000

/** The largest file the server takes, in bytes (MAX_UPLOAD_SIZE_GB), or null for any size. */
export const maxUploadBytes = () => getSetting('ui_config')?.max_upload_bytes || null

/** The largest upload as text, "1 GB", or null when any size is taken. */
export const maxUploadLabel = () => {
  const max = maxUploadBytes()
  return max ? sizeLabel(max).replace('.0 ', ' ') : null
}

/**
 * The largest video that edits well on this server, as text: "1080p or smaller, up to
 * 500 MB". Null when any does.
 */
export const bestForEditingLabel = () => {
  const best = getSetting('ui_config')?.best_for_editing
  if (!best) return null
  const size = best.max_bytes ? `, up to ${sizeLabel(best.max_bytes).replace('.0 ', ' ')}` : ''
  return `${best.label} or smaller${size}`
}

/**
 * The files small enough to upload. Tells the uploader about any that aren't, before
 * any of it is sent: the server would refuse them.
 */
export const withinUploadLimit = (files, handleAlert) => {
  const max = maxUploadBytes()
  if (!max) return files
  const tooLarge = files.filter((f) => f.size > max)
  if (tooLarge.length > 0) {
    const limit = `The largest upload this server takes is ${maxUploadLabel()}.`
    handleAlert?.({
      type: 'error',
      message:
        tooLarge.length === 1
          ? `${tooLarge[0].name} is too large to upload. ${limit}`
          : `${tooLarge.length} of those files are too large to upload. ${limit}`,
      open: true,
    })
  }
  return files.filter((f) => f.size <= max)
}

/**
 * The largest picture an uploaded video may have (MAX_UPLOAD_RESOLUTION): {width,
 * height, label}, or null for any.
 */
export const maxUploadResolution = () => getSetting('ui_config')?.max_upload_resolution || null

// How long the browser gets to read a video's size before the server is left to check.
const READ_SIZE_MS = 5000

/** A video file's picture as {width, height}, or null when the browser can't read it. */
const pictureSize = (file) =>
  new Promise((resolve) => {
    const video = document.createElement('video')
    const url = URL.createObjectURL(file)
    const done = (size) => {
      clearTimeout(timer)
      video.removeAttribute('src')
      video.load()
      URL.revokeObjectURL(url)
      resolve(size)
    }
    const timer = setTimeout(() => done(null), READ_SIZE_MS)
    video.preload = 'metadata'
    video.muted = true
    video.onloadedmetadata = () =>
      done(video.videoWidth && video.videoHeight ? { width: video.videoWidth, height: video.videoHeight } : null)
    video.onerror = () => done(null)
    video.src = url
  })

/**
 * The videos whose picture is no larger than uploads may have. Tells the uploader about
 * any that are, before any of it is sent. It is measured as the server measures it, by
 * width x height. A video the browser can't read is let through: the server checks every
 * one when it arrives.
 */
export const withinUploadResolution = async (files, handleAlert) => {
  const max = maxUploadResolution()
  if (!max || files.length === 0) return files
  const sizes = await Promise.all(files.map(pictureSize))
  const fits = (size) => !size || size.width * size.height <= max.width * max.height
  const tooLarge = files.filter((_, i) => !fits(sizes[i]))
  if (tooLarge.length > 0) {
    const limit = `The largest video this server takes is ${max.label}.`
    const size = sizes[files.indexOf(tooLarge[0])]
    handleAlert?.({
      type: 'error',
      message:
        tooLarge.length === 1
          ? `${tooLarge[0].name} is ${size.width}x${size.height}, which is larger than this server takes. ${limit}`
          : `${tooLarge.length} of those videos are larger than this server takes. ${limit}`,
      open: true,
    })
  }
  return files.filter((_, i) => fits(sizes[i]))
}

// What each upload under way in this tab still has to send, by its id: room on the
// server's disk that is spoken for but not yet used.
const toCome = new Map()

/** Note that an upload has `bytes` left to send. */
export const uploadRemaining = (id, bytes) => {
  if (toCome.has(id)) toCome.set(id, Math.max(0, bytes))
}

/** The upload is over, whichever way it ended. */
export const releaseUploadRoom = (id) => toCome.delete(id)

/**
 * Wait until the server's disk has room for an upload of `size` bytes. Only a server
 * that moves finished uploads to cloud storage makes room by itself; on any other, and
 * for a file its disk could never hold, this returns at once and the server answers for
 * itself. `onWait` is called when there is a wait.
 */
export const waitForUploadRoom = async (id, size, onWait) => {
  const needed = size + JOIN_BYTES
  const until = Date.now() + GIVE_UP_MS
  let waiting = false
  for (;;) {
    let room
    try {
      room = (await VideoService.getUploadRoom()).data
    } catch {
      break // no answer: let the upload itself find out
    }
    if (!room?.frees_up || room.room_bytes == null || needed > room.capacity_bytes) break
    const spokenFor = [...toCome.values()].reduce((sum, bytes) => sum + bytes, 0)
    if (room.room_bytes - spokenFor >= needed || Date.now() >= until) break
    if (!waiting) {
      waiting = true
      onWait()
    }
    await new Promise((resolve) => setTimeout(resolve, POLL_MS))
  }
  toCome.set(id, size)
}
