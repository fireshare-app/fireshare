import React from 'react'
import { useNavigate } from 'react-router-dom'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import IconButton from '@mui/material/IconButton'
import InputBase from '@mui/material/InputBase'
import Menu from '@mui/material/Menu'
import MenuItem from '@mui/material/MenuItem'
import Divider from '@mui/material/Divider'
import Tooltip from '@mui/material/Tooltip'
import useMediaQuery from '@mui/material/useMediaQuery'
import SendRoundedIcon from '@mui/icons-material/SendRounded'
import PeopleIcon from '@mui/icons-material/People'
import BlockIcon from '@mui/icons-material/Block'
import ClearAllIcon from '@mui/icons-material/ClearAll'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline'
import FlagOutlinedIcon from '@mui/icons-material/FlagOutlined'
import PersonOutlineIcon from '@mui/icons-material/PersonOutline'
import PollOutlinedIcon from '@mui/icons-material/PollOutlined'
import PushPinOutlinedIcon from '@mui/icons-material/PushPinOutlined'
import MoreVertIcon from '@mui/icons-material/MoreVert'
import EmojiEmotionsOutlinedIcon from '@mui/icons-material/EmojiEmotionsOutlined'
import TimerOutlinedIcon from '@mui/icons-material/TimerOutlined'
import OpenInNewIcon from '@mui/icons-material/OpenInNew'
import OpenInNewOffIcon from '@mui/icons-material/OpenInNewOff'
import { LiveStreamService } from '../../services'
import { useHover } from '../../common/movingPicture'
import { featureOn } from '../../common/utils'
import { adminsOnly } from '../../common/website'
import { Avatar, PanelButton, RoleBadge, nameColors, LIVE_COLORS as C } from './liveUi'
import { menuPaperSx, menuItemSx } from '../settings/SettingsUI'
import EmotePicker from './EmotePicker'
import { MessageText, mentions, useEmoteCompletion } from './emotes'
import RestrictionsDialog from '../moderation/RestrictionsDialog'
import { CommandHint, MarkerLine, Pinned } from './chat/parts'
import Poll, { PollForm } from './chat/Poll'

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
// How long a poll's result stays above the chat.
const SHOW_RESULT_MS = 120000
const RANK = { host: 3, admin: 3, mod: 2, user: 1, guest: 0 }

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

// Dividers and small headings in this file's menus.
const ruleSx = { my: '5px !important', mx: '4px', borderColor: 'rgb(var(--fs-line) / 0.14)' }
const menuHeadingSx = {
  px: '10px',
  pt: '5px',
  pb: '3px',
  fontSize: 11.5,
  fontWeight: 700,
  color: C.faint,
  letterSpacing: '0.06em',
}

// A poll says how long it has left; when that is, by this device's clock.
const timed = (poll) => poll && { ...poll, endsAt: Date.now() + poll.left * 1000 }

const markerLine = (marker) => ({ id: `mark-${marker.id}`, marker, sent: marker.sent })

/** The messages with a marker's line put in, or brought up to date. */
function withMarker(messages, marker) {
  const line = markerLine(marker)
  return messages.some((m) => m.id === line.id)
    ? messages.map((m) => (m.id === line.id ? line : m))
    : [...messages, line].slice(-MAX_MESSAGES)
}

function useChatSocket(room, token, guestName) {
  const [state, setState] = React.useState({
    connected: false,
    messages: [],
    room: null,
    poll: null,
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
                poll: timed(msg.poll),
                messages: [...(msg.history || []), ...(msg.markers || []).map(markerLine)].sort((a, b) =>
                  a.sent < b.sent ? -1 : 1,
                ),
                viewers: msg.viewers ?? s.viewers,
                chatters: msg.chatters ?? s.chatters,
              }
            case 'msg':
              return { ...s, messages: [...s.messages, msg.message].slice(-MAX_MESSAGES) }
            case 'poll':
              return { ...s, poll: timed(msg.poll) }
            case 'marker':
              return { ...s, messages: withMarker(s.messages, msg.marker) }
            case 'unmarked':
              return { ...s, messages: s.messages.filter((m) => m.id !== `mark-${msg.id}`) }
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
              // One after another of the same stream, saved in parts, carries on.
              const next = s.room?.live && msg.room?.part > 1
              const fresh =
                msg.room?.live && msg.room.broadcast_id && msg.room.broadcast_id !== s.room?.broadcast_id && !next
              return { ...s, room: msg.room, messages: fresh ? [] : s.messages, poll: fresh ? null : s.poll }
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

  const hidePoll = React.useCallback(() => setState((s) => ({ ...s, poll: null })), [])

  return { ...state, send, hidePoll, flash, setFlash, ticketError }
}

function Message({ m, me, onMod, showMenu, pinned }) {
  const [anchor, setAnchor] = React.useState(null)
  const [overName, name] = useHover()
  if (m.marker) return <MarkerLine marker={m.marker} />
  if (m.system) {
    return <Box sx={{ py: '6px', px: '16px', fontSize: 12.5, color: C.faint, textAlign: 'center' }}>{m.text}</Box>
  }
  const { color } = nameColors(m.name)
  const moderatable = canModerate(me, m)
  const item = (icon, text, action, danger) => (
    <MenuItem
      key={text}
      sx={menuItemSx(danger)}
      onClick={() => {
        setAnchor(null)
        onMod(action)
      }}
    >
      {icon}
      {text}
    </MenuItem>
  )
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
        ...(forMe && { bgcolor: 'rgb(var(--fs-line) / 0.1)' }),
        '&:hover': { bgcolor: forMe ? 'rgb(var(--fs-line) / 0.14)' : 'rgb(var(--fs-line) / 0.05)' },
        '&:hover .msg-menu, & .msg-menu[aria-expanded="true"]': { opacity: 1 },
      }}
    >
      <Avatar name={m.name} src={m.avatar} sx={{ mt: '1px' }} play={overName} />
      <Box sx={{ minWidth: 0, flex: 1, fontSize: 14.5, lineHeight: 1.45, color: 'rgb(var(--fs-bright))', overflowWrap: 'anywhere' }}>
        {m.role !== 'user' && <RoleBadge role={m.role} />}
        <Box component="span" {...name} sx={{ fontWeight: 700, color, mr: '6px' }}>
          {m.name}
        </Box>
        <MessageText text={m.text} />
      </Box>
      {showMenu && me?.moderator && (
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
            slotProps={{ paper: { sx: { ...menuPaperSx, minWidth: 210 } } }}
          >
            {item(<PushPinOutlinedIcon />, pinned ? 'Unpin message' : 'Pin message', {
              action: pinned ? 'unpin' : 'pin',
              id: m.id,
            })}
            {moderatable && [
              item(<DeleteOutlineIcon />, 'Delete message', { action: 'delete', id: m.id }),
              <Divider key="rule" sx={ruleSx} />,
              <Box key="timeout" sx={menuHeadingSx}>
                TIME OUT {m.role === 'guest' ? '(BY IP)' : ''}
              </Box>,
              ...TIMEOUTS.map(([seconds, label]) =>
                item(<TimerOutlinedIcon />, label, { action: 'timeout', id: m.id, seconds }),
              ),
              <Divider key="rule2" sx={ruleSx} />,
              item(
                <BlockIcon />,
                `Ban ${m.name}${m.role === 'guest' ? ' (by IP)' : ''}`,
                { action: 'ban', id: m.id },
                true,
              ),
            ]}
          </Menu>
        </>
      )}
    </Box>
  )
}

function Segmented({ value, options, onChange }) {
  return (
    <Box sx={{ display: 'flex', p: '3px', borderRadius: '9px', border: `1px solid ${C.border}`, bgcolor: 'rgb(var(--fs-panel))' }}>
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
            color: value === v ? 'rgb(var(--fs-text))' : C.muted,
            bgcolor: value === v ? 'rgb(var(--fs-raised-hover))' : 'transparent',
            border: `1px solid ${value === v ? 'rgb(var(--fs-button-hover))' : 'transparent'}`,
          }}
        >
          {label}
        </ButtonBase>
      ))}
    </Box>
  )
}

/** The moderator's menu in the chat's header. Everything but the list of who is muted
 * needs a stream that is on. */
function ModMenu({ room, onMod, onPoll, onMark, pollOn }) {
  const [anchor, setAnchor] = React.useState(null)
  const [slowOpen, setSlowOpen] = React.useState(false)
  const [restrictionsOpen, setRestrictionsOpen] = React.useState(false)
  const live = Boolean(room?.live)
  const close = () => {
    setAnchor(null)
    setSlowOpen(false)
  }
  const hint = (text) => (
    <Box component="span" sx={{ ml: 'auto', pl: '18px', color: C.muted, fontSize: 12.5 }}>
      {text}
    </Box>
  )
  // `stay`: a switch, which keeps the menu open.
  const item = (icon, text, onClick, { danger, off, stay, note, ...props } = {}) => (
    <MenuItem
      sx={menuItemSx(danger)}
      disabled={off}
      onClick={() => {
        if (!stay) close()
        onClick()
      }}
      {...props}
    >
      {icon}
      {text}
      {note && hint(note)}
    </MenuItem>
  )
  const toggle = (icon, text, key) =>
    item(icon, text, () => onMod({ action: 'set', [key]: !room[key] }), {
      off: !live,
      stay: true,
      note: room?.[key] ? 'On' : 'Off',
      role: 'menuitemcheckbox',
      'aria-checked': Boolean(room?.[key]),
    })
  return (
    <>
      <Tooltip title="Moderation">
        <IconButton
          size="small"
          aria-label="Moderation"
          aria-haspopup="menu"
          onClick={(e) => setAnchor(e.currentTarget)}
          sx={{ color: anchor ? 'rgb(var(--fs-text))' : C.muted }}
        >
          <MoreVertIcon sx={{ fontSize: 20 }} />
        </IconButton>
      </Tooltip>
      <Menu
        open={Boolean(anchor)}
        anchorEl={anchor}
        onClose={close}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        slotProps={{ paper: { sx: { ...menuPaperSx, minWidth: 0, width: 240 } } }}
      >
        {featureOn('live_polls') &&
          item(<PollOutlinedIcon />, 'New poll', onPoll, { off: !live || pollOn, note: live && pollOn && 'One is on' })}
        {item(<FlagOutlinedIcon />, 'Mark this moment', onMark, { off: !live })}
        <Divider sx={ruleSx} />
        {item(<TimerOutlinedIcon />, 'Slow mode', () => setSlowOpen((o) => !o), {
          off: !live,
          stay: true,
          note: SLOW_CHOICES.find(([v]) => v === (room?.slow_mode || 0))?.[1],
          'aria-expanded': slowOpen,
        })}
        {slowOpen && live && (
          <Box sx={{ px: '6px', pt: '4px', pb: '8px' }}>
            <Segmented
              value={room.slow_mode || 0}
              options={SLOW_CHOICES}
              onChange={(v) => onMod({ action: 'set', slow_mode: v })}
            />
            <Box sx={{ fontSize: 12, color: C.faint, mt: '6px', px: '4px' }}>Moderators aren’t held to it.</Box>
          </Box>
        )}
        {toggle(<EmojiEmotionsOutlinedIcon />, 'Emotes only', 'emoji_only')}
        {toggle(<PersonOutlineIcon />, 'Guests can chat', 'guests_can_chat')}
        <Divider sx={ruleSx} />
        {item(<BlockIcon />, 'Muted and banned', () => setRestrictionsOpen(true))}
        {item(
          <ClearAllIcon />,
          'Clear chat',
          () => window.confirm('Clear every message in the chat for everyone?') && onMod({ action: 'clear' }),
          { danger: true, off: !live },
        )}
      </Menu>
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
  const signIn = !adminsOnly()
  return (
    <Box
      component="form"
      onSubmit={(e) => {
        e.preventDefault()
        if (name.trim()) onPick(name.trim())
      }}
      sx={{ display: 'flex', flexDirection: 'column', gap: '8px' }}
    >
      <Box sx={{ fontSize: 13, color: C.muted }}>Pick a name to chat{signIn ? ', or sign in' : ''}.</Box>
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
            border: `1px solid ${error ? 'var(--fs-bad, #FF6373)' : C.border}`,
            bgcolor: 'rgb(var(--fs-card))',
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
      {signIn && (
        <ButtonBase
          onClick={() => navigate(`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`)}
          sx={{ alignSelf: 'flex-start', fontSize: 13, color: C.link, fontWeight: 600 }}
        >
          Sign in instead
        </ButtonBase>
      )}
    </Box>
  )
}

function Composer({ chat, onNickname, streamerName }) {
  const [text, setText] = React.useState('')
  const [emojiAnchor, setEmojiAnchor] = React.useState(null)
  const inputRef = React.useRef(null)
  // What was sent last, put back when the server blocks a word in it.
  const sentRef = React.useRef('')
  const [blocked, setBlocked] = React.useState(null)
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
    if (chat.flash?.code === 'blocked') {
      setText((t) => t || sentRef.current)
      setBlocked(chat.flash.text)
      setLastSent(0)
    }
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
        {adminsOnly() ? 'Visitors can’t chat right now.' : 'Only signed-in viewers can chat right now.'}
      </Box>
    )
  }

  const submit = (e) => {
    e?.preventDefault()
    const value = text.trim()
    if (!value || slowLeft) return
    if (chat.send({ type: 'send', text: value })) {
      sentRef.current = value
      setBlocked(null)
      setText('')
      setLastSent(Date.now())
    }
  }
  const insert = (code) => {
    setText((t) => `${t}${t && !/\s$/.test(t) ? ' ' : ''}${code} `.slice(0, 300))
    inputRef.current?.focus()
  }
  const placeholder = room.emoji_only && !you?.moderator ? 'Emotes and emoji only' : 'Say something…'
  const command = you?.moderator && /^\/(m(a(r(k(er?)?)?)?)?)?$|^\/marker\s/i.test(text)
  return (
    <Box component="form" onSubmit={submit}>
      {command && <CommandHint />}
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: '2px',
          pl: '12px',
          pr: '4px',
          height: 44,
          borderRadius: '10px',
          border: `1px solid ${blocked ? 'var(--fs-bad, #FF7A86)' : C.border}`,
          bgcolor: 'rgb(var(--fs-card))',
          '&:focus-within': { borderColor: blocked ? '#FF7A86' : 'rgb(var(--fs-accent))' },
        }}
      >
        <InputBase
          value={text}
          inputRef={inputRef}
          onChange={(e) => {
            setBlocked(null)
            setText(e.target.value.slice(0, 300))
          }}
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
          sx={{ color: emojiAnchor ? 'rgb(var(--fs-text))' : C.muted }}
        >
          <EmojiEmotionsOutlinedIcon sx={{ fontSize: 20 }} />
        </IconButton>
        {touch && (
          <IconButton
            type="submit"
            size="small"
            aria-label="Send"
            disabled={!text.trim() || slowLeft > 0}
            sx={{ color: 'rgb(var(--fs-link))', '&.Mui-disabled': { color: C.faint } }}
          >
            <SendRoundedIcon sx={{ fontSize: 20 }} />
          </IconButton>
        )}
      </Box>
      {blocked && (
        <Box
          role="alert"
          sx={{
            display: 'flex',
            gap: '6px',
            mt: '8px',
            fontSize: 12.5,
            lineHeight: 1.45,
            color: C.danger,
            '& svg': { fontSize: 16, mt: '1px' },
          }}
        >
          <ErrorOutlineIcon />
          {blocked}
        </Box>
      )}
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
  // What stands above or below the list takes room from it as it comes and goes.
  React.useEffect(() => {
    const el = listRef.current
    if (!el) return undefined
    const keep = new ResizeObserver(() => {
      if (stick.current) el.scrollTop = el.scrollHeight
    })
    keep.observe(el)
    return () => keep.disconnect()
  }, [])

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
  const [writingPoll, setWritingPoll] = React.useState(false)
  const poll = chat.poll
  const pollOn = Boolean(poll && !poll.ended)
  React.useEffect(() => {
    if (pollOn) setWritingPoll(false)
  }, [pollOn])
  // A result makes room for the chat again after a while.
  const { hidePoll } = chat
  const pollEnded = poll?.ended ? poll.id : null
  React.useEffect(() => {
    if (!pollEnded) return undefined
    const t = setTimeout(hidePoll, SHOW_RESULT_MS)
    return () => clearTimeout(t)
  }, [pollEnded, hidePoll])
  // The pinned message: whole at first, one line while a poll is above the chat too,
  // and as the viewer leaves it after that.
  const pinned = chat.room?.pinned
  const [pinSmall, setPinSmall] = React.useState(null)
  React.useEffect(() => setPinSmall(null), [pinned?.id, Boolean(poll)]) // eslint-disable-line react-hooks/exhaustive-deps
  const isLive = chat.room ? chat.room.live : live
  const me = chat.you

  return (
    <Box
      component="aside"
      aria-label="Live chat"
      sx={{ position: 'relative', display: 'flex', flexDirection: 'column', bgcolor: C.panel, minHeight: 0, ...sx }}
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
        {me?.moderator && (
          <ModMenu
            room={chat.room}
            onMod={onMod}
            onPoll={() => setWritingPoll(true)}
            onMark={() => chat.send({ type: 'send', text: '/marker' })}
            pollOn={pollOn}
          />
        )}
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
      {writingPoll && isLive && (
        <PollForm
          error={chat.flash?.code === 'poll' ? chat.flash.text : null}
          onStart={(p) => onMod({ action: 'poll', ...p })}
          onClose={() => setWritingPoll(false)}
        />
      )}
      {isLive && pinned && (
        <Pinned
          pinned={pinned}
          small={pinSmall ?? Boolean(poll)}
          onSmall={setPinSmall}
          onUnpin={me?.moderator ? () => onMod({ action: 'unpin' }) : undefined}
        />
      )}
      {isLive && poll && (
        <Poll
          poll={poll}
          onVote={(choice) => choice !== poll.mine && chat.send({ type: 'vote', poll: poll.id, choice })}
          onEnd={me?.moderator ? () => onMod({ action: 'end_poll' }) : undefined}
          onHide={hidePoll}
        />
      )}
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
          <Message key={m.id} m={m} me={me} onMod={onMod} showMenu={isLive} pinned={pinned?.id === m.id} />
        ))}
        {!chat.connected && (
          <Box sx={{ textAlign: 'center', fontSize: 12.5, color: C.faint, py: '8px' }}>Connecting to chat…</Box>
        )}
      </Box>
      {chat.flash && chat.flash.code !== 'blocked' && (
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
            color: 'var(--fs-warn, #FFE58A)',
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
