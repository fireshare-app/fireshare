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
import ClipButton, { useClip } from './clips/ClipButton'
import ChatHeat, { heatOf } from './ChatHeat'
import { clock } from './liveUi'

// A saved stream: a plain MP4 (from this server, or a short-lived link to the S3
// bucket once it has moved there), with how busy the chat was drawn on top of the seek
// bar, so the moments people talked about are easy to find.

const BUCKETS = 120

const timeSx = { fontSize: 13, fontVariantNumeric: 'tabular-nums', color: 'rgb(var(--fs-text))', flexShrink: 0 }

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
  { src, poster, duration: knownDuration, startedAt, messages, theater, onTheater, onTime, clip, marks },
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
  React.useImperativeHandle(ref, () => ({ seek, play: () => videoRef.current?.play().catch(() => {}) }), [seek])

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
  const clipping = useClip(clip, () => {
    videoRef.current?.pause()
    clip.onClip(videoRef.current?.currentTime || 0)
  })
  usePlayerKeys({
    onToggle: toggle,
    onMute: toggleMute,
    onTheater,
    fullscreenTarget: wrapRef,
    onSeek: nudge,
    onClip: clipping.allowed ? clipping.start : undefined,
  })

  const shown = scrub ?? time
  // Inside the seek bar, over the same width as its track, so a bar sits right above the
  // moment it counts. Clicks on it go to the seek bar.
  const times = React.useMemo(() => messages?.map((m) => m.at / 1000), [messages])
  const bars = React.useMemo(() => heatOf(times, 0, duration, BUCKETS), [times, duration])
  const heat = bars ? <ChatHeat values={bars} /> : null
  return (
    <Box
      ref={wrapRef}
      onMouseMove={controls.poke}
      onMouseLeave={controls.hide}
      // Keyboard use in the controls keeps them on screen, as the pointer does.
      onFocusCapture={controls.poke}
      onKeyDownCapture={controls.poke}
      onClick={toggle}
      className="on-media"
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
      <ControlBar visible={controls.visible || clipping.asking} sx={{ pt: heat ? '6px' : 0 }}>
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
            marks={marks?.({ duration, onSeek: seek })}
            onScrub={setScrub}
            onSeek={seek}
          />
          <Box sx={timeSx}>-{clock(Math.max(0, duration - shown))}</Box>
        </Box>
        <ClipButton clip={clipping} tip="Clip around this moment (c)" />
        {onTheater && <TheaterButton theater={theater} onToggle={onTheater} />}
        <FullscreenButton target={wrapRef} />
      </ControlBar>
    </Box>
  )
})

export default VodPlayer
