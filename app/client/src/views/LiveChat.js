import React from 'react'
import { useParams } from 'react-router-dom'
import Box from '@mui/material/Box'
import { LiveStreamService } from '../services'
import ChatPanel from '../components/live/ChatPanel'
import { useAnnounceChatPopout } from '../components/live/chatPopout'
import { useRoomToken, LIVE_COLORS as C } from '../components/live/liveUi'

// A room's chat alone, /live/<username>/chat: the window "Pop out chat" opens from
// the room. It is the room's own chat panel, so reading, sending and moderating
// work as they do there, for whoever this browser is (an account, or a guest with
// the nickname they picked). A private room's link token comes on the address.

const STATUS_POLL_MS = 30000

function Notice({ title, children }) {
  return (
    <Box
      sx={{
        height: '100vh',
        bgcolor: C.panel,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        textAlign: 'center',
        p: 3,
        gap: '6px',
      }}
    >
      <Box sx={{ fontSize: 18, fontWeight: 800 }}>{title}</Box>
      <Box sx={{ fontSize: 13.5, color: C.muted, maxWidth: 320 }}>{children}</Box>
    </Box>
  )
}

export default function LiveChat() {
  const { room } = useParams()
  const token = useRoomToken(room)
  const [status, setStatus] = React.useState(null)

  React.useEffect(() => {
    let gone = false
    const load = async () => {
      try {
        const r = await LiveStreamService.getStatus(room, token)
        if (!gone) setStatus(r.data)
      } catch (e) {
        if (gone) return
        const code = e.response?.status
        if (code === 404) setStatus({ missing: true })
        else if (code === 403) setStatus({ access: false })
        else setStatus((s) => (s && !s.missing ? s : { error: true }))
      }
    }
    setStatus(null)
    load()
    const t = setInterval(load, STATUS_POLL_MS)
    return () => {
      gone = true
      clearInterval(t)
    }
  }, [room, token])

  const usable = Boolean(status?.access) && status.chat_enabled !== false
  useAnnounceChatPopout(room, usable)

  const name = status?.streamer?.name
  React.useEffect(() => {
    const before = document.title
    document.title = name ? `Chat · ${name}` : 'Live chat'
    return () => {
      document.title = before
    }
  }, [name])

  if (!status) return <Box sx={{ height: '100vh', bgcolor: C.panel }} />
  if (status.missing) return <Notice title="There’s no live room here">The address may be wrong.</Notice>
  if (status.error) return <Notice title="The chat can’t be reached right now">It comes back on its own.</Notice>
  if (!status.access) {
    return <Notice title="This live room is private">Open its chat from the link the streamer shared.</Notice>
  }
  if (!usable) return <Notice title="Chat is turned off">This server’s live chat is switched off.</Notice>

  return (
    <ChatPanel
      room={room}
      token={token}
      live={Boolean(status.live)}
      streamerName={name}
      // Only a window a page opened can close itself; opened by hand, it is a tab like any other.
      onPopIn={window.opener ? () => window.close() : undefined}
      sx={{ height: '100vh' }}
    />
  )
}
