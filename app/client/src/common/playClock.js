import React from 'react'

/** Where a player is, for the few things that follow it, so the rest of the page isn't drawn
 * again several times a second. */
export const createPlayClock = () => {
  let now = 0
  const listeners = new Set()
  return {
    get: () => now,
    set: (seconds) => {
      now = seconds || 0
      listeners.forEach((tell) => tell())
    },
    subscribe: (tell) => {
      listeners.add(tell)
      return () => listeners.delete(tell)
    },
  }
}

export const usePlayClock = (clock, read) => React.useSyncExternalStore(clock.subscribe, () => read(clock.get()))
