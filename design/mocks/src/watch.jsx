import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import SettingsRoundedIcon from '@mui/icons-material/Settings'
import IosShareIcon from '@mui/icons-material/IosShare'
import AddReactionOutlinedIcon from '@mui/icons-material/AddReactionOutlined'
import ChatBubbleOutlineIcon from '@mui/icons-material/ChatBubbleOutline'
import PlayArrowIcon from '@mui/icons-material/PlayArrow'
import SeekBar from '@app/components/live/SeekBar'
import { ControlBar, ControlButton, FullscreenButton, PlayButton, VolumeControl } from '@app/components/live/PlayerChrome'
import { Avatar, clock } from '@app/components/live/liveUi'
import { SETTINGS_COLORS as S, menuItemSx, menuPaperSx } from '@app/components/settings/SettingsUI'
import { Shell } from './pages'
import { GAMES, scene } from './scene'

export const noop = () => {}
export const URL_ = 'https://clips.example.com/w/3e9a71'

/** A menu drawn open. Items: [icon, label, {danger, on, hint, off}], '-' for a line, or a heading string. */
export const Pop = ({ items, sx, width }) => (
  <Box role="menu" sx={{ ...menuPaperSx, position: 'absolute', zIndex: 40, mt: 0, minWidth: 0, width: width || 'max-content', color: '#fff', textAlign: 'left', ...sx }}>
    {items.map((it, i) => {
      if (it === '-') return <Box key={i} sx={{ height: '1px', m: '5px 4px', bgcolor: 'rgba(194, 224, 255, 0.14)' }} />
      if (typeof it === 'string') return <Box key={i} sx={{ px: '10px', pt: '5px', pb: '3px', fontSize: 11.5, fontWeight: 700, letterSpacing: '0.06em', color: S.faint }}>{it}</Box>
      const [icon, label, o = {}] = it
      return (
        <ButtonBase key={i} role="menuitem" disabled={o.off} sx={{ ...menuItemSx(o.danger), width: '100%', justifyContent: 'flex-start', fontFamily: 'inherit', whiteSpace: 'nowrap', opacity: o.off ? 0.5 : 1, bgcolor: o.on ? 'rgba(194, 224, 255, 0.12)' : 'transparent', '&:hover': { bgcolor: 'rgba(194, 224, 255, 0.12)' } }}>
          {icon}
          {label}
          {o.hint && <Box component="span" sx={{ ml: 'auto', pl: '18px', color: S.muted, fontSize: 12.5 }}>{o.hint}</Box>}
        </ButtonBase>
      )
    })}
  </Box>
)

/** The library player: the same floating bar, with its settings button. */
export function Player({ phone, at = 15, duration = 36, img, playing, menu, over, fit, compact }) {
  const ref = React.useRef(null)
  const time = { fontSize: 13.5, fontWeight: 500, color: '#fff', fontVariantNumeric: 'tabular-nums' }
  return (
    <Box ref={ref} sx={{ position: 'relative', width: '100%', height: '100%', bgcolor: '#000', overflow: 'hidden', color: '#fff' }}>
      <Box component="img" src={img || scene('ember', 7)} alt="" sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: fit || 'cover' }} />
      {!playing && !menu && (
        <Box sx={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center' }}>
          <Box sx={{ width: phone || compact ? 48 : 60, height: phone || compact ? 48 : 60, borderRadius: '50%', bgcolor: '#fff', color: '#0A1929', display: 'grid', placeItems: 'center' }}><PlayArrowIcon sx={{ fontSize: 32 }} /></Box>
        </Box>
      )}
      <ControlBar>
        <PlayButton playing={playing} onToggle={noop} />
        <VolumeControl muted={false} volume={0.8} onMute={noop} onVolume={noop} />
        <Box sx={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: '10px', px: '8px' }}>
          <Box sx={time}>{clock(at)}</Box>
          <SeekBar value={at} duration={duration} buffered={duration * 0.8} sx={{ minWidth: 30 }} />
          {!phone && <Box sx={time}>-{clock(duration - at)}</Box>}
        </Box>
        <ControlButton label="Settings" sx={menu ? { bgcolor: 'rgba(255,255,255,0.10)' } : undefined}><SettingsRoundedIcon sx={{ fontSize: '20px !important' }} /></ControlButton>
        <FullscreenButton target={ref} />
      </ControlBar>
      {menu}
      {over}
    </Box>
  )
}

export const EMOJI = ['🔥', '😂', '😮', '👏', '❤️', '💀']
const pill = {
  height: 34, px: '11px', gap: '7px', borderRadius: '9px', fontFamily: 'inherit', fontSize: 13.5, fontWeight: 600, color: '#fff', whiteSpace: 'nowrap', flexShrink: 0,
  border: '1px solid #FFFFFF26', bgcolor: '#FFFFFF0D', '&:hover': { bgcolor: '#FFFFFF1A', borderColor: '#FFFFFF44' }, '& svg': { fontSize: 18 },
}

/** Reactions: one of each per person, and pressing yours again takes it back. */
export function Reactions({ start = { '🔥': [18, true], '😂': [6], '😮': [4] }, open: openAtFirst = false, disabled, small }) {
  const [got, setGot] = React.useState(start)
  const [open, setOpen] = React.useState(openAtFirst)
  const toggle = (e) => {
    setOpen(false)
    if (disabled) return
    setGot((g) => {
      const [n = 0, mine] = g[e] || []
      return { ...g, [e]: [n + (mine ? -1 : 1), !mine] }
    })
  }
  const size = small ? { height: 30, px: '9px', fontSize: 12.5 } : {}
  return (
    <Box role="group" aria-label="Reactions" sx={{ position: 'relative', display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
      {EMOJI.filter((e) => got[e]?.[0] > 0).map((e) => {
        const [n, mine] = got[e]
        return (
          <ButtonBase key={e} aria-pressed={Boolean(mine)} aria-label={`${e} ${n}`} onClick={() => toggle(e)} sx={{ ...pill, ...size, ...(mine && { borderColor: '#3399FF', bgcolor: 'rgba(51, 153, 255, 0.18)', '&:hover': { bgcolor: 'rgba(51, 153, 255, 0.28)' } }) }}>
            <Box component="span" sx={{ fontSize: small ? 14 : 16, lineHeight: 1 }}>{e}</Box>
            <Box component="span" sx={{ fontVariantNumeric: 'tabular-nums' }}>{n}</Box>
          </ButtonBase>
        )
      })}
      <Box sx={{ position: { xs: 'static', sm: 'relative' } }}>
        <ButtonBase aria-label="React" aria-expanded={open} onClick={() => setOpen(!open)} sx={{ ...pill, ...size, px: 0, width: small ? 30 : 34, color: open ? '#fff' : '#FFFFFFB3', bgcolor: open ? '#FFFFFF1F' : pill.bgcolor }}><AddReactionOutlinedIcon /></ButtonBase>
        {open && (
          <Box sx={{ ...menuPaperSx, position: 'absolute', zIndex: 30, bottom: 42, left: 0, mt: 0, minWidth: 0, display: 'flex', gap: '2px', p: '5px' }}>
            {EMOJI.map((e) => (
              <ButtonBase key={e} aria-label={`React with ${e}`} onClick={() => toggle(e)} sx={{ width: 40, height: 40, borderRadius: '8px', fontSize: 21, bgcolor: got[e]?.[1] ? 'rgba(51, 153, 255, 0.28)' : 'transparent', '&:hover': { bgcolor: 'rgba(194, 224, 255, 0.14)', transform: 'scale(1.12)' }, transition: 'transform .12s' }}>{e}</ButtonBase>
            ))}
          </Box>
        )}
      </Box>
    </Box>
  )
}

export const ShareButton = ({ on, short, sx }) => <ButtonBase aria-label="Share" sx={{ ...pill, ...(short ? { px: 0, width: 36 } : { px: '14px' }), ...(on && { bgcolor: '#FFFFFF1F' }), ...sx }}><IosShareIcon />{!short && 'Share'}</ButtonBase>

/** The Watch page: today's player and info panel, with the reaction row and Share where the link box was. */
export function WatchPage({ phone, player, reactions, comments = 6, below, signedOut, over }) {
  const meta = { fontSize: 14, color: '#FFFFFF55', whiteSpace: 'nowrap' }
  return (
    <Shell phone={phone} page={null} topBar={false} signedOut={signedOut}>
      <Box sx={{ height: '100%', overflowY: phone ? 'visible' : 'auto', color: '#fff' }}>
        <Box sx={{ height: phone ? 'auto' : 900, display: 'flex', flexDirection: 'column' }}>
          <Box sx={{ position: 'relative', bgcolor: '#000', ...(phone ? { aspectRatio: '16 / 9' } : { flex: 1, minHeight: 0 }) }}>{player || <Player phone={phone} />}</Box>
          <Box sx={{ flexShrink: 0, bgcolor: '#041223', borderTop: '1px solid #FFFFFF14', px: { xs: 2, sm: 3 }, py: 2, display: 'flex', flexDirection: 'column', gap: 1.5 }}>
            <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', alignItems: 'flex-start' }}>
              <Box sx={{ flex: 1, minWidth: { xs: '100%', sm: 200 } }}>
                <Box sx={{ fontWeight: 900, fontSize: { xs: 16, sm: 21 }, letterSpacing: '-0.03em', lineHeight: 1.3 }}>One grenade, three down</Box>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: { xs: 1, sm: 1.5 }, mt: '4px' }}>
                  <Box sx={meta}>214 views</Box>
                  <Box sx={meta}>|</Box>
                  <Box sx={meta}>Dec 21, 2026</Box>
                  <Box sx={meta}>|</Box>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: 13, fontWeight: 600 }}><Avatar name="mika" size={20} />mika</Box>
                </Box>
              </Box>
              <GameChip />
            </Box>
            <Box sx={{ height: '1px', bgcolor: '#FFFFFF14' }} />
            <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Box sx={{ flex: 1, minWidth: 0 }}>{reactions || <Reactions small={phone} />}</Box>
              {comments !== null && <ButtonBase sx={pill}><ChatBubbleOutlineIcon />{comments}{!phone && (comments === 1 ? ' comment' : ' comments')}</ButtonBase>}
              <ShareButton short={phone} />
            </Box>
          </Box>
        </Box>
        {below}
      </Box>
      {over}
    </Shell>
  )
}

export const GameChip = () => (
  <Box sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75, bgcolor: 'rgba(255,138,60,0.15)', border: '1px solid rgba(255,138,60,0.5)', borderRadius: '8px', px: 1, py: 0.35, fontSize: 12, alignSelf: 'flex-start' }}>
    <Box component="img" src={GAMES.ember.icon_url} alt="" sx={{ width: 20, height: 20, borderRadius: '3px' }} />
    Emberfall
  </Box>
)
