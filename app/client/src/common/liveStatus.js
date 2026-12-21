import React from 'react'
import LiveStreamService from '../services/LiveStreamService'

// Whether anyone is streaming, for the sidebar's Live entry: one poll shared by
// every component that asks, every 30 seconds while any of them is mounted. A
// room polls its own status, more often, with its private link's token.
const POLL_MS = 30000
let current = null
let timer = null
const listeners = new Set()

async function poll() {
  try {
    const res = await LiveStreamService.listStreams()
    const rooms = (res.data.live?.length || 0) + (res.data.offline?.length || 0)
    current = { live: (res.data.live?.length || 0) > 0, access: rooms > 0 || !!res.data.me }
  } catch {
    current = null
  }
  listeners.forEach((fn) => fn(current))
}

/** Tell the sidebar now that a stream started, without waiting for the poll. A room
 * going offline says nothing: another may still be live. */
export function announceLiveStatus(status) {
  if (!status.live) return
  current = { live: true, access: true }
  listeners.forEach((fn) => fn(current))
}

/** { live, access } or null before the first answer; undefined when `enabled` is false. */
export function useLiveStatus(enabled) {
  const [status, setStatus] = React.useState(current)
  React.useEffect(() => {
    if (!enabled) return undefined
    listeners.add(setStatus)
    if (listeners.size === 1) {
      poll()
      timer = setInterval(poll, POLL_MS)
    } else {
      setStatus(current)
    }
    return () => {
      listeners.delete(setStatus)
      if (listeners.size === 0) {
        clearInterval(timer)
        timer = null
      }
    }
  }, [enabled])
  return enabled ? status : undefined
}
