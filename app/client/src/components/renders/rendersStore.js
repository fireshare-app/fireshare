import React from 'react'
import EditorService from '../../services/EditorService'
import { isActive, jobOutcome } from '../editor/editModel'

// The signed-in user's renders, for the tray, the video cards and the modal, from any
// page: one store for the whole app, which the tray starts. Polled every two seconds
// while one is queued or running; otherwise refreshed when the tab comes back into view
// and when a render starts (announceRender).

const RENDER_STARTED = 'fireshare:render-started'
const NOTIFY_KEY = 'renderNotify'
const ACTIVE_POLL_MS = 2000
// After a request that failed some other way than by being refused (the server busy
// or restarting, the network gone for a moment).
const RETRY_POLL_MS = 5000

let snapshot = { jobs: [], finished: null }
const listeners = new Set()
const seen = {}
let allowed = true
let timer = null
let starts = 0
// A render was just started and no list has shown it yet.
let expecting = false

const set = (patch) => {
  snapshot = { ...snapshot, ...patch }
  listeners.forEach((fn) => fn())
}

/** Ask to be told, with a browser notification, when render `jobId` finishes. */
export const notifyWhenDone = (jobId) => {
  try {
    const ids = JSON.parse(localStorage.getItem(NOTIFY_KEY) || '[]')
    localStorage.setItem(NOTIFY_KEY, JSON.stringify([...ids.filter((id) => id !== jobId), jobId].slice(-20)))
  } catch {
    // Private mode can refuse storage; the in-app toast still says it finished.
  }
}

const takeNotify = (jobId) => {
  try {
    const ids = JSON.parse(localStorage.getItem(NOTIFY_KEY) || '[]')
    if (!ids.includes(jobId)) return false
    localStorage.setItem(NOTIFY_KEY, JSON.stringify(ids.filter((id) => id !== jobId)))
    return true
  } catch {
    return false
  }
}

/** How a finished render went, in a sentence. */
export const jobText = (job) => {
  const outcome = jobOutcome(job)
  if (job.output === 'split') {
    const saved = job.results.filter((r) => r.status === 'done').length
    return saved === job.results.length ? `${saved} videos saved from “${job.title || 'Untitled'}”` : `${saved} of ${job.results.length} videos saved from “${job.title || 'Untitled'}”`
  }
  const title = job.results?.[0]?.title || job.title || 'Untitled'
  return outcome === 'done' ? `“${title}” is ready` : job.output === 'new' ? `“${title}” wasn’t saved` : `“${title}” did not render`
}

/** Where a finished render is to be seen: the video it made, or the editor saying why not. */
export const jobLink = (job) => {
  if (jobOutcome(job) !== 'done') return `/edit/${job.video_id}`
  if (job.output === 'split') return '/videos'
  return `/watch/${job.output === 'new' ? job.results[0].video_id : job.video_id}`
}

const tell = (job) => {
  if (typeof Notification === 'undefined' || Notification.permission !== 'granted') return
  const done = jobOutcome(job) === 'done'
  const title = done ? 'Your edit is ready' : 'A render failed'
  try {
    const n = new Notification(job.output === 'split' ? 'Your videos are saved' : title, {
      body: jobText(job),
      tag: `render-${job.id}`,
    })
    n.onclick = () => {
      window.focus()
      window.location.assign(jobLink(job))
    }
  } catch {
    // Some browsers only allow notifications from a service worker.
  }
}

export const refreshRenders = async () => {
  clearTimeout(timer)
  let list
  try {
    list = (await EditorService.listRenders()).data.renders || []
    allowed = true
    expecting = false
  } catch (err) {
    if ([401, 403].includes(err.response?.status)) {
      // Signed out, or no permission to edit: nothing to show, and no polling.
      allowed = false
      set({ jobs: [] })
      return
    }
    // One request failed. The renders are still what they were: keep showing them,
    // and ask again while one was running, or its end would never be seen.
    if (starts > 0 && (expecting || snapshot.jobs.some(isActive))) timer = setTimeout(refreshRenders, RETRY_POLL_MS)
    return
  }
  let finished = null
  for (const job of list) {
    const before = seen[job.id]
    if (before && isActive({ status: before }) && (job.status === 'done' || job.status === 'failed')) {
      if (takeNotify(job.id) && document.visibilityState !== 'visible') tell(job)
      finished = job
    }
    seen[job.id] = job.status
  }
  set(finished ? { jobs: list, finished } : { jobs: list })
  if (list.some(isActive)) timer = setTimeout(refreshRenders, ACTIVE_POLL_MS)
}

const onVisible = () => document.visibilityState === 'visible' && allowed && refreshRenders()

const onStarted = () => {
  expecting = true
  refreshRenders()
}

/** Keep the store current while the calling component is mounted (the tray). */
export const useRendersPolling = () => {
  React.useEffect(() => {
    starts += 1
    if (starts === 1) {
      refreshRenders()
      window.addEventListener(RENDER_STARTED, onStarted)
      document.addEventListener('visibilitychange', onVisible)
    }
    return () => {
      starts -= 1
      if (starts === 0) {
        clearTimeout(timer)
        window.removeEventListener(RENDER_STARTED, onStarted)
        document.removeEventListener('visibilitychange', onVisible)
      }
    }
  }, [])
}

const subscribe = (fn) => {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

/** {jobs, finished}: the user's renders, and the one that just finished, if any. */
export const useRenders = () => React.useSyncExternalStore(subscribe, () => snapshot)

/** The video's render the cards and modal show: one queued or running, or null.
 * Ones making new videos from it leave it as it is, so they aren't its own. */
export const useVideoRender = (videoId) => {
  const { jobs } = useRenders()
  return jobs.find((j) => j.video_id === videoId && j.output === 'replace' && isActive(j)) || null
}

export const clearFinished = () => set({ finished: null })

/** Tell the tray, cards and modal that a render started. */
export const announceRender = () => window.dispatchEvent(new Event(RENDER_STARTED))
