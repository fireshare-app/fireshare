import React from 'react'
import LiveStreamService from '../services/LiveStreamService'

// Whether someone is streaming, for the sidebar's Live entry: one poll shared by
// every component that asks, every 30 seconds while any of them is mounted. The
// live room polls its own status, more often, with the private room's token.
const POLL_MS = 30000
let current = null
let timer = null
const listeners = new Set()

async function poll() {
  try {
    const res = await LiveStreamService.getStatus()
    current = { live: !!res.data.live, access: res.data.access !== false }
  } catch {
    current = null
  }
  listeners.forEach((fn) => fn(current))
}

/** Tell the sidebar now that a stream started or stopped, without waiting for the poll. */
export function announceLiveStatus(status) {
  current = { live: !!status.live, access: status.access !== false }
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
