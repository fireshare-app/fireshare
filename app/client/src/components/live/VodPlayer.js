import React from 'react'
import Box from '@mui/material/Box'
import Slider from '@mui/material/Slider'
import {
  ControlBar,
  PlayButton,
  VolumeControl,
  TheaterButton,
  FullscreenButton,
  useStoredVolume,
  useIdleControls,
  usePlayerKeys,
} from './PlayerChrome'
import { OverlayPill, clock, shortDay, LIVE_COLORS as C } from './liveUi'

// A saved stream: a plain MP4 (from this server, or a short-lived link to the S3
// bucket once it has moved there), with how busy the chat was drawn over the seek
// bar, so the moments people talked about are easy to find.

const BUCKETS = 120

function ChatHeat({ messages, duration, onSeek }) {
  const bars = React.useMemo(() => {
    if (!duration || !messages?.length) return null
    const counts = new Array(BUCKETS).fill(0)
    for (const m of messages) {
      const i = Math.min(BUCKETS - 1, Math.floor((m.at / 1000 / duration) * BUCKETS))
      if (i >= 0) counts[i] += 1
    }
    const max = Math.max(...counts)
    return max ? counts.map((c) => c / max) : null
  }, [messages, duration])
  if (!bars) return null
  return (
    <Box
      aria-label="Chat activity"
      sx={{ display: 'flex', alignItems: 'flex-end', gap: '1px', height: 12, px: '8px', cursor: 'pointer' }}
      onClick={(e) => {
        const r = e.currentTarget.getBoundingClientRect()
        onSeek(((e.clientX - r.left - 8) / (r.width - 16)) * duration)
      }}
    >
      {bars.map((v, i) => (
        <Box
          key={i}
          sx={{
            flex: 1,
            height: `${Math.max(2, v * 12)}px`,
            borderRadius: '1px',
            bgcolor: v > 0.66 ? 'rgba(255,255,255,0.75)' : 'rgba(255,255,255,0.28)',
          }}
        />
      ))}
    </Box>
  )
}

const VodPlayer = React.forwardRef(function VodPlayer(
  { src, poster, duration: knownDuration, startedAt, messages, theater, onTheater, onTime },
  ref,
) {
  const wrapRef = React.useRef(null)
  const videoRef = React.useRef(null)
  const [playing, setPlaying] = React.useState(false)
  const [time, setTime] = React.useState(0)
  const [duration, setDuration] = React.useState(knownDuration || 0)
  const [scrub, setScrub] = React.useState(null)
  const { volume, muted, setVolume, toggleMute } = useStoredVolume(videoRef)
  const controls = useIdleControls(playing)

  const seek = React.useCallback((t) => {
    const video = videoRef.current
    if (!video) return
    video.currentTime = Math.max(0, Math.min(t, video.duration || t))
    video.play().catch(() => {})
  }, [])
  React.useImperativeHandle(ref, () => ({ seek }), [seek])

  React.useEffect(() => {
    const video = videoRef.current
    if (!video) return undefined
    const on = {
      play: () => setPlaying(true),
      pause: () => setPlaying(false),
      timeupdate: () => {
        setTime(video.currentTime)
        onTime?.(video.currentTime)
      },
      seeked: () => onTime?.(video.currentTime),
      loadedmetadata: () => setDuration(video.duration || knownDuration || 0),
    }
    Object.entries(on).forEach(([k, fn]) => video.addEventListener(k, fn))
    return () => Object.entries(on).forEach(([k, fn]) => video.removeEventListener(k, fn))
  }, [onTime, knownDuration])

  const toggle = React.useCallback(() => {
    const video = videoRef.current
    if (!video) return
    if (video.paused) video.play().catch(() => {})
    else video.pause()
  }, [])
  const nudge = React.useCallback((d) => {
    const video = videoRef.current
    if (video) video.currentTime = Math.max(0, video.currentTime + d)
  }, [])
  usePlayerKeys({ onToggle: toggle, onMute: toggleMute, onTheater, fullscreenTarget: wrapRef, onSeek: nudge })

  const shown = scrub ?? time
  return (
    <Box
      ref={wrapRef}
      onMouseMove={controls.poke}
      onMouseLeave={controls.hide}
      onClick={toggle}
      sx={{
        position: 'relative',
        bgcolor: '#000',
        width: '100%',
        aspectRatio: '16 / 9',
        maxHeight: theater ? '100vh' : 'calc(100vh - 170px)',
        overflow: 'hidden',
        cursor: controls.visible ? 'default' : 'none',
        '&:fullscreen': { maxHeight: 'none' },
      }}
    >
      <Box
        component="video"
        ref={videoRef}
        src={src}
        poster={poster}
        preload="metadata"
        playsInline
        sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'contain' }}
      />
      <Box sx={{ position: 'absolute', top: 12, left: 12, display: 'flex', gap: '8px' }}>
        <OverlayPill>VOD</OverlayPill>
        {startedAt && <OverlayPill>Streamed {shortDay(startedAt)}</OverlayPill>}
      </Box>
      <ControlBar visible={controls.visible} above={<ChatHeat messages={messages} duration={duration} onSeek={seek} />}>
        <PlayButton playing={playing} onToggle={toggle} />
        <VolumeControl muted={muted} volume={volume} onMute={toggleMute} onVolume={setVolume} />
        <Box sx={{ fontSize: 13.5, fontVariantNumeric: 'tabular-nums', mx: '8px', color: '#fff' }}>{clock(shown)}</Box>
        <Slider
          size="small"
          aria-label="Seek"
          min={0}
          max={duration || 1}
          step={0.1}
          value={Math.min(shown, duration || 0)}
          onChange={(_, v) => setScrub(v)}
          onChangeCommitted={(_, v) => {
            setScrub(null)
            seek(v)
          }}
          sx={{
            flex: 1,
            color: '#fff',
            mx: '8px',
            '& .MuiSlider-rail': { bgcolor: 'rgba(255,255,255,0.28)', opacity: 1 },
            '& .MuiSlider-thumb': { width: 12, height: 12 },
          }}
        />
        <Box sx={{ fontSize: 13.5, fontVariantNumeric: 'tabular-nums', mx: '6px', color: C.muted }}>
          -{clock(Math.max(0, duration - shown))}
        </Box>
        {onTheater && <TheaterButton theater={theater} onToggle={onTheater} />}
        <FullscreenButton target={wrapRef} />
      </ControlBar>
    </Box>
  )
})

export default VodPlayer
