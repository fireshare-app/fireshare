import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import IconButton from '@mui/material/IconButton'
import CircularProgress from '@mui/material/CircularProgress'
import Tabs from '@mui/material/Tabs'
import Tab from '@mui/material/Tab'
import ContentCutIcon from '@mui/icons-material/ContentCut'
import CheckIcon from '@mui/icons-material/Check'
import CloseIcon from '@mui/icons-material/Close'
import PlayArrowIcon from '@mui/icons-material/PlayArrow'
import VolumeUpIcon from '@mui/icons-material/VolumeUp'
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline'
import ChevronRightIcon from '@mui/icons-material/ChevronRight'
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft'
import LockIcon from '@mui/icons-material/Lock'
import SensorsIcon from '@mui/icons-material/Sensors'
import EditIcon from '@mui/icons-material/Edit'
import DeleteIcon from '@mui/icons-material/Delete'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import LinkIcon from '@mui/icons-material/Link'
import MovieOutlinedIcon from '@mui/icons-material/MovieOutlined'
import AccessTimeIcon from '@mui/icons-material/AccessTime'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import StreamHeader from '@app/components/live/StreamHeader'
import SeekBar from '@app/components/live/SeekBar'
import { ControlBar, ControlButton, FullscreenButton, PlayButton, TheaterButton, VolumeControl } from '@app/components/live/PlayerChrome'
import { Avatar, LIVE_COLORS as C, OverlayPill, clock } from '@app/components/live/liveUi'
import { ChipToggle, Field, SButton, Segmented, SettingRow, SettingsCard, SwitchRow, TextInput, menuItemSx, menuPaperSx } from '@app/components/settings/SettingsUI'
import { dialogPaperSx } from '@app/common/modalStyles'
import { Card, Chat, ChatButton, Grid, LinkField, NOVA, Shell, VODS } from './pages'
import { GAMES, scene, wave } from './scene'

export const noop = () => {}
export const VOD_AT = 6130

// ── The button ──

/** Beside the player's other controls: an icon and a word, so it is found the first time. */
export function ClipButton({ phone, hover, active }) {
  return (
    <Box sx={{ position: 'relative' }}>
      <ButtonBase
        aria-label="Clip (c)"
        sx={{
          height: 34,
          px: phone ? 0 : '10px',
          width: phone ? 34 : 'auto',
          gap: '7px',
          borderRadius: '8px',
          color: '#fff',
          fontFamily: 'inherit',
          fontSize: 13.5,
          fontWeight: 700,
          bgcolor: hover || active ? 'rgba(255,255,255,0.10)' : 'transparent',
          '&:hover': { bgcolor: 'rgba(255,255,255,0.10)' },
          '& svg': { fontSize: phone ? 20 : 18 },
        }}
      >
        <ContentCutIcon />
        {!phone && 'Clip'}
      </ButtonBase>
      {hover && (
        <Box sx={{ position: 'absolute', bottom: 46, left: '50%', transform: 'translateX(-50%)', px: '10px', height: 28, display: 'flex', alignItems: 'center', borderRadius: '6px', bgcolor: '#132F4C', border: '1px solid #265D97', color: '#fff', fontSize: 12.5, fontWeight: 600, whiteSpace: 'nowrap' }}>
          {hover}
        </Box>
      )}
    </Box>
  )
}

/** Signed out: the button is there, and says what it needs. */
function SignInCard({ phone }) {
  return (
    <Box sx={{ ...(phone ? { position: 'fixed', left: 12, right: 12, bottom: 12, zIndex: 30 } : { position: 'absolute', right: 0, bottom: 52, width: 268 }), p: '14px', borderRadius: '12px', bgcolor: '#132F4C', border: '1px solid #265D97', boxShadow: '0 18px 44px rgba(0, 0, 0, 0.55)', color: '#fff' }}>
      <Box sx={{ fontSize: 14, fontWeight: 700 }}>Sign in to clip this</Box>
      <Box sx={{ fontSize: 13, color: C.muted, mt: '4px', lineHeight: 1.5 }}>Clips are saved to your videos, so they need an account.</Box>
      <Box sx={{ display: 'flex', gap: '8px', mt: '12px' }}>
        <SButton variant="primary" size="sm">Sign in</SButton>
        <SButton variant="ghost" size="sm">Not now</SButton>
      </Box>
    </Box>
  )
}

export function LivePlayer({ phone, state, tools, over }) {
  const ref = React.useRef(null)
  const allowed = state !== 'noaccess'
  return (
    <Box ref={ref} sx={{ position: 'relative', aspectRatio: '16 / 9', width: '100%', bgcolor: '#000', overflow: 'hidden' }}>
      <Box component="img" src={scene('ember', 7)} alt="" sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' }} />
      <ControlBar>
        <PlayButton playing onToggle={noop} />
        <VolumeControl muted={false} volume={0.8} onMute={noop} onVolume={noop} />
        <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px', ml: '10px', color: '#fff', fontSize: 13, fontWeight: 800, letterSpacing: '0.04em' }}>
          <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: C.red }} /> LIVE
        </Box>
        <Box sx={{ flex: 1 }} />
        {tools?.before}
        {allowed && (
          <Box sx={{ position: 'relative' }}>
            <ClipButton phone={phone} hover={state === 'hover' && 'Clip the last 90 seconds (c)'} active={state === 'signedout'} />
            {state === 'signedout' && !phone && <SignInCard />}
          </Box>
        )}
        {tools?.after}
        {!phone && <TheaterButton onToggle={noop} />}
        <FullscreenButton target={ref} />
      </ControlBar>
      {over}
    </Box>
  )
}

const HEAT = wave(4, 120)
const Heat = ({ values = HEAT, height = 12 }) => (
  <Box sx={{ display: 'flex', alignItems: 'flex-end', gap: '1px', height }}>
    {values.map((v, i) => (
      <Box key={i} sx={{ flex: 1, height: `${Math.max(12, v * 100)}%`, bgcolor: v > 0.72 ? 'rgba(255,255,255,0.85)' : 'rgba(255,255,255,0.28)' }} />
    ))}
  </Box>
)

export function VodPlayer({ phone, state, marks }) {
  const ref = React.useRef(null)
  const time = { fontSize: 13.5, fontWeight: 500, color: '#fff', fontVariantNumeric: 'tabular-nums' }
  return (
    <Box ref={ref} sx={{ position: 'relative', aspectRatio: '16 / 9', width: '100%', bgcolor: '#000', overflow: 'hidden' }}>
      <Box component="img" src={scene('ember', 213)} alt="" sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' }} />
      <ControlBar sx={{ pt: phone ? 0 : '6px' }}>
        <PlayButton playing onToggle={noop} />
        <VolumeControl muted={false} volume={0.8} onMute={noop} onVolume={noop} />
        <Box sx={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: '10px', px: '8px' }}>
          <Box sx={time}>{clock(VOD_AT)}</Box>
          <Box sx={{ position: 'relative', flex: 1, minWidth: 30, display: 'flex' }}>
            <SeekBar value={VOD_AT} duration={11160} buffered={6500} heat={phone ? null : <Heat />} sx={phone ? { minWidth: 30 } : undefined} />
            {marks}
          </Box>
          {!phone && <Box sx={time}>-{clock(11160 - VOD_AT)}</Box>}
        </Box>
        <ClipButton phone={phone} hover={state === 'hover' && 'Clip around this moment (c)'} />
        {!phone && <TheaterButton onToggle={noop} />}
        <FullscreenButton target={ref} />
      </ControlBar>
    </Box>
  )
}

// ── The pages ──

export const LOWER = { bgcolor: C.page, px: { xs: 2, md: 3 }, py: 3, color: '#fff' }
export const Heading = ({ children, action }) => (
  <Box sx={{ display: 'flex', alignItems: 'center', mb: 2 }}>
    <Box sx={{ fontWeight: 700, fontSize: 17, flex: 1 }}>{children}</Box>
    {action}
  </Box>
)

export function RoomPage({ phone, state, player, lower, chat, sheet }) {
  const signedOut = state === 'signedout'
  const main = (
    <Box sx={{ color: '#fff' }}>
      {player ?? <LivePlayer phone={phone} state={state} />}
      <StreamHeader
        title="Climbing to Diamond with friends"
        streamer={NOVA}
        live
        facts={['38 watching', 'Live for 1:24:18']}
        gameName={GAMES.ember.name}
        game={GAMES.ember}
        gameLabel="Playing"
        actions={phone && <ChatButton />}
      >
        <LinkField url="https://clips.example.com/live/nova" />
      </StreamHeader>
      {lower ?? (
        <Box sx={LOWER}>
          <RoomTabs />
          <Grid>{VODS.map((v) => <Card key={v.title} {...v} />)}</Grid>
        </Box>
      )}
    </Box>
  )
  if (phone)
    return (
      <Shell page="live" phone signedOut={signedOut}>
        {main}
        {signedOut && <SignInCard phone />}
        {sheet}
      </Shell>
    )
  return (
    <Shell page="live" signedOut={signedOut}>
      <Box sx={{ display: 'flex', height: '100%' }}>
        <Box sx={{ flex: 1, minWidth: 0, overflowY: 'auto' }}>{main}</Box>
        <Chat signedOut={signedOut} {...chat} sx={{ width: 400, flexShrink: 0, borderLeft: `1px solid ${C.rowBorder}` }} />
      </Box>
    </Shell>
  )
}

export function VodPage({ phone, state, player, lower, chat }) {
  const main = (
    <Box sx={{ color: '#fff' }}>
      {player ?? <VodPlayer phone={phone} state={state} />}
      <StreamHeader
        title="Ranked until I drop"
        streamer={NOVA}
        badge={<OverlayPill sx={{ bgcolor: '#132F4C' }}>VOD</OverlayPill>}
        facts={['61 views', 'Dec 19, 2026', '3:06:00']}
        gameName={GAMES.ember.name}
        game={GAMES.ember}
        gameLabel="Streamed"
        actions={phone && <ChatButton replay />}
      >
        <LinkField url="https://clips.example.com/live/vod/8f41c2" time />
      </StreamHeader>
      <Box sx={LOWER}>
        {lower}
        <Heading action={<Box sx={{ color: C.link, fontSize: 13.5, fontWeight: 600 }}>Go to the room</Box>}>More from Nova’s room</Heading>
        <Grid>{VODS.slice(1).map((v) => <Card key={v.title} {...v} />)}</Grid>
      </Box>
    </Box>
  )
  if (phone) return <Shell page="live" phone>{main}</Shell>
  return (
    <Shell page="live">
      <Box sx={{ display: 'flex', height: '100%' }}>
        <Box sx={{ flex: 1, minWidth: 0, overflowY: 'auto' }}>{main}</Box>
        <Chat replay {...chat} sx={{ width: 400, flexShrink: 0, borderLeft: `1px solid ${C.rowBorder}` }} />
      </Box>
    </Shell>
  )
}

// ── The dialog ──

/** Over the page, or the whole screen on a phone, as the live pages' other dialogs are. */
export function Overlay({ phone, width, label, children }) {
  return (
    <Box sx={{ position: 'fixed', inset: 0, zIndex: 1300, display: 'grid', placeItems: phone ? 'stretch' : 'center', bgcolor: 'rgba(0, 0, 0, 0.62)' }}>
      <Box
        role="dialog"
        aria-label={label}
        sx={{ ...dialogPaperSx, color: '#fff', width: phone ? '100%' : width, maxHeight: '100%', display: 'flex', flexDirection: 'column', overflow: 'hidden', ...(phone && { border: 0, borderRadius: 0, height: '100%' }) }}
      >
        {children}
      </Box>
    </Box>
  )
}

export const DialogHead = ({ title, sub, phone }) => (
  <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1.5, p: phone ? '14px 8px 12px 16px' : '20px 16px 16px 24px', flexShrink: 0 }}>
    <Box sx={{ flex: 1, minWidth: 0 }}>
      <Box component="h2" sx={{ m: 0, fontSize: phone ? 18 : 20, fontWeight: 800, letterSpacing: '-0.02em', lineHeight: 1.3 }}>{title}</Box>
      <Box sx={{ fontSize: 13, color: C.muted, mt: '3px' }}>{sub}</Box>
    </Box>
    <IconButton aria-label="Close" sx={{ color: C.muted }}>
      <CloseIcon sx={{ fontSize: 20 }} />
    </IconButton>
  </Box>
)

const MIN = 5
const MAX = 180

/** The filmstrip with two handles. Drag a handle to trim, or the middle to slide the range. */
function TrimBar({ span, base, range, onRange, playhead, busy, vod, phone, empty }) {
  const ref = React.useRef(null)
  const [a, b] = range
  const pct = (t) => `${(t / span) * 100}%`
  const drag = (part) => (e) => {
    if (busy) return
    e.preventDefault()
    e.currentTarget.setPointerCapture(e.pointerId)
    const box = ref.current.getBoundingClientRect()
    const x0 = e.clientX
    const el = e.currentTarget
    const move = (ev) => {
      const d = ((ev.clientX - x0) / box.width) * span
      if (part === 'in') onRange([Math.min(Math.max(0, a + d, b - MAX), b - MIN), b])
      else if (part === 'out') onRange([a, Math.max(Math.min(span, b + d, a + MAX), a + MIN)])
      else {
        const k = Math.min(Math.max(d, -a), span - b)
        onRange([a + k, b + k])
      }
    }
    const up = () => {
      el.removeEventListener('pointermove', move)
      el.removeEventListener('pointerup', up)
    }
    el.addEventListener('pointermove', move)
    el.addEventListener('pointerup', up)
  }
  const frames = phone ? 7 : 12
  const handle = (side) => (
    <Box
      role="slider"
      tabIndex={0}
      aria-label={side === 'in' ? 'Start of the clip' : 'End of the clip'}
      aria-valuenow={Math.round(side === 'in' ? a : b)}
      onPointerDown={drag(side)}
      sx={{
        position: 'absolute',
        top: 0,
        bottom: 0,
        [side === 'in' ? 'left' : 'right']: -7,
        width: 14,
        cursor: 'ew-resize',
        touchAction: 'none',
        bgcolor: '#fff',
        borderRadius: side === 'in' ? '6px 0 0 6px' : '0 6px 6px 0',
        display: 'grid',
        placeItems: 'center',
        '&::after': { content: '""', width: 2, height: 18, borderRadius: 1, bgcolor: '#04122366' },
        '&:focus-visible': { outline: '2px solid #3399FF', outlineOffset: 2 },
      }}
    />
  )
  const edge = (label, Icon) => (
    <ButtonBase aria-label={label} sx={{ width: 28, height: 56, flexShrink: 0, borderRadius: '6px', color: C.muted, bgcolor: 'rgba(255,255,255,0.05)', '&:hover': { color: '#fff', bgcolor: 'rgba(255,255,255,0.1)' } }}>
      <Icon sx={{ fontSize: 20 }} />
    </ButtonBase>
  )
  return (
    <Box sx={{ opacity: busy ? 0.55 : 1 }}>
      <Box sx={{ mx: vod ? '43px' : '7px', mb: '4px' }} title="How busy chat was">
        <Heat values={wave(vod ? 8 : 6, phone ? 60 : 110)} height={14} />
      </Box>
      <Box sx={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
        {vod && edge('Earlier in the stream', ChevronLeftIcon)}
        <Box ref={ref} sx={{ position: 'relative', flex: 1, height: 56, mx: '7px', userSelect: 'none' }}>
          <Box sx={{ position: 'absolute', inset: 0, display: 'flex', borderRadius: '6px', overflow: 'hidden', bgcolor: '#0A1929' }}>
            {!empty && Array.from({ length: frames }, (_, i) => (
              <Box key={i} component="img" src={scene('ember', (vod ? 202 : 2) + i)} alt="" draggable={false} sx={{ flex: 1, minWidth: 0, height: '100%', objectFit: 'cover' }} />
            ))}
          </Box>
          <Box sx={{ position: 'absolute', inset: 0, right: 'auto', width: pct(a), bgcolor: 'rgba(2,13,26,0.74)', borderRadius: '6px 0 0 6px' }} />
          <Box sx={{ position: 'absolute', inset: 0, left: pct(b), bgcolor: 'rgba(2,13,26,0.74)', borderRadius: '0 6px 6px 0' }} />
          <Box onPointerDown={drag('move')} sx={{ position: 'absolute', top: 0, bottom: 0, left: pct(a), width: pct(b - a), cursor: 'grab', touchAction: 'none', boxShadow: 'inset 0 3px 0 #fff, inset 0 -3px 0 #fff', '&:active': { cursor: 'grabbing' } }}>
            <Box sx={{ position: 'absolute', top: 3, bottom: 3, left: `${playhead * 100}%`, width: 2, bgcolor: '#fff', boxShadow: '0 0 0 1px #00000066' }} />
            {handle('in')}
            {handle('out')}
          </Box>
        </Box>
        {vod && edge('Later in the stream', ChevronRightIcon)}
      </Box>
      <Box sx={{ position: 'relative', height: 18, mt: '6px', mx: vod ? '43px' : '7px', fontSize: 11.5, color: C.faint, fontVariantNumeric: 'tabular-nums' }}>
        <Box sx={{ position: 'absolute', left: 0 }}>{vod ? clock(base) : '90 seconds ago'}</Box>
        <Box sx={{ position: 'absolute', right: 0 }}>{vod ? clock(base + span) : 'When you pressed Clip'}</Box>
      </Box>
    </Box>
  )
}

const TimeField = ({ label, value, onStep, disabled }) => (
  <Box sx={{ flex: 1, minWidth: 0 }}>
    <Box sx={{ fontSize: 13, fontWeight: 600, color: '#E7EBF0', mb: '6px' }}>{label}</Box>
    <Box sx={{ display: 'flex', alignItems: 'center', height: 38, pl: '12px', pr: '3px', borderRadius: '9px', border: '1px solid rgba(255, 255, 255, 0.16)', bgcolor: 'rgba(255, 255, 255, 0.04)', opacity: disabled ? 0.6 : 1 }}>
      <Box sx={{ flex: 1, fontSize: 14, fontVariantNumeric: 'tabular-nums' }}>{value}</Box>
      {[-1, 1].map((d) => (
        <ButtonBase key={d} aria-label={`${label} one second ${d < 0 ? 'earlier' : 'later'}`} onClick={() => onStep(d)} disabled={disabled} sx={{ width: 30, height: 30, borderRadius: '7px', fontSize: 17, color: C.muted, '&:hover': { bgcolor: 'rgba(255,255,255,0.08)', color: '#fff' } }}>
          {d < 0 ? '−' : '+'}
        </ButtonBase>
      ))}
    </Box>
  </Box>
)

export const Banner = ({ children, action }) => (
  <Box role="alert" sx={{ display: 'flex', alignItems: 'flex-start', gap: '10px', p: '10px 12px', borderRadius: '10px', bgcolor: 'rgba(255, 122, 134, 0.09)', border: '1px solid rgba(255, 122, 134, 0.38)', fontSize: 13, lineHeight: 1.5, color: '#FFD0D4' }}>
    <ErrorOutlineIcon sx={{ fontSize: 19, color: C.danger, flexShrink: 0 }} />
    <Box sx={{ flex: 1 }}>
      {children}
      {action && <Box sx={{ mt: '8px' }}>{action}</Box>}
    </Box>
  </Box>
)

function ClipDialog({ mode, state, phone }) {
  const vod = mode === 'vod'
  // On a phone the strip covers two minutes, so the handles stay easy to grab, and widens for a longer clip.
  const [wide, setWide] = React.useState(!phone)
  const span = vod ? (wide ? 240 : 120) : 90
  const base = vod ? VOD_AT - (wide ? 150 : 90) : 0
  const [range, setRange] = React.useState(vod ? (phone ? [52, 96] : [112, 156]) : [48, 84])
  const [title, setTitle] = React.useState(state === 'untitled' ? '' : 'One grenade, three down')
  const locked = state === 'private'
  const [who, setWho] = React.useState(locked ? 'private' : 'public')
  const busy = state === 'saving'
  const failed = state === 'full' || state === 'failed'
  const capturing = state === 'capturing'
  const len = range[1] - range[0]
  const step = (i) => (d) =>
    setRange((r) => {
      const n = [...r]
      n[i] = Math.min(span, Math.max(0, n[i] + d))
      return n[1] - n[0] >= MIN && n[1] - n[0] <= MAX ? n : r
    })
  const preset = (s) => {
    const shift = vod && !wide && s > 90 ? 60 : 0
    if (shift) setWide(true)
    setRange((r) => (r[1] + shift - s >= 0 ? [r[1] + shift - s, r[1] + shift] : [0, s]))
  }
  const show = (t) => (vod ? clock(base + t) : `-${clock(90 - t)}`)

  const preview = (
    <Box sx={{ position: 'relative', aspectRatio: '16 / 9', borderRadius: phone ? 0 : '8px', overflow: 'hidden', bgcolor: '#000', flexShrink: 0 }}>
      {capturing ? (
        <Box sx={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', bgcolor: '#0A1929' }}>
          <Box sx={{ textAlign: 'center' }}>
            <CircularProgress size={26} sx={{ color: '#fff' }} />
            <Box sx={{ fontSize: 14, fontWeight: 600, mt: '12px' }}>Holding on to the last 90 seconds</Box>
            <Box sx={{ fontSize: 13, color: C.muted, mt: '2px' }}>You can name it while this finishes.</Box>
          </Box>
        </Box>
      ) : (
        <>
          <Box component="img" src={scene('ember', vod ? 213 : 7)} alt="" sx={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }} />
          <Box sx={{ position: 'absolute', inset: 'auto 0 0', height: 64, background: 'linear-gradient(transparent, rgba(0,0,0,0.6))' }} />
          <Box sx={{ position: 'absolute', left: 8, right: 8, bottom: 6, display: 'flex', alignItems: 'center', gap: '4px' }}>
            <ControlButton label="Play the clip"><PlayArrowIcon /></ControlButton>
            <ControlButton label="Mute"><VolumeUpIcon /></ControlButton>
            <Box sx={{ ml: '6px', fontSize: 13, fontWeight: 500, fontVariantNumeric: 'tabular-nums', textShadow: '0 1px 2px #000' }}>
              {clock(len * 0.42)} / {clock(len)}
            </Box>
          </Box>
        </>
      )}
    </Box>
  )

  const trim = (
    <Box sx={{ opacity: capturing ? 0.35 : 1, pointerEvents: capturing ? 'none' : 'auto' }}>
      <TrimBar span={span} base={base} range={range} onRange={setRange} playhead={0.42} busy={busy} vod={vod} phone={phone} empty={capturing} />
      <Box sx={{ display: 'flex', gap: '12px', mt: '14px', alignItems: 'flex-end', flexWrap: 'wrap' }}>
        <Box sx={{ display: 'flex', gap: '12px', flex: phone ? '1 1 100%' : '0 1 300px' }}>
          <TimeField label="Start" value={show(range[0])} onStep={step(0)} disabled={busy} />
          <TimeField label="End" value={show(range[1])} onStep={step(1)} disabled={busy} />
        </Box>
        <Box sx={{ display: 'flex', gap: '6px', height: 38, alignItems: 'center', ml: phone ? 0 : 'auto' }}>
          {(vod ? [15, 30, 60, 180] : [15, 30, 60, 90]).map((s) => (
            <ChipToggle key={s} selected={Math.round(len) === s} disabled={busy} onClick={() => preset(s)}>
              {s === 180 ? '3 min' : `${s} s`}
            </ChipToggle>
          ))}
        </Box>
      </Box>
    </Box>
  )

  const form = (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: '16px', flex: 1 }}>
      <Field label="Title" htmlFor="clip-title">
        <TextInput id="clip-title" value={title} disabled={busy} maxLength={256} placeholder={vod ? 'Ranked until I drop' : 'Climbing to Diamond with friends'} onChange={(e) => setTitle(e.target.value)} />
      </Field>
      <Field label="Game">
        <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px', height: 38, pl: '10px', pr: '4px', borderRadius: '9px', border: '1px solid rgba(102, 178, 255, 0.55)', bgcolor: 'rgba(255, 255, 255, 0.04)', fontSize: 14, opacity: busy ? 0.6 : 1 }}>
          <Box component="img" src={GAMES.ember.icon_url} alt="" sx={{ width: 20, height: 20, borderRadius: '4px' }} />
          <Box sx={{ flex: 1 }}>{GAMES.ember.name}</Box>
          <IconButton size="small" aria-label="Clear the game" sx={{ color: C.muted }}><CloseIcon sx={{ fontSize: 16 }} /></IconButton>
        </Box>
      </Field>
      <Field
        label="Visibility"
        hint={
          locked ? (
            <Box component="span" sx={{ display: 'flex', gap: '6px' }}>
              <LockIcon sx={{ fontSize: 15, mt: '2px' }} />
              Nova’s room is private, so clips from it are too. Only people with the link can watch.
            </Box>
          ) : who === 'private' ? (
            'Only people with the link can watch.'
          ) : (
            'Shows on the public feed and the Emberfall page.'
          )
        }
      >
        <Segmented fullWidth label="Visibility" value={who} onChange={setWho} options={[{ value: 'public', label: 'Public feed', disabled: locked || busy }, { value: 'private', label: 'Private', disabled: busy }]} />
      </Field>
      <Box sx={{ display: 'flex', gap: '10px', alignItems: 'center', mt: 'auto', p: '10px 12px', borderRadius: '10px', bgcolor: C.chat, border: `1px solid ${C.rowBorder}` }}>
        <Avatar name="Nova" size={28} />
        <Box sx={{ fontSize: 12.5, lineHeight: 1.5, color: C.muted }}>
          Saved to your videos and credited to <Box component="b" sx={{ color: '#fff', fontWeight: 600 }}>Nova</Box>, who can delete clips of their streams.
        </Box>
      </Box>
    </Box>
  )

  const error = failed && (
    <Banner action={state === 'full' && <SButton size="sm">Open your videos</SButton>}>
      {state === 'full' ? 'This clip is about 46 MB and you have 12 MB left. Shorten it, or free up some space.' : 'The clip couldn’t be saved. Your choices are still here, so try again.'}
    </Banner>
  )

  const foot = (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, p: phone ? '12px 16px' : '14px 24px', borderTop: '1px solid #FFFFFF14', flexShrink: 0 }}>
      <Box sx={{ flex: 1, minWidth: 0, fontSize: 13, color: C.muted }}>
        {capturing ? '' : (
          <>
            <Box component="b" sx={{ color: '#fff', fontWeight: 700, fontVariantNumeric: 'tabular-nums' }}>{clock(len)}</Box>
            {`${phone ? ' · ' : ' long, about '}${Math.round(len * 1.27)} MB`}
          </>
        )}
      </Box>
      {!phone && <SButton variant="ghost" disabled={busy}>Cancel</SButton>}
      <SButton variant="primary" disabled={busy || capturing || state === 'full'} startIcon={busy ? <CircularProgress size={14} sx={{ color: '#fff' }} /> : undefined} sx={phone ? { height: 42, px: '22px', fontSize: 14 } : undefined}>
        {busy ? 'Saving…' : state === 'failed' ? 'Try again' : 'Save clip'}
      </SButton>
    </Box>
  )

  return (
    <Overlay phone={phone} width={964} label="Clip">
      <DialogHead
        phone={phone}
        title={vod ? 'Clip this moment' : 'Clip the stream'}
        sub={vod ? 'From “Ranked until I drop”. Up to 3 minutes.' : phone ? 'The last 90 seconds of what you saw.' : 'The last 90 seconds of what you saw. The stream keeps playing behind this, muted.'}
      />
      {phone ? (
        <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
          {preview}
          <Box sx={{ p: '14px 16px 20px', display: 'flex', flexDirection: 'column', gap: '18px' }}>
            {error}
            {trim}
            {form}
          </Box>
        </Box>
      ) : (
        <Box sx={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) 300px', gap: '24px', px: '24px', pb: '22px' }}>
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            {preview}
            {trim}
          </Box>
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            {error}
            {form}
          </Box>
        </Box>
      )}
      {foot}
    </Overlay>
  )
}

function SavedDialog({ phone, vod }) {
  return (
    <Overlay phone={phone} width={480} label="Clip saved">
      <Box sx={{ position: 'relative', aspectRatio: '16 / 9', flexShrink: 0 }}>
        <Box component="img" src={scene('ember', vod ? 213 : 7)} alt="" sx={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }} />
        <Box sx={{ position: 'absolute', inset: 0, background: 'linear-gradient(transparent 45%, #041223)' }} />
        <Box sx={{ position: 'absolute', right: 12, top: 12, px: '7px', height: 22, display: 'flex', alignItems: 'center', borderRadius: '5px', bgcolor: 'rgba(2, 13, 26, 0.85)', fontSize: 12.5, fontWeight: 800, fontFamily: 'monospace' }}>00:36</Box>
      </Box>
      <Box sx={{ p: phone ? '4px 16px 20px' : '4px 24px 22px', flex: phone ? 1 : 'none', display: 'flex', flexDirection: 'column', gap: '18px' }}>
        <Box sx={{ display: 'flex', gap: '12px', alignItems: 'center' }}>
          <Box sx={{ width: 36, height: 36, borderRadius: '50%', bgcolor: '#fff', color: '#041223', display: 'grid', placeItems: 'center', flexShrink: 0 }}><CheckIcon sx={{ fontSize: 22 }} /></Box>
          <Box sx={{ minWidth: 0 }}>
            <Box component="h2" sx={{ m: 0, fontSize: 19, fontWeight: 800, letterSpacing: '-0.02em' }}>Clip saved</Box>
            <Box sx={{ fontSize: 13.5, color: C.muted }}>“One grenade, three down” is in your videos.</Box>
          </Box>
        </Box>
        <LinkField url="https://clips.example.com/w/3e9a71" />
        {phone && <Box sx={{ flex: 1 }} />}
        <Box sx={{ display: 'flex', gap: '8px', flexDirection: phone ? 'column-reverse' : 'row' }}>
          <SButton variant="ghost" sx={phone ? { height: 42 } : undefined}>Back to the stream</SButton>
          {!phone && <Box sx={{ flex: 1 }} />}
          <SButton startIcon={<EditIcon />} sx={phone ? { height: 42 } : undefined}>Edit</SButton>
          <SButton variant="primary" sx={phone ? { height: 42 } : undefined}>Watch clip</SButton>
        </Box>
      </Box>
    </Overlay>
  )
}

// ── Clips in a room ──

export function RoomTabs({ value = 0, clips = 34 }) {
  return (
    <Box sx={{ borderBottom: '1px solid rgba(194,224,255,0.08)', mt: '-12px', mb: 2.5 }}>
      <Tabs value={value} variant="scrollable" scrollButtons={false} sx={{ minHeight: 0, '& .MuiTab-root': { textTransform: 'none', fontWeight: 600, minHeight: 44, px: 0, mr: 3.25 } }}>
        <Tab icon={<SensorsIcon sx={{ fontSize: 17 }} />} iconPosition="start" label="Past streams (12)" />
        <Tab icon={<ContentCutIcon sx={{ fontSize: 16 }} />} iconPosition="start" label={`Clips (${clips})`} />
      </Tabs>
    </Box>
  )
}

const CLIP_CARDS = [
  { game: 'ember', n: 7, title: 'One grenade, three down', views: 214, duration: 36, date: '2 hours ago', person: 'mika' },
  { game: 'ember', n: 113, title: 'He never looked up', views: 98, duration: 22, date: 'Dec 19', person: 'kestrel' },
  { game: 'drift', n: 8, title: 'Photo finish, by a bumper', views: 176, duration: 48, date: 'Dec 18', person: 'Juno' },
  { game: 'ember', n: 219, title: 'The bridge was a trap', views: 61, duration: 75, date: 'Dec 17', person: 'mika' },
  { game: 'ember', n: 125, title: 'Chat called it', views: 45, duration: 30, date: 'Dec 17', person: 'oriel' },
  { game: 'drift', n: 14, title: 'Wall ride on lap 7', views: 132, duration: 19, date: 'Dec 16', person: 'pixelpat' },
]

function ClipMenu() {
  const row = (icon, text, danger) => <Box component="button" sx={{ ...menuItemSx(danger), display: 'flex', alignItems: 'center', width: '100%', border: 0, bgcolor: 'transparent', fontFamily: 'inherit', cursor: 'pointer', '&:hover': { bgcolor: 'rgba(194, 224, 255, 0.12)' } }}>{icon}{text}</Box>
  return (
    <Box sx={{ ...menuPaperSx, position: 'absolute', right: 0, top: 30, zIndex: 30, minWidth: 210 }}>
      {row(<LinkIcon />, 'Copy link')}
      {row(<MovieOutlinedIcon />, 'Open in the stream')}
      <Box sx={{ height: '1px', my: '5px', mx: '4px', bgcolor: 'rgba(194, 224, 255, 0.14)' }} />
      {row(<DeleteIcon />, 'Delete clip', true)}
    </Box>
  )
}

function RoomClips({ phone, state }) {
  const lower = (
    <Box sx={{ ...LOWER, minHeight: 420 }}>
      <RoomTabs value={1} clips={state === 'empty' ? 0 : 34} />
      {state === 'empty' ? (
        <Box sx={{ display: 'grid', placeItems: 'center', textAlign: 'center', py: '44px' }}>
          <Box sx={{ width: 52, height: 52, borderRadius: '14px', bgcolor: C.raised, color: C.link, display: 'grid', placeItems: 'center' }}><ContentCutIcon /></Box>
          <Box sx={{ fontSize: 16, fontWeight: 700, mt: '14px' }}>No clips yet</Box>
          <Box sx={{ fontSize: 14, color: C.muted, mt: '4px', maxWidth: 340, lineHeight: 1.5 }}>Press Clip while you watch to save a moment from the stream. It shows here for everyone.</Box>
        </Box>
      ) : (
        <>
          <Box sx={{ display: 'flex', alignItems: 'center', mb: 2 }}>
            <Box sx={{ flex: 1, fontSize: 13.5, color: C.muted }}>Moments people saved from Nova’s streams</Box>
            <SButton size="sm" endIcon={<ExpandMoreIcon />}>Newest</SButton>
          </Box>
          <Grid>
            {state === 'loading'
              ? Array.from({ length: phone ? 2 : 6 }, (_, i) => (
                  <Box key={i} sx={{ borderRadius: '10px', bgcolor: C.chat, border: `1px solid ${C.rowBorder}` }}>
                    <Box sx={{ aspectRatio: '16 / 9', bgcolor: '#0B2545', borderRadius: '9px 9px 0 0' }} />
                    <Box sx={{ p: '14px 12px 16px' }}>
                      <Box sx={{ height: 12, width: '62%', borderRadius: '4px', bgcolor: '#132F4C' }} />
                      <Box sx={{ height: 10, width: '36%', borderRadius: '4px', bgcolor: '#132F4C', mt: '10px' }} />
                    </Box>
                  </Box>
                ))
              : CLIP_CARDS.map((c, i) => <Card key={c.title} {...c} menu={state === 'menu' && i === (phone ? 0 : 1) ? <ClipMenu /> : null} />)}
          </Grid>
        </>
      )}
    </Box>
  )
  return <RoomPage phone={phone} state={state} lower={lower} />
}

// ── The Watch page ──

function Source({ state, phone }) {
  const gone = state === 'gone'
  const live = state === 'live'
  return (
    <Box
      component={gone ? 'div' : 'a'}
      href={gone ? undefined : '#'}
      onClick={(e) => e.preventDefault()}
      sx={{
        display: 'inline-flex',
        alignSelf: 'flex-start',
        maxWidth: '100%',
        alignItems: 'center',
        gap: '12px',
        p: gone ? '8px 14px 8px 12px' : '6px 12px 6px 6px',
        borderRadius: '10px',
        border: '1px solid #FFFFFF1A',
        bgcolor: '#FFFFFF08',
        color: '#fff',
        textDecoration: 'none',
        ...(!gone && { '&:hover': { bgcolor: '#FFFFFF12', borderColor: '#FFFFFF33' }, '&:focus-visible': { outline: '2px solid #66B2FF', outlineOffset: 2 } }),
      }}
    >
      {gone ? (
        <ContentCutIcon sx={{ fontSize: 17, color: '#FFFFFF80' }} />
      ) : (
        <Box sx={{ position: 'relative', width: 72, aspectRatio: '16 / 9', borderRadius: '6px', overflow: 'hidden', flexShrink: 0 }}>
          <Box component="img" src={scene('ember', 212)} alt="" sx={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }} />
          {live && <Box sx={{ position: 'absolute', left: 4, bottom: 4, px: '5px', borderRadius: '3px', bgcolor: C.red, fontSize: 9.5, fontWeight: 800, letterSpacing: '0.06em', lineHeight: '14px' }}>LIVE</Box>}
        </Box>
      )}
      <Box sx={{ minWidth: 0 }}>
        <Box sx={{ fontSize: 12.5, color: '#FFFFFF80' }}>{gone ? 'Clipped from a stream by' : phone ? 'Clipped from Nova' : 'Clipped from Nova’s stream'}</Box>
        <Box sx={{ fontSize: 14, fontWeight: 600, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
          {gone ? 'Nova' : live ? 'Climbing to Diamond with friends' : 'Ranked until I drop'}
        </Box>
      </Box>
      {!gone && (
        <Box sx={{ ml: '10px', display: 'flex', alignItems: 'center', gap: '2px', fontSize: 13, fontWeight: 600, color: C.link, whiteSpace: 'nowrap' }}>
          {live ? 'Watch live' : `at ${clock(VOD_AT - 38)}`}
          <ChevronRightIcon sx={{ fontSize: 18 }} />
        </Box>
      )}
    </Box>
  )
}

function WatchPage({ phone, state }) {
  const meta = { fontSize: 14, color: '#FFFFFF55', whiteSpace: 'nowrap' }
  const row = { display: 'flex', alignItems: 'center', bgcolor: '#FFFFFF0D', border: '1px solid #FFFFFF26', borderRadius: '8px', px: 1.5, py: 1 }
  return (
    <Shell phone={phone} page={null} topBar={false}>
      <Box sx={{ height: '100%', display: 'flex', flexDirection: 'column', color: '#fff' }}>
        <Box sx={{ position: 'relative', flex: 1, minHeight: 0, bgcolor: '#000', display: 'grid', placeItems: 'center', overflow: 'hidden' }}>
          <Box component="img" src={scene('ember', 7)} alt="" sx={{ width: '100%', height: '100%', objectFit: phone ? 'contain' : 'cover' }} />
          <Box sx={{ position: 'absolute', width: 60, height: 60, borderRadius: '50%', bgcolor: '#fff', color: '#0A1929', display: 'grid', placeItems: 'center' }}><PlayArrowIcon sx={{ fontSize: 34 }} /></Box>
        </Box>
        <Box sx={{ flexShrink: 0, bgcolor: '#041223', borderTop: '1px solid #FFFFFF14', px: { xs: 2, sm: 3 }, py: 2, display: 'flex', flexDirection: 'column', gap: 1.5 }}>
          <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', alignItems: 'flex-start' }}>
            <Box sx={{ flex: 1, minWidth: 200 }}>
              <Box sx={{ fontWeight: 900, fontSize: { xs: 16, sm: 21 }, letterSpacing: '-0.03em', lineHeight: 1.3 }}>One grenade, three down</Box>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: { xs: 1, sm: 1.5 }, mt: '4px' }}>
                <Box sx={meta}>214 views</Box>
                <Box sx={meta}>|</Box>
                <Box sx={meta}>Dec 21, 2026</Box>
                <Box sx={meta}>|</Box>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: 13, fontWeight: 600 }}><Avatar name="mika" size={20} />mika</Box>
              </Box>
            </Box>
            <Box sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75, bgcolor: 'rgba(255,138,60,0.15)', border: '1px solid rgba(255,138,60,0.5)', borderRadius: '8px', px: 1, py: 0.35, fontSize: 12 }}>
              <Box component="img" src={GAMES.ember.icon_url} alt="" sx={{ width: 20, height: 20, borderRadius: '3px' }} />
              Emberfall
            </Box>
          </Box>
          <Source state={state} phone={phone} />
          <Box sx={{ height: '1px', bgcolor: '#FFFFFF14' }} />
          <Box sx={{ display: 'flex', gap: 1 }}>
            <Box sx={{ ...row, flex: 1, minWidth: 0, fontSize: 12, color: '#FFFFFF66', fontFamily: 'monospace' }}>
              <Box sx={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>https://clips.example.com/w/3e9a71</Box>
              <ContentCopyIcon sx={{ fontSize: 16 }} />
            </Box>
            <Box sx={{ ...row, px: 1, color: '#FFFFFFB3' }}><AccessTimeIcon sx={{ fontSize: 20 }} /></Box>
          </Box>
        </Box>
      </Box>
    </Shell>
  )
}

// ── Who can clip ──

export const Group = ({ title, where, children }) => (
  <Box sx={{ mt: '20px', '&:first-of-type': { mt: '8px' } }}>
    <Box sx={{ fontSize: 14, fontWeight: 700 }}>{title}</Box>
    {where && <Box sx={{ fontSize: 12.5, color: C.faint, mt: '2px' }}>{where}</Box>}
    <SettingsCard sx={{ mt: '10px', borderRadius: '12px' }}>{children}</SettingsCard>
  </Box>
)
const WHO = {
  uploaders: 'Accounts that can upload videos, and you.',
  me: 'Only you can clip your streams.',
  nobody: 'No one sees the Clip button. Clips already made stay.',
}

function SetupDialog({ phone, state }) {
  const [who, setWho] = React.useState('uploaders')
  const off = state === 'nosave'
  return (
    <>
      <RoomPage phone={phone} />
      <Overlay phone={phone} width={600} label="Stream setup">
        <DialogHead phone={phone} title="Stream setup" sub="Your room · /live/nova" />
        <Box sx={{ flex: phone ? 1 : 'none', overflowY: 'auto', px: phone ? '16px' : '24px', pb: '16px' }}>
          <Group title="Who can watch">
            <SettingRow title="Public" description="Anyone with the room’s address.">
              <Segmented value="public" onChange={noop} options={[{ value: 'public', label: 'Public' }, { value: 'private', label: 'Private' }]} />
            </SettingRow>
          </Group>
          <Group title="Clips" where={off ? 'Save stream is off, so only you can clip this one.' : 'Clips belong to whoever makes them. You can delete any clip of your streams.'}>
            <SettingRow title="Who can clip" description={off ? 'This applies again when Save stream is on.' : WHO[who]} disabled={off} sx={phone ? { flexDirection: 'column', alignItems: 'stretch', gap: '10px' } : undefined}>
              <Segmented value={who} onChange={setWho} fullWidth="xs" options={[{ value: 'uploaders', label: 'Uploaders', disabled: off }, { value: 'me', label: 'Only me', disabled: off }, { value: 'nobody', label: 'Nobody', disabled: off }]} />
            </SettingRow>
          </Group>
          <Group title="Chat">
            <SwitchRow id="guests" title="Guests can chat" description="Signed-out viewers chat under a nickname, and are muted and banned by IP address." checked onChange={noop} />
          </Group>
        </Box>
        <Box sx={{ display: 'flex', justifyContent: 'flex-end', p: phone ? '12px 16px' : '14px 24px', borderTop: '1px solid #FFFFFF14' }}>
          <SButton variant="primary">Done</SButton>
        </Box>
      </Overlay>
    </>
  )
}

export const BOTH = ['desktop', 'phone']
const over = (Page, mode) => (p) => (
  <>
    <Page {...p} state="open" />
    {p.state === 'saved' ? <SavedDialog {...p} vod={mode === 'vod'} /> : <ClipDialog mode={mode} {...p} />}
  </>
)

export const CLIPS = [
  {
    id: 'live-button',
    title: 'Clip button, live',
    sizes: BOTH,
    note: 'The button sits with the player’s other controls. On a phone it is the icon alone.',
    states: [
      ['default', 'Default'],
      ['hover', 'Hover'],
      ['signedout', 'Signed out', 'Pressing Clip while signed out explains why it needs an account. On a phone the same card sits at the bottom of the screen.'],
      ['noaccess', 'Can’t clip', 'When the streamer limits who can clip, the button isn’t drawn at all for everyone else.'],
    ],
    render: (p) => <RoomPage {...p} />,
  },
  {
    id: 'vod-button',
    title: 'Clip button, VOD',
    sizes: BOTH,
    note: 'Same button and place on a past stream.',
    states: [['default', 'Default'], ['hover', 'Hover']],
    render: (p) => <VodPage {...p} />,
  },
  {
    id: 'live-dialog',
    title: 'Clip dialog, live',
    sizes: BOTH,
    note: 'Drag the handles or the middle of the strip. The bars above it show how busy chat was, which usually marks the moment.',
    states: [
      ['edit', 'Trim'],
      ['capturing', 'Capturing', 'The 90 seconds are held the instant Clip is pressed. The form is usable straight away.'],
      ['saving', 'Saving'],
      ['saved', 'Saved'],
      ['full', 'No space left'],
      ['failed', 'Failed'],
      ['private', 'Private room', 'A clip from a private room is always private, so the choice is locked and says why.'],
    ],
    render: over(RoomPage, 'live'),
  },
  {
    id: 'vod-dialog',
    title: 'Clip dialog, VOD',
    sizes: BOTH,
    note: 'Opens around the moment you were watching. The arrows move along the stream, and a clip can be 5 seconds to 3 minutes.',
    states: [['edit', 'Trim'], ['untitled', 'No title', 'Left empty, the clip takes the stream’s title, shown as the placeholder.'], ['saved', 'Saved']],
    render: over(VodPage, 'vod'),
  },
  {
    id: 'room-clips',
    title: 'Clips in a room',
    sizes: BOTH,
    height: { desktop: 1240, phone: 1500 },
    note: '“Past streams” becomes one of two tabs, in the same style as the tabs on a profile.',
    states: [['default', 'Clips'], ['menu', 'Streamer’s menu', 'The streamer can delete any clip of their stream. The person who made it sees Edit here too.'], ['empty', 'Empty'], ['loading', 'Loading']],
    render: (p) => <RoomClips {...p} />,
  },
  {
    id: 'watch-source',
    title: 'Clipped from, Watch page',
    sizes: BOTH,
    note: 'Opens the stream at the moment the clip was taken from.',
    states: [['vod', 'From a VOD'], ['live', 'Still live'], ['gone', 'VOD deleted', 'Once the stream is gone, the credit stays without a link.']],
    render: (p) => <WatchPage {...p} />,
  },
  {
    id: 'who-can-clip',
    title: 'Who can clip',
    sizes: BOTH,
    note: 'A new Clips group in the existing Stream setup dialog. The dialog’s other groups are shortened here.',
    states: [['default', 'Default'], ['nosave', 'Save stream off']],
    render: (p) => <SetupDialog {...p} />,
  },
]
