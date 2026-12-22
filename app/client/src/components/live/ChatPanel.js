import React from 'react'
import { useNavigate } from 'react-router-dom'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import IconButton from '@mui/material/IconButton'
import InputBase from '@mui/material/InputBase'
import Menu from '@mui/material/Menu'
import MenuItem from '@mui/material/MenuItem'
import Divider from '@mui/material/Divider'
import Popover from '@mui/material/Popover'
import Switch from '@mui/material/Switch'
import Tooltip from '@mui/material/Tooltip'
import Dialog from '@mui/material/Dialog'
import useMediaQuery from '@mui/material/useMediaQuery'
import SendRoundedIcon from '@mui/icons-material/SendRounded'
import SearchIcon from '@mui/icons-material/Search'
import PeopleIcon from '@mui/icons-material/People'
import ShieldIcon from '@mui/icons-material/Shield'
import MoreVertIcon from '@mui/icons-material/MoreVert'
import EmojiEmotionsOutlinedIcon from '@mui/icons-material/EmojiEmotionsOutlined'
import TimerOutlinedIcon from '@mui/icons-material/TimerOutlined'
import OpenInNewIcon from '@mui/icons-material/OpenInNew'
import OpenInNewOffIcon from '@mui/icons-material/OpenInNewOff'
import { LiveStreamService } from '../../services'
import { Avatar, PanelButton, RoleBadge, nameColors, LIVE_COLORS as C } from './liveUi'
import { menuPaperSx, menuItemSx } from '../settings/SettingsUI'
import { EmoteImg, MessageText, mentions, useEmotes, useEmoteCompletion } from './emotes'

// The live chat. It talks to the live service over a WebSocket (/_chat/), which
// knows who this is from a ticket Flask signs (api/live_stream.py chat_ticket):
// an account by its name and role, a signed-out visitor by the nickname they pick
// and, for moderation, their address. See live_service.py for the protocol.

const MAX_MESSAGES = 300
const SLOW_CHOICES = [
  [0, 'Off'],
  [3, '3s'],
  [10, '10s'],
  [30, '30s'],
  [60, '1m'],
]
const TIMEOUTS = [
  [60, '1 minute'],
  [600, '10 minutes'],
  [3600, '1 hour'],
  [86400, '24 hours'],
]
const RANK = { host: 3, admin: 3, mod: 2, user: 1, guest: 0 }
const EMOJI = [
  '✅',
  '❌',
  '👍',
  '👎',
  '🔥',
  '😂',
  '❤️',
  '🎉',
  '😮',
  '👏',
  '😭',
  '💀',
  '🙌',
  '👀',
  '💯',
  '🤯',
  '😎',
  '🥲',
  '⚽',
  '🏆',
  '🎮',
  '👋',
  '😅',
  '🤝',
  '✨',
  '🙏',
  '😴',
]

function chatSocketUrl(ticket) {
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${window.location.host}/_chat/?ticket=${encodeURIComponent(ticket)}`
}

function canModerate(me, target) {
  if (!me?.moderator || !target) return false
  if (RANK[target.role] < RANK[me.role]) return true
  // The streamer and administrators can moderate moderators.
  return RANK[me.role] === 3 && target.role === 'mod'
}

function useChatSocket(room, token, guestName) {
  const [state, setState] = React.useState({
    connected: false,
    messages: [],
    room: null,
    you: null,
    viewers: 0,
    chatters: 0,
  })
  const [flash, setFlash] = React.useState(null)
  const wsRef = React.useRef(null)
  const [ticketError, setTicketError] = React.useState(null)

  React.useEffect(() => {
    let closed = false
    let retry = 0
    let timer = null
    const connect = async () => {
      let ticket
      try {
        ticket = (await LiveStreamService.getChatTicket(room, token, guestName)).data.ticket
        setTicketError(null)
      } catch (e) {
        const msg = e.response?.data
        if (guestName != null && (e.response?.status === 409 || e.response?.status === 400)) {
          setTicketError(typeof msg === 'string' ? msg : 'Pick another name.')
          return
        }
        timer = setTimeout(connect, Math.min(15000, 1000 * 2 ** retry++))
        return
      }
      if (closed) return
      const ws = new WebSocket(chatSocketUrl(ticket))
      wsRef.current = ws
      ws.onopen = () => {
        retry = 0
        setState((s) => ({ ...s, connected: true }))
      }
      ws.onmessage = (ev) => {
        let msg
        try {
          msg = JSON.parse(ev.data)
        } catch {
          return
        }
        setState((s) => {
          switch (msg.type) {
            case 'hello':
              return {
                ...s,
                you: msg.you,
                room: msg.room,
                messages: msg.history || [],
                viewers: msg.viewers ?? s.viewers,
                chatters: msg.chatters ?? s.chatters,
              }
            case 'msg':
              return { ...s, messages: [...s.messages, msg.message].slice(-MAX_MESSAGES) }
            case 'deleted': {
              const ids = new Set(msg.ids)
              return { ...s, messages: s.messages.filter((m) => !ids.has(m.id)) }
            }
            case 'cleared':
              return {
                ...s,
                messages: [{ id: `sys-${Date.now()}`, system: true, text: `Chat was cleared by ${msg.by}.` }],
              }
            case 'notice':
              return {
                ...s,
                messages: [...s.messages, { id: `sys-${Date.now()}-${Math.random()}`, system: true, text: msg.text }],
              }
            case 'room': {
              // A new broadcast starts a fresh chat, whether the room was live (a
              // stream right after another) or offline, showing the last one's.
              const fresh = msg.room?.live && msg.room.broadcast_id && msg.room.broadcast_id !== s.room?.broadcast_id
              return { ...s, room: msg.room, messages: fresh ? [] : s.messages }
            }
            case 'you':
              return { ...s, you: msg.you }
            case 'viewers':
              return { ...s, viewers: msg.viewers, chatters: msg.chatters }
            default:
              return s
          }
        })
        if (msg.type === 'error') setFlash({ text: msg.text, code: msg.code, at: Date.now() })
      }
      ws.onclose = () => {
        wsRef.current = null
        setState((s) => ({ ...s, connected: false }))
        if (!closed) timer = setTimeout(connect, Math.min(15000, 1000 * 2 ** retry++))
      }
    }
    connect()
    return () => {
      closed = true
      clearTimeout(timer)
      wsRef.current?.close()
    }
  }, [room, token, guestName])

  const send = React.useCallback((payload) => {
    const ws = wsRef.current
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(payload))
      return true
    }
    return false
  }, [])

  return { ...state, send, flash, setFlash, ticketError }
}

function Message({ m, me, onMod, showMenu }) {
  const [anchor, setAnchor] = React.useState(null)
  if (m.system) {
    return <Box sx={{ py: '6px', px: '16px', fontSize: 12.5, color: C.faint, textAlign: 'center' }}>{m.text}</Box>
  }
  const { color } = nameColors(m.name)
  const moderatable = canModerate(me, m)
  // Someone else @mentioning you: a tinted background.
  const forMe = Boolean(me?.name) && m.name !== me.name && mentions(m.text, me.name)
  return (
    <Box
      data-mention={forMe || undefined}
      sx={{
        position: 'relative',
        display: 'flex',
        gap: '8px',
        px: '8px',
        py: '5px',
        borderRadius: '8px',
        mx: '4px',
        ...(forMe && { bgcolor: 'rgba(194, 224, 255, 0.10)' }),
        '&:hover': { bgcolor: forMe ? 'rgba(194, 224, 255, 0.14)' : 'rgba(194, 224, 255, 0.05)' },
        '&:hover .msg-menu, & .msg-menu[aria-expanded="true"]': { opacity: 1 },
      }}
    >
      <Avatar name={m.name} src={m.avatar} sx={{ mt: '1px' }} />
      <Box sx={{ minWidth: 0, flex: 1, fontSize: 14.5, lineHeight: 1.45, color: '#E7EBF0', overflowWrap: 'anywhere' }}>
        {m.role !== 'user' && <RoleBadge role={m.role} />}
        <Box component="span" sx={{ fontWeight: 700, color, mr: '6px' }}>
          {m.name}
        </Box>
        <MessageText text={m.text} />
      </Box>
      {showMenu && moderatable && (
        <>
          <IconButton
            className="msg-menu"
            size="small"
            aria-label={`Moderate ${m.name}`}
            aria-expanded={Boolean(anchor)}
            onClick={(e) => setAnchor(e.currentTarget)}
            sx={{ opacity: 0, alignSelf: 'flex-start', p: '2px', color: C.muted }}
          >
            <MoreVertIcon sx={{ fontSize: 18 }} />
          </IconButton>
          <Menu
            anchorEl={anchor}
            open={Boolean(anchor)}
            onClose={() => setAnchor(null)}
            slotProps={{ paper: { sx: { ...menuPaperSx, minWidth: 200 } } }}
          >
            <MenuItem
              sx={menuItemSx()}
              onClick={() => {
                setAnchor(null)
                onMod({ action: 'delete', id: m.id })
              }}
            >
              Delete message
            </MenuItem>
            <Divider sx={{ my: '4px !important', borderColor: C.rowBorder }} />
            <Box
              sx={{ px: '14px', py: '4px', fontSize: 11.5, fontWeight: 700, color: C.faint, letterSpacing: '0.06em' }}
            >
              TIME OUT {m.role === 'guest' ? '(BY IP)' : ''}
            </Box>
            {TIMEOUTS.map(([seconds, label]) => (
              <MenuItem
                key={seconds}
                sx={menuItemSx()}
                onClick={() => {
                  setAnchor(null)
                  onMod({ action: 'timeout', id: m.id, seconds })
                }}
              >
                {label}
              </MenuItem>
            ))}
            <Divider sx={{ my: '4px !important', borderColor: C.rowBorder }} />
            <MenuItem
              sx={menuItemSx(true)}
              onClick={() => {
                setAnchor(null)
                onMod({ action: 'ban', id: m.id })
              }}
            >
              Ban {m.name}
              {m.role === 'guest' ? ' (by IP)' : ''}
            </MenuItem>
          </Menu>
        </>
      )}
    </Box>
  )
}

function Segmented({ value, options, onChange }) {
  return (
    <Box sx={{ display: 'flex', p: '3px', borderRadius: '9px', border: `1px solid ${C.border}`, bgcolor: '#071425' }}>
      {options.map(([v, label]) => (
        <ButtonBase
          key={v}
          onClick={() => onChange(v)}
          aria-pressed={value === v}
          sx={{
            flex: 1,
            height: 28,
            borderRadius: '7px',
            fontSize: 13,
            fontWeight: 600,
            color: value === v ? '#fff' : C.muted,
            bgcolor: value === v ? '#0F3A6B' : 'transparent',
            border: `1px solid ${value === v ? '#2C6CB8' : 'transparent'}`,
          }}
        >
          {label}
        </ButtonBase>
      ))}
    </Box>
  )
}

export function RestrictionsDialog({ open, onClose }) {
  const [rows, setRows] = React.useState(null)
  const load = React.useCallback(() => {
    LiveStreamService.getRestrictions()
      .then((r) => setRows(r.data))
      .catch(() => setRows([]))
  }, [])
  React.useEffect(() => {
    if (open) load()
  }, [open, load])
  const lift = async (id) => {
    await LiveStreamService.liftRestriction(id).catch(() => {})
    load()
  }
  return (
    <Dialog
      open={open}
      onClose={onClose}
      PaperProps={{ sx: { bgcolor: C.chat, border: `1px solid ${C.border}`, borderRadius: '14px', width: 420 } }}
    >
      <Box sx={{ p: '18px 20px 8px', fontSize: 17, fontWeight: 700 }}>Muted and banned</Box>
      <Box sx={{ px: '20px', pb: '6px', fontSize: 13, color: C.muted }}>
        Guests are muted and banned by IP address. Lifting one lets them chat again at once.
      </Box>
      <Box sx={{ px: '12px', pb: '14px', maxHeight: 360, overflowY: 'auto' }}>
        {rows === null && <Box sx={{ p: '12px', color: C.muted, fontSize: 14 }}>Loading…</Box>}
        {rows?.length === 0 && <Box sx={{ p: '12px', color: C.muted, fontSize: 14 }}>No one is muted or banned.</Box>}
        {rows?.map((r) => (
          <Box
            key={r.id}
            sx={{
              display: 'flex',
              alignItems: 'center',
              gap: '10px',
              p: '10px 8px',
              borderTop: `1px solid ${C.rowBorder}`,
            }}
          >
            <Avatar name={r.name} size={26} />
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Box sx={{ fontWeight: 600, fontSize: 14 }}>
                {r.name || 'Someone'} {r.guest && <RoleBadge role="guest" />}
              </Box>
              <Box sx={{ fontSize: 12.5, color: C.faint }}>
                {r.kind === 'ban' ? 'Banned' : `Timed out until ${new Date(r.until).toLocaleTimeString()}`}
              </Box>
            </Box>
            {r.can_lift !== false && (
              <ButtonBase
                onClick={() => lift(r.id)}
                sx={{
                  px: '10px',
                  height: 30,
                  borderRadius: '7px',
                  border: `1px solid ${C.border}`,
                  fontSize: 13,
                  fontWeight: 600,
                }}
              >
                Lift
              </ButtonBase>
            )}
          </Box>
        ))}
      </Box>
    </Dialog>
  )
}

function ModMenu({ room, onMod }) {
  const [anchor, setAnchor] = React.useState(null)
  const [restrictionsOpen, setRestrictionsOpen] = React.useState(false)
  const live = room?.live
  return (
    <>
      <Tooltip title="Moderation">
        <IconButton
          size="small"
          aria-label="Moderation"
          onClick={(e) => setAnchor(e.currentTarget)}
          sx={{ color: anchor ? '#fff' : C.muted }}
        >
          <ShieldIcon sx={{ fontSize: 20 }} />
        </IconButton>
      </Tooltip>
      <Popover
        open={Boolean(anchor)}
        anchorEl={anchor}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        slotProps={{ paper: { sx: { ...menuPaperSx, width: 300, p: '6px 0' } } }}
      >
        <Box sx={{ px: '16px', py: '8px', fontSize: 12, fontWeight: 700, color: C.faint, letterSpacing: '0.08em' }}>
          CHAT MODES {live ? '' : '· WHEN LIVE'}
        </Box>
        <Box
          sx={{ display: 'flex', alignItems: 'center', px: '16px', py: '6px', opacity: live ? 1 : 0.5 }}
          component="label"
        >
          <Box sx={{ flex: 1 }}>
            <Box sx={{ fontSize: 14, fontWeight: 600 }}>Emote-only</Box>
            <Box sx={{ fontSize: 12.5, color: C.muted }}>Messages must be emotes or emoji only.</Box>
          </Box>
          <Switch
            size="small"
            disabled={!live}
            checked={!!room?.emoji_only}
            onChange={(e) => onMod({ action: 'set', emoji_only: e.target.checked })}
          />
        </Box>
        <Box
          sx={{ display: 'flex', alignItems: 'center', px: '16px', py: '6px', opacity: live ? 1 : 0.5 }}
          component="label"
        >
          <Box sx={{ flex: 1 }}>
            <Box sx={{ fontSize: 14, fontWeight: 600 }}>Guests can chat</Box>
            <Box sx={{ fontSize: 12.5, color: C.muted }}>Off: signed-in viewers only.</Box>
          </Box>
          <Switch
            size="small"
            disabled={!live}
            checked={!!room?.guests_can_chat}
            onChange={(e) => onMod({ action: 'set', guests_can_chat: e.target.checked })}
          />
        </Box>
        <Box sx={{ px: '16px', pt: '8px', pb: '10px', opacity: live ? 1 : 0.5, pointerEvents: live ? 'auto' : 'none' }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: 14, fontWeight: 600, mb: '8px' }}>
            <TimerOutlinedIcon sx={{ fontSize: 17 }} /> Slow mode
          </Box>
          <Segmented
            value={room?.slow_mode || 0}
            options={SLOW_CHOICES}
            onChange={(v) => onMod({ action: 'set', slow_mode: v })}
          />
          <Box sx={{ fontSize: 12, color: C.faint, mt: '6px' }}>Moderators aren’t held to it.</Box>
        </Box>
        <Divider sx={{ borderColor: C.rowBorder }} />
        <MenuItem
          sx={menuItemSx()}
          onClick={() => {
            setAnchor(null)
            setRestrictionsOpen(true)
          }}
        >
          Muted and banned…
        </MenuItem>
        <MenuItem
          sx={menuItemSx(true)}
          disabled={!live}
          onClick={() => {
            setAnchor(null)
            if (window.confirm('Clear every message in the chat for everyone?')) onMod({ action: 'clear' })
          }}
        >
          Clear chat
        </MenuItem>
      </Popover>
      <RestrictionsDialog open={restrictionsOpen} onClose={() => setRestrictionsOpen(false)} />
    </>
  )
}

function useCountdown(until) {
  const [, tick] = React.useState(0)
  React.useEffect(() => {
    if (!until) return undefined
    const t = setInterval(() => tick((n) => n + 1), 1000)
    return () => clearInterval(t)
  }, [until])
  if (!until) return null
  return Math.max(0, Math.ceil((new Date(until).getTime() - Date.now()) / 1000))
}

function fmtLeft(s) {
  if (s >= 3600) return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

function NicknameForm({ error, onPick }) {
  const navigate = useNavigate()
  const [name, setName] = React.useState('')
  return (
    <Box
      component="form"
      onSubmit={(e) => {
        e.preventDefault()
        if (name.trim()) onPick(name.trim())
      }}
      sx={{ display: 'flex', flexDirection: 'column', gap: '8px' }}
    >
      <Box sx={{ fontSize: 13, color: C.muted }}>Pick a name to chat, or sign in.</Box>
      <Box sx={{ display: 'flex', gap: '8px' }}>
        <InputBase
          value={name}
          onChange={(e) => setName(e.target.value.slice(0, 24))}
          placeholder="Your name"
          inputProps={{ 'aria-label': 'Your chat name', maxLength: 24 }}
          sx={{
            flex: 1,
            height: 40,
            px: '12px',
            borderRadius: '9px',
            border: `1px solid ${error ? '#FF6373' : C.border}`,
            bgcolor: '#0A1929',
            fontSize: 14,
          }}
        />
        <ButtonBase
          type="submit"
          sx={{ px: '14px', borderRadius: '9px', bgcolor: C.primary, fontWeight: 700, fontSize: 14 }}
        >
          Chat
        </ButtonBase>
      </Box>
      {error && <Box sx={{ fontSize: 12.5, color: C.danger }}>{error}</Box>}
      <ButtonBase
        onClick={() => navigate(`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`)}
        sx={{ alignSelf: 'flex-start', fontSize: 13, color: C.link, fontWeight: 600 }}
      >
        Sign in instead
      </ButtonBase>
    </Box>
  )
}

function Composer({ chat, onNickname, streamerName }) {
  const [text, setText] = React.useState('')
  const [emojiAnchor, setEmojiAnchor] = React.useState(null)
  const inputRef = React.useRef(null)
  // Phones and tablets get a send button; everyone else presses Enter.
  const touch = useMediaQuery('(hover: none) and (pointer: coarse)')
  const [lastSent, setLastSent] = React.useState(0)
  const [, tick] = React.useState(0)
  const { you, room } = chat
  // People who chatted lately, latest first, for @ completion.
  const names = React.useMemo(() => {
    const seen = new Set()
    const out = []
    for (let i = chat.messages.length - 1; i >= 0 && out.length < 50; i--) {
      const n = chat.messages[i].name
      if (n && n !== you?.name && !chat.messages[i].system && !seen.has(n)) {
        seen.add(n)
        out.push(n)
      }
    }
    return out
  }, [chat.messages, you?.name])
  const onTab = useEmoteCompletion(text, setText, inputRef, names)
  const restriction = you?.restriction
  const left = useCountdown(restriction?.kind === 'timeout' ? restriction.until : null)
  const slow = !you?.moderator && room?.slow_mode ? room.slow_mode : 0
  const slowLeft = slow ? Math.max(0, Math.ceil(slow - (Date.now() - lastSent) / 1000)) : 0
  React.useEffect(() => {
    if (!slowLeft) return undefined
    const t = setTimeout(() => tick((n) => n + 1), 500)
    return () => clearTimeout(t)
  })
  React.useEffect(() => {
    if (chat.flash?.code === 'slow') setLastSent(Date.now())
  }, [chat.flash])

  if (!room?.live) {
    return (
      <Box sx={{ textAlign: 'center', py: '6px' }}>
        <Box sx={{ fontWeight: 700, fontSize: 14.5 }}>Chat opens when {streamerName || 'the stream'} goes live</Box>
        <Box sx={{ fontSize: 12.5, color: C.muted, mt: '2px' }}>
          Messages from the last stream stay here until the next one starts.
        </Box>
      </Box>
    )
  }
  if (!room.chat_enabled) {
    return <Box sx={{ textAlign: 'center', fontSize: 13.5, color: C.muted, py: '8px' }}>Chat is turned off.</Box>
  }
  if (you?.read_only) {
    return <NicknameForm error={chat.ticketError} onPick={onNickname} />
  }
  if (restriction?.kind === 'ban' || (restriction?.kind === 'timeout' && left > 0)) {
    return (
      <Box sx={{ textAlign: 'center', py: '6px' }}>
        <Box sx={{ fontWeight: 700, fontSize: 14.5 }}>
          {restriction.kind === 'ban' ? 'You’re banned from this chat' : `You’re timed out for ${fmtLeft(left)}`}
        </Box>
        <Box sx={{ fontSize: 12.5, color: C.muted, mt: '2px' }}>You can still watch and read along.</Box>
      </Box>
    )
  }
  if (you?.role === 'guest' && !room.guests_can_chat) {
    return (
      <Box sx={{ textAlign: 'center', fontSize: 13.5, color: C.muted, py: '8px' }}>
        Only signed-in viewers can chat right now.
      </Box>
    )
  }

  const submit = (e) => {
    e?.preventDefault()
    const value = text.trim()
    if (!value || slowLeft) return
    if (chat.send({ type: 'send', text: value })) {
      setText('')
      setLastSent(Date.now())
    }
  }
  const insert = (code) => {
    setText((t) => `${t}${t && !/\s$/.test(t) ? ' ' : ''}${code} `.slice(0, 300))
    inputRef.current?.focus()
  }
  const placeholder = room.emoji_only && !you?.moderator ? 'Emotes and emoji only' : 'Say something…'
  return (
    <Box component="form" onSubmit={submit}>
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: '2px',
          pl: '12px',
          pr: '4px',
          height: 44,
          borderRadius: '10px',
          border: `1px solid ${C.border}`,
          bgcolor: '#0A1929',
          '&:focus-within': { borderColor: '#3399FF' },
        }}
      >
        <InputBase
          value={text}
          inputRef={inputRef}
          onChange={(e) => setText(e.target.value.slice(0, 300))}
          onKeyDown={(e) => {
            // Focus is back here after a pick while the picker stays open.
            if (e.key === 'Escape' && emojiAnchor) {
              setEmojiAnchor(null)
              return
            }
            if (onTab(e)) return
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit(e)
          }}
          placeholder={placeholder}
          inputProps={{ 'aria-label': 'Chat message', maxLength: 300, enterKeyHint: 'send' }}
          sx={{ flex: 1, fontSize: 14.5 }}
        />
        {slowLeft > 0 && (
          <Tooltip title="Slow mode">
            <Box
              sx={{ fontSize: 12.5, fontWeight: 700, color: C.muted, px: '6px', fontVariantNumeric: 'tabular-nums' }}
            >
              {slowLeft}s
            </Box>
          </Tooltip>
        )}
        <IconButton
          size="small"
          aria-label="Emotes"
          onClick={(e) => setEmojiAnchor(e.currentTarget)}
          sx={{ color: emojiAnchor ? '#fff' : C.muted }}
        >
          <EmojiEmotionsOutlinedIcon sx={{ fontSize: 20 }} />
        </IconButton>
        {touch && (
          <IconButton
            type="submit"
            size="small"
            aria-label="Send"
            disabled={!text.trim() || slowLeft > 0}
            sx={{ color: '#66B2FF', '&.Mui-disabled': { color: C.faint } }}
          >
            <SendRoundedIcon sx={{ fontSize: 20 }} />
          </IconButton>
        )}
      </Box>
      <EmotePicker
        anchor={emojiAnchor}
        onClose={() => {
          setEmojiAnchor(null)
          inputRef.current?.focus()
        }}
        onPick={insert}
      />
      <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px', mt: '6px', fontSize: 12, color: C.faint }}>
        <span>Chatting as {you?.name}</span>
        {room.emoji_only && <span>· Emote-only</span>}
        {slow > 0 && <span>· Slow mode {slow}s</span>}
      </Box>
    </Box>
  )
}

function EmotePicker({ anchor, onClose, onPick }) {
  const { list } = useEmotes()
  const [query, setQuery] = React.useState('')
  const q = query.trim().toLowerCase()
  const emotes = q ? list.filter((e) => e.code.toLowerCase().includes(q)) : list
  const cell = { height: 38, borderRadius: '6px', '&:hover, &:focus-visible': { bgcolor: 'rgba(255,255,255,0.08)' } }
  const heading = {
    px: '4px',
    pt: '10px',
    pb: '6px',
    fontSize: 11.5,
    fontWeight: 700,
    color: C.faint,
    letterSpacing: '0.06em',
  }
  return (
    <Popover
      open={Boolean(anchor)}
      anchorEl={anchor}
      onClose={onClose}
      // A pick puts focus back in the message box, so Enter sends from there,
      // and closing leaves it there rather than on the Emotes button.
      disableEnforceFocus
      disableRestoreFocus
      TransitionProps={{ onExited: () => setQuery('') }}
      anchorOrigin={{ vertical: 'top', horizontal: 'right' }}
      transformOrigin={{ vertical: 'bottom', horizontal: 'right' }}
      slotProps={{ paper: { sx: { ...menuPaperSx, p: '8px', width: 340, maxWidth: 'calc(100vw - 24px)' } } }}
    >
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: '6px',
          px: '10px',
          height: 36,
          borderRadius: '8px',
          border: `1px solid ${C.border}`,
          bgcolor: '#071425',
          '&:focus-within': { borderColor: '#3399FF' },
        }}
      >
        <SearchIcon sx={{ fontSize: 18, color: C.faint }} />
        <InputBase
          autoFocus
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search emotes"
          inputProps={{ 'aria-label': 'Search emotes' }}
          sx={{ flex: 1, fontSize: 14 }}
        />
      </Box>
      <Box sx={{ maxHeight: 300, overflowY: 'auto', mt: '2px' }}>
        {list.length > 0 && (
          <>
            <Box sx={heading}>BETTERTTV</Box>
            {emotes.length === 0 && (
              <Box sx={{ px: '4px', py: '6px', fontSize: 13, color: C.muted }}>No emote matches.</Box>
            )}
            <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(44px, 1fr))', gap: '2px' }}>
              {emotes.map((e) => (
                <Tooltip key={e.code} title={e.code} disableInteractive placement="top">
                  <ButtonBase aria-label={e.code} onClick={() => onPick(e.code)} sx={cell}>
                    <EmoteImg emote={e} sx={{ maxWidth: 40 }} />
                  </ButtonBase>
                </Tooltip>
              ))}
            </Box>
          </>
        )}
        {!q && (
          <>
            <Box sx={heading}>EMOJI</Box>
            <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(44px, 1fr))', gap: '2px' }}>
              {EMOJI.map((e) => (
                <ButtonBase key={e} onClick={() => onPick(e)} sx={{ ...cell, fontSize: 22 }}>
                  {e}
                </ButtonBase>
              ))}
            </Box>
          </>
        )}
      </Box>
      <Box sx={{ px: '4px', pt: '8px', fontSize: 12, color: C.faint }}>
        Type a code like <b>catJAM</b> in chat. Tab finishes codes and @names.
      </Box>
    </Popover>
  )
}

/** In the chat's place on the room page while the chat is in its own window. */
export function ChatPoppedOut({ onBringBack, sx }) {
  return (
    <Box
      component="aside"
      aria-label="Live chat"
      sx={{ display: 'flex', flexDirection: 'column', bgcolor: C.panel, minHeight: 0, ...sx }}
    >
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          height: 56,
          px: '16px',
          borderBottom: `1px solid ${C.rowBorder}`,
          flexShrink: 0,
          fontWeight: 700,
          fontSize: 16,
        }}
      >
        Live chat
      </Box>
      <Box
        sx={{
          flex: 1,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          textAlign: 'center',
          gap: '8px',
          p: 3,
        }}
      >
        <OpenInNewIcon sx={{ fontSize: 30, color: C.muted }} />
        <Box sx={{ fontWeight: 700, fontSize: 15.5 }}>Chat is popped out</Box>
        <Box sx={{ fontSize: 13, color: C.muted, maxWidth: 260 }}>
          It’s open in its own window. Closing that window brings it back here too.
        </Box>
        <PanelButton onClick={onBringBack} sx={{ mt: '8px' }}>
          Bring chat back
        </PanelButton>
      </Box>
    </Box>
  )
}

/** `onPopOut` (the room page) puts a "Pop out chat" button in the header; `onPopIn`
 * (the pop-out window) one that sends the chat back to the room. */
export default function ChatPanel({ room, token, streamerName, live, onPopOut, onPopIn, sx }) {
  const [guestName, setGuestName] = React.useState(() => localStorage.getItem('live_guest_name'))
  const chat = useChatSocket(room, token, guestName)
  const listRef = React.useRef(null)
  const stick = React.useRef(true)

  React.useEffect(() => {
    const el = listRef.current
    if (el && stick.current) el.scrollTop = el.scrollHeight
  }, [chat.messages])

  React.useEffect(() => {
    if (!chat.flash) return undefined
    const t = setTimeout(() => chat.setFlash(null), 3500)
    return () => clearTimeout(t)
  }, [chat.flash, chat])

  React.useEffect(() => {
    if (chat.ticketError) {
      localStorage.removeItem('live_guest_name')
    }
  }, [chat.ticketError])

  const pickName = (name) => {
    localStorage.setItem('live_guest_name', name)
    setGuestName(name)
  }

  const onMod = (payload) => chat.send({ type: 'mod', ...payload })
  const isLive = chat.room ? chat.room.live : live
  const me = chat.you

  return (
    <Box
      component="aside"
      aria-label="Live chat"
      sx={{ display: 'flex', flexDirection: 'column', bgcolor: C.panel, minHeight: 0, ...sx }}
    >
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: '8px',
          height: 56,
          px: '16px',
          borderBottom: `1px solid ${C.rowBorder}`,
          flexShrink: 0,
        }}
      >
        <Box sx={{ fontWeight: 700, fontSize: 16, flex: 1 }}>Live chat</Box>
        {isLive ? (
          <Tooltip title={`${chat.chatters} in chat · ${chat.viewers} watching`}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: '6px', color: C.muted, fontSize: 14 }}>
              <PeopleIcon sx={{ fontSize: 18 }} />
              {chat.viewers}
            </Box>
          </Tooltip>
        ) : (
          <Box
            sx={{
              px: '8px',
              py: '2px',
              borderRadius: '999px',
              border: `1px solid ${C.border}`,
              fontSize: 11.5,
              fontWeight: 700,
              color: C.muted,
            }}
          >
            Offline
          </Box>
        )}
        {me?.moderator && <ModMenu room={chat.room} onMod={onMod} />}
        {onPopOut && (
          <Tooltip title="Pop out chat">
            <IconButton size="small" aria-label="Pop out chat" onClick={onPopOut} sx={{ color: C.muted }}>
              <OpenInNewIcon sx={{ fontSize: 19 }} />
            </IconButton>
          </Tooltip>
        )}
        {onPopIn && (
          <Tooltip title="Return chat to the room">
            <IconButton size="small" aria-label="Return chat to the room" onClick={onPopIn} sx={{ color: C.muted }}>
              <OpenInNewOffIcon sx={{ fontSize: 19 }} />
            </IconButton>
          </Tooltip>
        )}
      </Box>
      <Box
        ref={listRef}
        onScroll={(e) => {
          const el = e.currentTarget
          stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40
        }}
        sx={{
          flex: 1,
          minHeight: 0,
          overflowY: 'auto',
          display: 'flex',
          flexDirection: 'column',
          py: '8px',
          opacity: isLive ? 1 : 0.6,
        }}
      >
        <Box sx={{ flex: 1 }} />
        {isLive && (
          <Box sx={{ textAlign: 'center', fontSize: 12.5, color: C.faint, py: '8px' }}>
            Welcome to the chat. Be kind.
          </Box>
        )}
        {chat.messages.map((m) => (
          <Message key={m.id} m={m} me={me} onMod={onMod} showMenu={isLive} />
        ))}
        {!chat.connected && (
          <Box sx={{ textAlign: 'center', fontSize: 12.5, color: C.faint, py: '8px' }}>Connecting to chat…</Box>
        )}
      </Box>
      {chat.flash && (
        <Box
          role="status"
          sx={{
            mx: '12px',
            mb: '6px',
            px: '12px',
            py: '8px',
            borderRadius: '8px',
            bgcolor: 'rgba(255, 220, 72, 0.10)',
            border: '1px solid rgba(255, 220, 72, 0.35)',
            color: '#FFE58A',
            fontSize: 13,
          }}
        >
          {chat.flash.text}
        </Box>
      )}
      <Box sx={{ p: '12px', borderTop: `1px solid ${C.rowBorder}`, flexShrink: 0 }}>
        <Composer chat={chat} onNickname={pickName} streamerName={streamerName} />
      </Box>
    </Box>
  )
}
