import React from 'react'
import Box from '@mui/material/Box'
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
import SeekBar from './SeekBar'
import { clock } from './liveUi'

// A saved stream: a plain MP4 (from this server, or a short-lived link to the S3
// bucket once it has moved there), with how busy the chat was drawn on top of the seek
// bar, so the moments people talked about are easy to find.

const BUCKETS = 120

const timeSx = { fontSize: 13, fontVariantNumeric: 'tabular-nums', color: '#fff', flexShrink: 0 }

// Drawn inside the seek bar, over the same width as its track, so a bar sits right
// above the moment it counts. Clicks on it go to the seek bar.
function ChatHeat({ messages, duration }) {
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
    <Box role="img" aria-label="Chat activity" sx={{ display: 'flex', alignItems: 'flex-end', gap: '1px', height: 12 }}>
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

// How far the video has loaded past where it's playing.
function bufferedEnd(video) {
  const t = video.currentTime
  const ranges = video.buffered
  for (let i = 0; i < ranges.length; i += 1) {
    if (ranges.start(i) <= t + 0.5 && t <= ranges.end(i)) return ranges.end(i)
  }
  return 0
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
  const [buffered, setBuffered] = React.useState(0)
  const { volume, muted, setVolume, toggleMute } = useStoredVolume(videoRef)
  const controls = useIdleControls(playing)

  const seek = React.useCallback((t) => {
    const video = videoRef.current
    if (!video) return
    video.currentTime = Math.max(0, Math.min(t, video.duration || t))
    // Moved now, so the bar doesn't spring back until the next timeupdate.
    setTime(video.currentTime)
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
        setBuffered(bufferedEnd(video))
        onTime?.(video.currentTime)
      },
      progress: () => setBuffered(bufferedEnd(video)),
      seeked: () => {
        setBuffered(bufferedEnd(video))
        onTime?.(video.currentTime)
      },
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
  const heat = messages?.length && duration ? <ChatHeat messages={messages} duration={duration} /> : null
  return (
    <Box
      ref={wrapRef}
      onMouseMove={controls.poke}
      onMouseLeave={controls.hide}
      // Keyboard use in the controls keeps them on screen, as the pointer does.
      onFocusCapture={controls.poke}
      onKeyDownCapture={controls.poke}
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
      <ControlBar visible={controls.visible} sx={{ pt: heat ? '6px' : 0 }}>
        <PlayButton playing={playing} onToggle={toggle} />
        <VolumeControl muted={muted} volume={volume} onMute={toggleMute} onVolume={setVolume} />
        {/* Times either side of the seek bar, spaced as the library player spaces them. */}
        <Box sx={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: '10px', px: '8px' }}>
          <Box sx={timeSx}>{clock(shown)}</Box>
          <SeekBar
            value={Math.min(shown, duration || 0)}
            duration={duration}
            buffered={buffered}
            heat={heat}
            onScrub={setScrub}
            onSeek={seek}
          />
          <Box sx={timeSx}>-{clock(Math.max(0, duration - shown))}</Box>
        </Box>
        {onTheater && <TheaterButton theater={theater} onToggle={onTheater} />}
        <FullscreenButton target={wrapRef} />
      </ControlBar>
    </Box>
  )
})

export default VodPlayer
