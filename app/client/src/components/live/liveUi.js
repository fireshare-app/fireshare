import React from 'react'
import { useLocation } from 'react-router-dom'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import Tooltip from '@mui/material/Tooltip'
import VideocamRoundedIcon from '@mui/icons-material/VideocamRounded'
import BuildRoundedIcon from '@mui/icons-material/BuildRounded'
import ShieldRoundedIcon from '@mui/icons-material/ShieldRounded'
import PersonOutlineRoundedIcon from '@mui/icons-material/PersonOutlineRounded'
import { usePicture } from '../../common/movingPicture'

// Shared look of the live room, its replay and its chat: the colors the Watch
// page uses (info panel, past streams on the page), white accents, the
// sidebar's pink-to-red gradient only where the app already uses it.

export const LIVE_COLORS = {
  page: 'rgb(var(--fs-page))',
  panel: 'rgb(var(--fs-panel))',
  chat: 'rgb(var(--fs-card))',
  border: 'rgb(var(--fs-line) / 0.11)',
  rowBorder: 'rgb(var(--fs-line) / 0.08)',
  raised: 'rgb(var(--fs-raised))',
  muted: 'rgb(var(--fs-muted))',
  faint: 'rgb(var(--fs-faint))',
  meta: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))',
  link: 'rgb(var(--fs-link))',
  primary: 'rgb(var(--fs-primary))',
  red: '#E5243B',
  danger: 'var(--fs-bad, #FF99A2)',
}
const C = LIVE_COLORS

export const ROLE_BADGES = {
  host: { label: 'Streamer', Icon: VideocamRoundedIcon, bg: '#C2187A', color: '#fff', border: 'transparent' },
  admin: { label: 'Admin', Icon: BuildRoundedIcon, bg: '#C2187A', color: '#fff', border: 'transparent' },
  mod: {
    label: 'Moderator',
    Icon: ShieldRoundedIcon,
    bg: 'rgb(var(--fs-accent) / 0.16)',
    color: 'rgb(var(--fs-link))',
    border: 'rgb(var(--fs-link) / 0.45)',
  },
  guest: {
    label: 'Guest',
    Icon: PersonOutlineRoundedIcon,
    bg: 'rgb(var(--fs-muted) / 0.1)',
    color: 'rgb(var(--fs-muted))',
    border: 'rgb(var(--fs-muted) / 0.35)',
  },
}

// A colour per name, stable across sessions, from a palette that reads on navy.
const NAME_COLORS = [
  ['#4A2A9A', '#C9B6FF'],
  ['#1E4A7A', '#9CC8FF'],
  ['#7A3B1E', 'var(--fs-warn, #FFC79C)'],
  ['#1E6B5A', '#A6F0DF'],
  ['#5C3A5C', '#F0B8F0'],
  ['#3A4A5C', '#CDD2D7'],
  ['#6B5A1E', 'var(--fs-warn, #F5E19C)'],
  ['#2A5C8A', '#B8DCFF'],
]
export function nameColors(name) {
  let h = 0
  for (const ch of String(name || '')) h = (h * 31 + ch.codePointAt(0)) >>> 0
  const [bg, color] = NAME_COLORS[h % NAME_COLORS.length]
  return { bg, color }
}

/** A person's profile picture (`src`, when their account has one), else the coloured
 * circle with their initial. A picture that fails to load falls back to the circle. */
export function Avatar({ name, src, size = 22, sx, play }) {
  const { bg } = nameColors(name)
  const picture = usePicture(src, play)
  if (picture.src)
    return (
      <Box
        component="img"
        src={picture.src}
        alt=""
        aria-hidden
        onError={picture.onError}
        {...picture.hover}
        sx={{
          width: size,
          height: size,
          borderRadius: '50%',
          objectFit: 'cover',
          flexShrink: 0,
          bgcolor: bg,
          ...sx,
        }}
      />
    )
  return (
    <Box
      component="span"
      aria-hidden
      sx={{
        width: size,
        height: size,
        borderRadius: '50%',
        bgcolor: bg,
        color: 'rgb(var(--fs-text))',
        fontSize: Math.round(size * 0.48),
        fontWeight: 800,
        display: 'inline-flex',
        alignItems: 'center',
        justifyContent: 'center',
        flexShrink: 0,
        textTransform: 'uppercase',
        ...sx,
      }}
    >
      {String(name || '?')
        .trim()
        .charAt(0) || '?'}
    </Box>
  )
}

/** A role as a small icon (streamer, admin, moderator, guest), named by its
 * tooltip and to screen readers: icons rather than words keep chat lines short. */
export function RoleBadge({ role }) {
  const b = ROLE_BADGES[role]
  if (!b) return null
  const { Icon } = b
  return (
    <Tooltip title={b.label} disableInteractive placement="top">
      <Box
        component="span"
        role="img"
        aria-label={b.label}
        sx={{
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          width: 18,
          height: 18,
          mr: '5px',
          borderRadius: '4px',
          verticalAlign: '-3px',
          bgcolor: b.bg,
          color: b.color,
          border: `1px solid ${b.border}`,
          boxSizing: 'border-box',
        }}
      >
        <Icon sx={{ fontSize: 13 }} />
      </Box>
    </Tooltip>
  )
}

/** A small pill for a stream's state (LIVE, VOD), shown beside the title, never over
 * the video, where it could hide part of the stream. */
export function OverlayPill({ children, tone = 'dark', sx }) {
  return (
    <Box
      component="span"
      sx={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '6px',
        px: '8px',
        height: 24,
        borderRadius: '6px',
        fontSize: 12.5,
        fontWeight: 800,
        color: '#fff',
        bgcolor: tone === 'red' ? C.red : 'rgb(var(--fs-well) / 0.78)',
        letterSpacing: tone === 'red' ? '0.04em' : 0,
        ...sx,
      }}
    >
      {children}
    </Box>
  )
}

/** The `|` separated grey meta line under a title, as on the Watch page. */
export function MetaLine({ children }) {
  const items = React.Children.toArray(children).filter(Boolean)
  return (
    <Box sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: '8px', color: C.meta, fontSize: 14 }}>
      {items.map((child, i) => (
        <React.Fragment key={i}>
          {i > 0 && (
            <Box component="span" sx={{ color: 'rgb(var(--fs-text) / max(0.2, var(--fs-least, 0)))' }}>
              |
            </Box>
          )}
          {child}
        </React.Fragment>
      ))}
    </Box>
  )
}

/** A game name in the tinted pill the Watch page uses. */
/** The game a stream plays: its SteamGridDB icon when the game came from the picker
 * (`game`, the server's game_info), else a plain swatch. */
export function GamePill({ name, game }) {
  const [broken, setBroken] = React.useState(false)
  if (!name) return null
  const icon = !broken && game?.icon_url
  return (
    <Box
      component="span"
      sx={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '6px',
        px: '8px',
        py: '3px',
        borderRadius: '6px',
        border: '1px solid rgb(var(--fs-link) / 0.55)',
        bgcolor: 'rgba(30, 64, 175, 0.25)',
        color: 'rgb(var(--fs-text))',
        fontSize: 12.5,
        fontWeight: 500,
      }}
    >
      {icon ? (
        <Box
          component="img"
          src={game.icon_url}
          alt=""
          onError={() => setBroken(true)}
          sx={{ width: 16, height: 16, borderRadius: '3px', objectFit: 'cover' }}
        />
      ) : (
        <Box component="span" sx={{ width: 16, height: 16, borderRadius: '3px', bgcolor: '#1E40AF' }} />
      )}
      {name}
    </Box>
  )
}

/** Outlined dark button of the info panel (Stream settings, Edit details). */
export const PanelButton = React.forwardRef(function PanelButton({ children, icon, tone, sx, ...rest }, ref) {
  const danger = tone === 'danger'
  return (
    <ButtonBase
      ref={ref}
      {...rest}
      sx={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '8px',
        height: 36,
        px: '14px',
        borderRadius: '8px',
        border: `1px solid ${danger ? 'rgba(255, 99, 115, 0.55)' : 'rgb(var(--fs-line) / 0.22)'}`,
        color: danger ? C.danger : 'rgb(var(--fs-text))',
        fontSize: 14,
        fontWeight: 600,
        fontFamily: 'inherit',
        whiteSpace: 'nowrap',
        '&:hover': { bgcolor: danger ? 'rgba(255, 99, 115, 0.08)' : 'rgb(var(--fs-line) / 0.06)' },
        '&.Mui-disabled': { opacity: 0.5 },
        '& svg': { fontSize: 18 },
        ...sx,
      }}
    >
      {icon}
      {children}
    </ButtonBase>
  )
})

export const pad2 = (n) => String(Math.floor(n)).padStart(2, '0')

/** 1:24:03, or 4:05 under an hour. */
export function clock(seconds) {
  const s = Math.max(0, Math.floor(seconds || 0))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  return h ? `${h}:${pad2(m)}:${pad2(s % 60)}` : `${m}:${pad2(s % 60)}`
}

/** 02:41:09: the card's duration stamp. */
export function stamp(seconds) {
  const s = Math.max(0, Math.floor(seconds || 0))
  return `${pad2(s / 3600)}:${pad2((s % 3600) / 60)}:${pad2(s % 60)}`
}

/** A saved stream's title, with which part it is when a long stream was saved in several. */
export const vodTitle = (vod) => (vod.part ? `${vod.title} (part ${vod.part})` : vod.title)

export const parseIso = (value) => (value ? new Date(value) : null)

export function longDate(value) {
  const d = parseIso(value)
  return d ? d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' }) : ''
}

export function shortDay(value) {
  const d = parseIso(value)
  return d ? d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) : ''
}

export function ago(value) {
  const d = parseIso(value)
  if (!d) return ''
  const mins = Math.round((Date.now() - d.getTime()) / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins} min ago`
  const hours = Math.round(mins / 60)
  if (hours < 24) return `${hours} hour${hours === 1 ? '' : 's'} ago`
  const days = Math.round(hours / 24)
  return `${days} day${days === 1 ? '' : 's'} ago`
}

/** A room's address to share: /live/<username>, with the private link's token when there is one. */
export function roomUrl(room, token) {
  const path = room ? `/live/${encodeURIComponent(room)}` : '/live'
  return `${window.location.origin}${path}${token ? `?t=${encodeURIComponent(token)}` : ''}`
}

/** The in-app path of a room. */
export function roomPath(room, token) {
  return `/live/${encodeURIComponent(room)}${token ? `?t=${encodeURIComponent(token)}` : ''}`
}

export function vodUrl(id, token) {
  return `${window.location.origin}/live/vod/${id}${token ? `?t=${encodeURIComponent(token)}` : ''}`
}

/** A private room's token from the address (?t=). On a room's page it is kept for
 * this tab under that room's name, so the room still opens once the address has
 * lost it. A page that isn't a room's (a VOD's) takes the address's and nothing
 * else: a token kept from one room must never go out to another room's page, or
 * onto the links copied from it. */
export function useRoomToken(room) {
  const { search } = useLocation()
  return React.useMemo(() => readRoomToken(room, search), [room, search])
}

function readRoomToken(room, search) {
  const key = room ? `live_room_token:${String(room).toLowerCase()}` : null
  const fromUrl = new URLSearchParams(search).get('t')
  if (fromUrl) {
    if (key) sessionStorage.setItem(key, fromUrl)
    return fromUrl
  }
  return (key && sessionStorage.getItem(key)) || null
}

/** The token to put on a room's links, and its VODs': a private room's, and none
 * for a public one, whatever the address carried. `own` is the room's token as
 * the server gives it to its streamer and administrators, who get in without. */
export function linkToken(isPrivate, own, fromAddress) {
  return isPrivate ? own || fromAddress || null : null
}
