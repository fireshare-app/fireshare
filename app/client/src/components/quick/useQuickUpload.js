import React from 'react'
import { QuickShareService } from '../../services'
import { forget, kindOf, remember, takes } from '../../common/quickShare'
import { sizeLabel } from '../../common/trash'

const TRIES = 6
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

const typeProblem = (file, info) => {
  const kind = kindOf(file.name)
  const fits = kind && (info.accept === 'both' || info.accept === `${kind}s`)
  if (fits) return null
  return {
    title: `${file.name} isn’t a ${takes(info.accept)}`,
    text: `This server takes ${{ videos: 'videos: MP4, MOV or WebM', images: 'images' }[info.accept] || 'MP4, MOV and WebM videos, and images'}.`,
  }
}

const problemOf = (err, file, info) => {
  const { code, error } = err.response?.data || {}
  if (code === 'length') return { title: `${file.name} is too long`, text: `This server takes videos up to ${info.max_minutes} minutes.` }
  if (code === 'unreadable') return { title: `${file.name} couldn’t be read`, text: 'It may be damaged. Try saving or exporting it again.' }
  if (code) return { title: `${file.name} wasn’t uploaded`, text: error }
  return { title: 'The upload stopped', text: 'The connection was lost. Check it, then try again.' }
}

// Kept here rather than in the page, so an upload goes on while its uploader looks at the
// rest of the site, and is there again when they come back.
let state = { upload: null, problem: null, closed: null }
let running = null
const listeners = new Set()

// Closing the tab does stop it, so ask first.
const ask = (e) => {
  e.preventDefault()
  e.returnValue = ''
}
const busy = () => Boolean(state.upload) && state.upload.phase !== 'ready'
const set = (values) => {
  state = { ...state, ...values }
  if (busy()) window.addEventListener('beforeunload', ask)
  else window.removeEventListener('beforeunload', ask)
  listeners.forEach((fn) => fn())
}
const patch = (run, values) => running === run && set({ upload: { ...state.upload, ...values } })
const subscribe = (fn) => {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

// A part whose connection was lost can still be arriving, and the server waits for it.
async function finish(share, run) {
  for (let tries = 1; ; tries += 1) {
    try {
      return await QuickShareService.finish(share.code, share.key)
    } catch (err) {
      if (err.response?.data?.code !== 'busy' || tries >= TRIES || run.abort.signal.aborted) throw err
      await wait(1000 * 2 ** (tries - 1))
    }
  }
}

/** Sends a file, if it fits this server's limits (`info`). One at a time. `embedded` is whether
 * it comes from the box on another site. */
async function start(file, info, embedded = false) {
  if (running || !file) return
  const refused =
    typeProblem(file, info) ||
    (file.size > info.max_bytes && {
      title: `${file.name} is too large`,
      text: `It’s ${sizeLabel(file.size)}, and this server takes files up to ${sizeLabel(info.max_bytes)}.`,
      tooLarge: { size: file.size, max: info.max_bytes },
    })
  set({ problem: refused || null })
  if (refused) return
  const run = { abort: new AbortController() }
  running = run
  const preview = URL.createObjectURL(file)
  set({ upload: { phase: 'starting', file, kind: kindOf(file.name), preview, sent: 0, share: null } })
  let share
  try {
    share = (await QuickShareService.begin(file.name, file.size, embedded)).data
    run.share = share
    if (run.abort.signal.aborted) throw new Error('cancelled')
    remember(share)
    patch(run, { phase: 'uploading', share, startedAt: Date.now() })
    let offset = 0
    let failures = 0
    while (offset < file.size) {
      // Cancelled between two parts, or while waiting to try one again.
      if (run.abort.signal.aborted) throw new Error('cancelled')
      const from = offset
      try {
        const { data } = await QuickShareService.part(share.code, share.key, from, file.slice(from, from + share.part_bytes), {
          signal: run.abort.signal,
          onProgress: (loaded) => patch(run, { sent: Math.min(file.size, from + loaded) }),
        })
        offset = data.received
        failures = 0
      } catch (err) {
        if (run.abort.signal.aborted) throw err
        const { status, data } = err.response || {}
        if (status === 409 && Number.isFinite(data?.received) && data.received !== from) {
          offset = data.received
          continue
        }
        failures += 1
        // Refused for good, or the connection isn't coming back.
        if ((status >= 400 && status < 500) || failures >= TRIES) throw err
        await wait(1000 * 2 ** (failures - 1))
      }
    }
    if (run.abort.signal.aborted) throw new Error('cancelled')
    patch(run, { phase: 'processing', sent: file.size })
    const { data } = await finish(share, run)
    // The title may have been changed since the server answered.
    patch(run, { phase: 'ready', share: { ...share, ...data, name: state.upload.share.name } })
    if (running === run) running = null
  } catch (err) {
    if (share) {
      forget(share.code)
      QuickShareService.remove(share.code, share.key).catch(() => {})
    }
    if (running !== run) return
    running = null
    URL.revokeObjectURL(preview)
    set({ upload: null })
    if (run.abort.signal.aborted) return
    const code = err.response?.data?.code
    if (['limit', 'full', 'blocked', 'off', 'elsewhere'].includes(code)) set({ closed: err.response.data })
    else set({ problem: problemOf(err, file, info) })
  }
}

const renamed = (name) => state.upload?.share && set({ upload: { ...state.upload, share: { ...state.upload.share, name } } })

/** Ready for the next one. */
const reset = () => {
  if (state.upload?.preview) URL.revokeObjectURL(state.upload.preview)
  set({ upload: null, problem: null, closed: null })
}

/**
 * `upload` follows a file through its phases (starting, uploading, processing, ready). Its
 * link is only given out when it is ready. A lost connection is picked up where it stopped. `closed`
 * is why the server takes no uploads now, when it said so.
 */
export default function useQuickUpload() {
  const current = React.useSyncExternalStore(subscribe, () => state)
  return {
    ...current,
    busy: busy(),
    start,
    cancel: () => running?.abort.abort(),
    reset,
    renamed,
    dismiss: () => set({ problem: null }),
  }
}
