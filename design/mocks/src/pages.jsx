import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import IconButton from '@mui/material/IconButton'
import InputBase from '@mui/material/InputBase'
import MenuIcon from '@mui/icons-material/Menu'
import PersonIcon from '@mui/icons-material/Person'
import SettingsIcon from '@mui/icons-material/Settings'
import LogoutIcon from '@mui/icons-material/Logout'
import LoginIcon from '@mui/icons-material/Login'
import StorageIcon from '@mui/icons-material/Storage'
import GitHubIcon from '@mui/icons-material/GitHub'
import SmartDisplayOutlinedIcon from '@mui/icons-material/SmartDisplayOutlined'
import ImageOutlinedIcon from '@mui/icons-material/ImageOutlined'
import PeopleIcon from '@mui/icons-material/People'
import OpenInNewIcon from '@mui/icons-material/OpenInNew'
import VisibilityIcon from '@mui/icons-material/Visibility'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import CloseIcon from '@mui/icons-material/Close'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import MoreVertIcon from '@mui/icons-material/MoreVert'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import TimerOutlinedIcon from '@mui/icons-material/TimerOutlined'
import EmojiEmotionsOutlinedIcon from '@mui/icons-material/EmojiEmotionsOutlined'
import ChatBubbleOutlineIcon from '@mui/icons-material/ChatBubbleOutline'
import { SIDEBAR_PAGES } from '@app/common/sidebarPages'
import logo from '@app/assets/logo.png'
import { Avatar, LIVE_COLORS as C, PanelButton, RoleBadge, clock, nameColors, stamp } from '@app/components/live/liveUi'
import { scene } from './scene'

export const NOVA = { username: 'nova', name: 'Nova' }

/** The app around a page: the minimized sidebar, or on a phone the bar with the menu button. */
export function Shell({ page, phone, signedOut, topBar = true, trash, title, children }) {
  if (phone)
    return (
      <Box sx={{ height: '100%', overflowY: 'auto', overflowX: 'hidden', bgcolor: C.page, position: 'relative' }}>
        {topBar && (
          <Box sx={{ position: 'sticky', top: 0, zIndex: 20, height: 56, px: '4px', display: 'flex', alignItems: 'center', bgcolor: '#0A1929' }}>
            <IconButton aria-label="open drawer" sx={{ color: '#fff' }}>
              <MenuIcon />
            </IconButton>
          </Box>
        )}
        {children}
      </Box>
    )
  const item = (key, icon, on, dot) => (
    <Box
      key={key}
      sx={{
        width: 40,
        height: 42,
        mb: '4px',
        display: 'grid',
        placeItems: 'center',
        borderRadius: '8px',
        color: on ? '#fff' : '#CDD2D7',
        position: 'relative',
        '& svg': { fontSize: 21 },
        ...(on && { backgroundImage: 'linear-gradient(140deg, #BC00E6DF, #FF3729D9)' }),
      }}
    >
      {icon}
      {dot && <Box sx={{ position: 'absolute', top: 6, right: 4, width: 8, height: 8, borderRadius: '50%', bgcolor: '#FF3B4E', boxShadow: '0 0 0 2px #0A1929' }} />}
    </Box>
  )
  const tile = (icon, color) => (
    <Box sx={{ width: 40, height: 40, mb: '8px', display: 'grid', placeItems: 'center', borderRadius: '8px', border: '1px solid rgba(194, 224, 255, 0.18)', color, '& svg': { fontSize: 18 } }}>{icon}</Box>
  )
  const line = { width: '100%', height: '1px', bgcolor: 'rgba(194, 224, 255, 0.08)', flexShrink: 0 }
  return (
    <Box sx={{ display: 'flex', height: '100%' }}>
      <Box component="nav" sx={{ width: 57, flexShrink: 0, bgcolor: '#0A1929', borderRight: '1px solid rgba(194, 224, 255, 0.08)', display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
        <Box sx={{ height: 64, display: 'grid', placeItems: 'center', flexShrink: 0 }}>
          <Box component="img" src={logo} alt="" sx={{ height: 42 }} />
        </Box>
        <Box sx={line} />
        <Box sx={{ pt: '8px' }}>{SIDEBAR_PAGES.map(({ key, Icon }) => item(key, <Icon />, key === page, key === 'live'))}</Box>
        <Box sx={line} />
        {!signedOut && (
          <>
            <Box sx={{ pt: '8px' }}>
              {item('me', <PersonIcon />)}
              {item('set', <SettingsIcon />, page === 'set')}
              {trash && item('trash', <DeleteOutlineIcon />, page === 'trash')}
            </Box>
            <Box sx={line} />
            <Box sx={{ pt: '8px' }}>
              {tile(<SmartDisplayOutlinedIcon />, '#fff')}
              {tile(<ImageOutlinedIcon />, '#fff')}
            </Box>
          </>
        )}
        <Box sx={{ flex: 1 }} />
        <Box sx={line} />
        <Box sx={{ pt: '8px' }}>
          {signedOut ? tile(<LoginIcon />, 'rgba(38, 132, 255, 0.7)') : tile(<LogoutIcon />, 'rgba(255, 100, 100, 0.6)')}
          {!signedOut && tile(<StorageIcon />, '#8A9BAD')}
          {tile(<GitHubIcon />, '#8A9BAD')}
        </Box>
      </Box>
      <Box sx={{ flex: 1, minWidth: 0, position: 'relative', overflow: 'hidden', bgcolor: C.page }}>{children}</Box>
    </Box>
  )
}

export const LINES = [
  ['kestrel', 'that rotate was so clean'],
  ['mika', 'two left, both weak'],
  ['Juno', 'he has no idea you are up there', 'mod'],
  ['pixelpat', 'gate fight gate fight'],
  ['bramble', 'first time catching this live, hi all'],
  ['Nova', 'hi bramble! last ring, hold on', 'host'],
  ['kestrel', 'NO WAY'],
  ['oriel', 'how did you hear that'],
  ['mika', 'clip that!!'],
  ['Juno', 'someone clip it please', 'mod'],
  ['pixelpat', '1v3 with no armor'],
  ['tamsin', 'that grenade was a prayer and it landed'],
  ['kestrel', 'gg gg gg'],
  ['Nova', 'my hands are actually shaking', 'host'],
]

export function Chat({ replay, at = 6130, signedOut, lines = LINES, top, bottom, over, mod, notice, menuAt, menu, phone, sx }) {
  return (
    <Box component="aside" sx={{ display: 'flex', flexDirection: 'column', bgcolor: C.panel, position: 'relative', minHeight: 0, ...sx }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px', height: 56, flexShrink: 0, px: '16px', borderBottom: `1px solid ${C.rowBorder}`, color: '#fff' }}>
        <Box sx={{ fontWeight: 700, fontSize: 16, flex: 1 }}>{replay ? 'Chat replay' : 'Live chat'}</Box>
        {replay ? (
          <>
            <Box sx={{ px: '9px', py: '2px', borderRadius: '999px', border: `1px solid ${C.border}`, fontSize: 11.5, fontWeight: 600, color: C.muted }}>1,284 messages</Box>
            <VisibilityOffIcon sx={{ fontSize: 19, color: C.muted }} />
            {phone && <CloseIcon sx={{ fontSize: 21, color: C.muted, ml: '6px' }} />}
          </>
        ) : (
          <>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: '6px', color: C.muted, fontSize: 14 }}>
              <PeopleIcon sx={{ fontSize: 18 }} /> 38
            </Box>
            {mod && <MoreVertIcon sx={{ fontSize: 20, color: C.muted, ml: '4px' }} />}
            {phone ? <CloseIcon sx={{ fontSize: 21, color: C.muted, ml: '6px' }} /> : <OpenInNewIcon sx={{ fontSize: 19, color: C.muted, ml: '6px' }} />}
          </>
        )}
      </Box>
      {top}
      {replay && (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px', px: '16px', py: '10px', fontSize: 12.5, color: C.muted, bgcolor: 'rgba(194, 224, 255, 0.03)', borderBottom: `1px solid ${C.rowBorder}` }}>
          <TimerOutlinedIcon sx={{ fontSize: 16 }} /> In step with the video. Click a time to jump there.
        </Box>
      )}
      <Box sx={{ flex: 1, minHeight: 0, overflow: 'hidden', display: 'flex', flexDirection: 'column', justifyContent: 'flex-end', py: '8px' }}>
        {lines.map((line, i) => {
          if (React.isValidElement(line)) return <React.Fragment key={i}>{line}</React.Fragment>
          const [name, text, role] = line
          return (
          <Box key={i} sx={{ position: 'relative', flexShrink: 0, display: 'flex', gap: '8px', px: '12px', py: '5px', alignItems: 'flex-start', bgcolor: i === menuAt ? 'rgba(255,255,255,0.05)' : 'transparent' }}>
            {replay && <Box sx={{ flexShrink: 0, fontSize: 12.5, color: C.link, fontVariantNumeric: 'tabular-nums', mt: '3px' }}>{clock(at - (lines.length - i) * 4)}</Box>}
            <Avatar name={name} sx={{ mt: '1px' }} />
            <Box sx={{ minWidth: 0, flex: 1, fontSize: 14.5, lineHeight: 1.45, color: '#E7EBF0' }}>
              {role && <RoleBadge role={role} />}
              <Box component="span" sx={{ fontWeight: 700, color: nameColors(name).color, mr: '6px' }}>
                {name}
              </Box>
              {text}
            </Box>
            {i === menuAt && <MoreVertIcon sx={{ fontSize: 18, color: '#fff', mt: '2px' }} />}
            {i === menuAt && menu}
          </Box>
          )
        })}
      </Box>
      {notice}
      {bottom ?? (
      <Box sx={{ p: '14px 16px', borderTop: `1px solid ${C.rowBorder}`, textAlign: replay ? 'center' : 'left', color: '#fff' }}>
        {replay ? (
          <>
            <Box sx={{ fontWeight: 700, fontSize: 14 }}>Chat is read-only on a past stream</Box>
            <Box sx={{ fontSize: 12.5, color: C.muted, mt: '2px' }}>Messages a moderator deleted during the stream stay deleted here.</Box>
          </>
        ) : signedOut ? (
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            <Box sx={{ fontSize: 13, color: C.muted }}>Pick a name to chat, or sign in.</Box>
            <Box sx={{ display: 'flex', gap: '8px' }}>
              <InputBase placeholder="Your name" sx={{ flex: 1, height: 40, px: '12px', borderRadius: '9px', border: `1px solid ${C.border}`, bgcolor: '#0A1929', fontSize: 14 }} />
              <ButtonBase sx={{ px: '14px', borderRadius: '9px', bgcolor: C.primary, fontWeight: 700, fontSize: 14 }}>Chat</ButtonBase>
            </Box>
            <Box sx={{ fontSize: 13, color: C.link, fontWeight: 600 }}>Sign in instead</Box>
          </Box>
        ) : (
          <Box sx={{ display: 'flex', alignItems: 'center', pl: '12px', pr: '8px', height: 44, borderRadius: '10px', border: `1px solid ${C.border}`, bgcolor: '#0A1929' }}>
            <InputBase placeholder="Say something…" sx={{ flex: 1, fontSize: 14.5 }} />
            <EmojiEmotionsOutlinedIcon sx={{ fontSize: 20, color: C.muted }} />
          </Box>
        )}
      </Box>
      )}
      {over}
    </Box>
  )
}

export function LinkField({ url, time }) {
  const btn = { color: C.muted, '&:hover': { color: '#fff' } }
  return (
    <Box sx={{ display: 'flex', gap: '10px' }}>
      <Box sx={{ flex: 1, minWidth: 0, height: 42, display: 'flex', alignItems: 'center', gap: '6px', pl: '14px', pr: '8px', borderRadius: '8px', border: `1px solid ${C.border}`, bgcolor: 'rgba(255,255,255,0.02)' }}>
        <Box sx={{ flex: 1, minWidth: 0, fontFamily: 'Consolas, Menlo, Monaco, monospace', fontSize: 12.5, color: '#CDD2D7', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{url}</Box>
        <IconButton size="small" aria-label="Copy link" sx={btn}>
          <ContentCopyIcon sx={{ fontSize: 17 }} />
        </IconButton>
      </Box>
      {time && (
        <ButtonBase aria-label="Copy link at this time" sx={{ width: 42, height: 42, borderRadius: '8px', border: `1px solid ${C.border}`, ...btn }}>
          <TimerOutlinedIcon sx={{ fontSize: 19 }} />
        </ButtonBase>
      )}
    </Box>
  )
}

const tagSx = { position: 'absolute', bottom: 8, display: 'inline-flex', alignItems: 'center', gap: '4px', height: 22, px: '6px', borderRadius: '5px', bgcolor: 'rgba(2, 13, 26, 0.85)', color: '#fff', fontSize: 12.5, fontWeight: 800 }

/** The past stream card of the live pages, with room for a clip's extra line. */
export function Card({ game, n, title, views, duration, date, person, menu, extra }) {
  return (
    <Box sx={{ position: 'relative', borderRadius: '10px', bgcolor: C.chat, border: `1px solid ${C.rowBorder}`, transition: 'transform .15s, box-shadow .15s', '&:hover': { transform: 'translateY(-2px)', boxShadow: '0 8px 24px rgba(0,0,0,0.35)' } }}>
      <Box sx={{ position: 'relative', aspectRatio: '16 / 9', bgcolor: '#0B2545', borderRadius: '9px 9px 0 0', overflow: 'hidden' }}>
        <Box component="img" src={scene(game, n)} alt="" sx={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }} />
        <Box sx={{ ...tagSx, left: 8 }}>
          {views}
          <VisibilityIcon sx={{ fontSize: 14 }} />
        </Box>
        <Box sx={{ ...tagSx, right: 8, fontFamily: 'monospace' }}>{duration >= 3600 ? stamp(duration) : stamp(duration).slice(3)}</Box>
      </Box>
      <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: '6px', p: '10px 6px 12px 12px', color: '#fff' }}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Box sx={{ fontWeight: 700, fontSize: 15, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{title}</Box>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px', mt: '4px', fontSize: 14, color: C.meta }}>
            <span>{date}</span>
            <Box sx={{ flex: 1 }} />
            <Box sx={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#fff', fontWeight: 500 }}>
              <Avatar name={person} size={18} />
              {person}
            </Box>
          </Box>
          {extra}
        </Box>
        <Box sx={{ position: 'relative' }}>
          <IconButton size="small" aria-label="More" sx={{ color: menu ? '#fff' : C.muted }}>
            <MoreVertIcon sx={{ fontSize: 18 }} />
          </IconButton>
          {menu}
        </Box>
      </Box>
    </Box>
  )
}

export const VODS = [
  { game: 'ember', n: 212, title: 'Ranked until I drop', views: 61, duration: 11160, date: 'Dec 19, 2026', person: 'Nova' },
  { game: 'drift', n: 5, title: 'Patch day first look', views: 73, duration: 7920, date: 'Dec 18, 2026', person: 'Nova' },
  { game: 'ember', n: 121, title: 'Sunday customs', views: 86, duration: 14400, date: 'Dec 17, 2026', person: 'Nova' },
]

export const Grid = ({ children }) => <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 2 }}>{children}</Box>

export const ChatButton = ({ replay }) => <PanelButton icon={<ChatBubbleOutlineIcon />}>{replay ? 'Chat replay' : 'Chat'}</PanelButton>
