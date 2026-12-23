import React from 'react'

// The chat in a window of its own (/live/<username>/chat), and the room page
// knowing about it. The two find each other over a BroadcastChannel named for the
// room, so a reloaded room page still knows its chat is out; where the browser has
// no BroadcastChannel, the room watches the window it opened instead.

const channelName = (room) => `fireshare_live_chat:${String(room).toLowerCase()}`

function openChannel(room) {
  if (!room || typeof BroadcastChannel === 'undefined') return null
  try {
    return new BroadcastChannel(channelName(room))
  } catch {
    return null
  }
}

export function chatPopoutPath(room, token) {
  return `/live/${encodeURIComponent(room)}/chat${token ? `?t=${encodeURIComponent(token)}` : ''}`
}

/** For the room page: whether its chat is in a pop-out window, and opening and closing that window. */
export function useChatPopout(room, token) {
  const [popped, setPopped] = React.useState(false)
  const chanRef = React.useRef(null)
  const winRef = React.useRef(null)

  React.useEffect(() => {
    setPopped(false)
    winRef.current = null
    const chan = openChannel(room)
    chanRef.current = chan
    if (!chan) return undefined
    chan.onmessage = (e) => {
      if (e.data?.type === 'open') setPopped(true)
      else if (e.data?.type === 'closed') setPopped(false)
    }
    // A pop-out opened before this page loaded answers.
    chan.postMessage({ type: 'ping' })
    return () => {
      chan.close()
      chanRef.current = null
    }
  }, [room])

  React.useEffect(() => {
    if (!popped) return undefined
    const t = setInterval(() => {
      if (winRef.current?.closed) {
        winRef.current = null
        setPopped(false)
      }
    }, 1000)
    return () => clearInterval(t)
  }, [popped])

  const open = React.useCallback(() => {
    const win = window.open(
      chatPopoutPath(room, token),
      `fireshare-chat-${String(room).toLowerCase()}`,
      'popup=yes,width=420,height=720',
    )
    // Blocked by the browser: the chat stays where it is.
    if (!win) return false
    winRef.current = win
    win.focus?.()
    setPopped(true)
    return true
  }, [room, token])

  const close = React.useCallback(() => {
    chanRef.current?.postMessage({ type: 'close' })
    winRef.current?.close()
    winRef.current = null
    setPopped(false)
  }, [])

  return { popped, open, close }
}

/** For the pop-out window: tells the room's page it is open, and closes when asked back. */
export function useAnnounceChatPopout(room, active = true) {
  React.useEffect(() => {
    if (!active) return undefined
    const chan = openChannel(room)
    if (!chan) return undefined
    chan.onmessage = (e) => {
      if (e.data?.type === 'ping') chan.postMessage({ type: 'open' })
      else if (e.data?.type === 'close') window.close()
    }
    chan.postMessage({ type: 'open' })
    const bye = () => chan.postMessage({ type: 'closed' })
    window.addEventListener('pagehide', bye)
    return () => {
      bye()
      window.removeEventListener('pagehide', bye)
      chan.close()
    }
  }, [room, active])
}
