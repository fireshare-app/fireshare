import React from 'react'

import Api from '../services/Api'
import { getUrl } from './utils'
import { WATCHED_FRACTION } from './videoProgress'

// While a video plays, a signed-in account's place is sent this often...
const REPORT_EVERY_MS = 20000

// ...and also on pause, at the end, when the player goes away and when the page
// is hidden or closed. A request sent as the page closes has to be a keepalive
// fetch: an ordinary one is cancelled with the page.
const post = (path, body, keepalive) => {
  if (!keepalive) return Api().post(path, body).catch(() => {})
  return fetch(`${getUrl()}${path}`, {
    method: 'POST',
    credentials: 'include',
    keepalive: true,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).catch(() => {})
}

/**
 * Keeps the server's record of how far the signed-in account has watched a video
 * up to date, so collections show it as watched on any device. Does nothing
 * when `enabled` is false (visitors, whose progress stays in their browser).
 *
 * `watchPath` is where the record is sent: the video's own route by default, or
 * a collection's (CollectionService.watchPath), which names the video by its id in
 * the collection rather than its own.
 *
 * Returns { onTime(seconds), onPause(), onEnded(duration) } for the player.
 */
export function useWatchReporter(videoId, duration, enabled, watchPath) {
  const path = videoId ? watchPath || `/api/video/${videoId}/watch` : null
  const enabledRef = React.useRef(enabled)
  enabledRef.current = enabled
  const durationRef = React.useRef(duration)
  durationRef.current = duration
  const state = React.useRef(null)

  // `force` sends even though reporting was just switched off, for the last
  // position when a player closes.
  const flush = React.useCallback(
    (keepalive = false, force = false) => {
      const s = state.current
      if ((!enabledRef.current && !force) || !videoId || !s?.last || s.last.position === s.sentPosition) return
      s.sentPosition = s.last.position
      s.sentAt = Date.now()
      post(path, s.last, keepalive)
    },
    [videoId, path],
  )

  React.useEffect(() => {
    state.current = { last: null, sentAt: 0, sentPosition: null, finished: false }
    const onHide = () => flush(true)
    const onVisibility = () => document.visibilityState === 'hidden' && flush(true)
    window.addEventListener('pagehide', onHide)
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      flush(true)
      window.removeEventListener('pagehide', onHide)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [videoId, flush])

  // A player that is closed rather than unmounted (the video modal) switches
  // reporting off: send where it got to first.
  React.useEffect(() => {
    if (!enabled) return undefined
    return () => flush(true, true)
  }, [enabled, flush])

  return React.useMemo(
    () => ({
      onTime(position) {
        const s = state.current
        // 0 is what a torn-down or not yet started element reports.
        if (!s || !(position > 0)) return
        const total = durationRef.current
        s.last = { position, duration: total || undefined }
        const crossing = !s.finished && total > 0 && position / total >= WATCHED_FRACTION
        if (crossing) s.finished = true
        if (crossing || Date.now() - s.sentAt >= REPORT_EVERY_MS) flush()
      },
      onPause() {
        flush()
      },
      onEnded(endDuration) {
        const s = state.current
        if (!s || !enabledRef.current || !videoId) return
        const total = endDuration || durationRef.current
        s.finished = true
        s.last = { position: total || 0, duration: total || undefined }
        s.sentPosition = s.last.position
        post(path, { ...s.last, ended: true })
      },
    }),
    [videoId, path, flush],
  )
}
