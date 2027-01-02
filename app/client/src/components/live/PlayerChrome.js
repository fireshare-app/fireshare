import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import Slider from '@mui/material/Slider'
import Tooltip from '@mui/material/Tooltip'
import PlayArrowIcon from '@mui/icons-material/PlayArrow'
import PauseIcon from '@mui/icons-material/Pause'
import VolumeUpIcon from '@mui/icons-material/VolumeUp'
import VolumeOffIcon from '@mui/icons-material/VolumeOff'
import FullscreenIcon from '@mui/icons-material/Fullscreen'
import FullscreenExitIcon from '@mui/icons-material/FullscreenExit'
import CropLandscapeIcon from '@mui/icons-material/CropLandscape'

// The floating, rounded control bar the Fireshare player draws over the bottom of
// a video, and the controls in it. The live player and the VOD player both use it.

export function ControlButton({ label, onClick, children, sx }) {
  return (
    <Tooltip title={label} placement="top" disableInteractive>
      <ButtonBase
        aria-label={label}
        onClick={onClick}
        sx={{
          width: 34,
          height: 34,
          borderRadius: '8px',
          color: 'rgb(var(--fs-text))',
          '& svg': { fontSize: 22 },
          '&:hover': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.10)' },
          ...sx,
        }}
      >
        {children}
      </ButtonBase>
    </Tooltip>
  )
}

export function ControlBar({ children, above, visible = true, sx }) {
  return (
    <Box
      sx={{
        position: 'absolute',
        left: 12,
        right: 12,
        bottom: 12,
        borderRadius: '12px',
        bgcolor: 'rgb(var(--fs-card) / 0.82)',
        backdropFilter: 'blur(8px)',
        px: '8px',
        pt: above ? '6px' : 0,
        opacity: visible ? 1 : 0,
        transition: 'opacity .2s',
        pointerEvents: visible ? 'auto' : 'none',
        ...sx,
      }}
      onClick={(e) => e.stopPropagation()}
    >
      {above}
      <Box sx={{ display: 'flex', alignItems: 'center', gap: '4px', height: 44 }}>{children}</Box>
    </Box>
  )
}

export function PlayButton({ playing, onToggle }) {
  return (
    <ControlButton label={playing ? 'Pause (k)' : 'Play (k)'} onClick={onToggle}>
      {playing ? <PauseIcon /> : <PlayArrowIcon />}
    </ControlButton>
  )
}

export function VolumeControl({ muted, volume, onMute, onVolume }) {
  const [open, setOpen] = React.useState(false)
  return (
    <Box
      sx={{ display: 'flex', alignItems: 'center' }}
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <ControlButton label={muted ? 'Unmute (m)' : 'Mute (m)'} onClick={onMute}>
        {muted || volume === 0 ? <VolumeOffIcon /> : <VolumeUpIcon />}
      </ControlButton>
      <Box sx={{ width: open ? 80 : 0, overflow: 'hidden', transition: 'width .15s', px: open ? '8px' : 0 }}>
        <Slider
          size="small"
          aria-label="Volume"
          value={muted ? 0 : Math.round(volume * 100)}
          onChange={(_, v) => onVolume(v / 100)}
          sx={{ color: 'rgb(var(--fs-text))', '& .MuiSlider-thumb': { width: 12, height: 12 } }}
        />
      </Box>
    </Box>
  )
}

export function TheaterButton({ theater, onToggle }) {
  return (
    <ControlButton label={theater ? 'Default view (t)' : 'Theater mode (t)'} onClick={onToggle}>
      <CropLandscapeIcon />
    </ControlButton>
  )
}

export function FullscreenButton({ target }) {
  const [full, setFull] = React.useState(false)
  React.useEffect(() => {
    const onChange = () => setFull(document.fullscreenElement === target.current)
    document.addEventListener('fullscreenchange', onChange)
    return () => document.removeEventListener('fullscreenchange', onChange)
  }, [target])
  const toggle = () => {
    if (document.fullscreenElement) document.exitFullscreen?.()
    else target.current?.requestFullscreen?.()
  }
  return (
    <ControlButton label={full ? 'Exit full screen (f)' : 'Full screen (f)'} onClick={toggle}>
      {full ? <FullscreenExitIcon /> : <FullscreenIcon />}
    </ControlButton>
  )
}

/** Volume kept between visits, as the main player keeps it. */
export function useStoredVolume(videoRef) {
  const [volume, setVolumeState] = React.useState(() => {
    const v = parseFloat(localStorage.getItem('live_volume'))
    return Number.isFinite(v) ? v : 1
  })
  const [muted, setMutedState] = React.useState(false)
  React.useEffect(() => {
    const video = videoRef.current
    if (!video) return
    video.volume = volume
    video.muted = muted
  }, [videoRef, volume, muted])
  const setVolume = (v) => {
    setVolumeState(v)
    setMutedState(v === 0)
    localStorage.setItem('live_volume', String(v))
  }
  return { volume, muted, setVolume, toggleMute: () => setMutedState((m) => !m), setMuted: setMutedState }
}

/** Shows the controls while the pointer moves, hides them after a moment of stillness. */
export function useIdleControls(playing) {
  const [visible, setVisible] = React.useState(true)
  const timer = React.useRef(null)
  const poke = React.useCallback(() => {
    setVisible(true)
    clearTimeout(timer.current)
    timer.current = setTimeout(() => setVisible(false), 2600)
  }, [])
  React.useEffect(() => {
    if (!playing) {
      clearTimeout(timer.current)
      setVisible(true)
    } else poke()
    return () => clearTimeout(timer.current)
  }, [playing, poke])
  return { visible, poke, hide: () => playing && setVisible(false) }
}

/** k/space, m, f, t, c when `onClip` is given, b when `onMark` is, and the arrows when `onSeek` is. Ignored
 * while typing, and in a dialog over the player. */
export function usePlayerKeys({ onToggle, onMute, onTheater, fullscreenTarget, onSeek, onClip, onMark }) {
  React.useEffect(() => {
    const onKey = (e) => {
      const tag = (e.target?.tagName || '').toLowerCase()
      if (tag === 'input' || tag === 'textarea' || e.target?.isContentEditable || e.metaKey || e.ctrlKey || e.altKey)
        return
      if (e.target?.closest?.('[role="dialog"], [role="menu"]')) return
      const k = e.key.toLowerCase()
      if (k === 'k' || k === ' ') {
        e.preventDefault()
        onToggle?.()
      } else if (k === 'm') onMute?.()
      else if (k === 't') onTheater?.()
      else if (k === 'c' && !e.repeat) onClip?.()
      else if (k === 'b' && !e.repeat) onMark?.()
      else if (k === 'f') {
        if (document.fullscreenElement) document.exitFullscreen?.()
        else fullscreenTarget?.current?.requestFullscreen?.()
      } else if (onSeek && (k === 'arrowleft' || k === 'arrowright')) {
        e.preventDefault()
        onSeek(k === 'arrowleft' ? -5 : 5)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onToggle, onMute, onTheater, fullscreenTarget, onSeek, onClip, onMark])
}
