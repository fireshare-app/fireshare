import React from 'react'
import Hls from 'hls.js'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import CircularProgress from '@mui/material/CircularProgress'
import VisibilityOffOutlinedIcon from '@mui/icons-material/VisibilityOffOutlined'
import { getUrl } from '../../common/utils'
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
import { LIVE_COLORS as C } from './liveUi'

// The stream, played with hls.js (Safari plays HLS natively): in low-latency mode
// from this server, or as ordinary HLS when it comes from the S3 bucket ("Large
// audience" delivery, 2-second segments). It keeps near the live edge by speeding
// up a little rather than jumping, and the LIVE button in the bar jumps back when
// a viewer has paused.

const BEHIND_SECONDS = 4

// `onHide` is given to the streamer watching their own room: a "Hide stream" button
// shown with the controls. The room then takes this player away, so nothing is
// fetched for a picture they have no use for.
export default function LivePlayer({ playlist, viewers, theater, onTheater, onHide, quality, lowLatency = true }) {
  const wrapRef = React.useRef(null)
  const videoRef = React.useRef(null)
  const hlsRef = React.useRef(null)
  const [playing, setPlaying] = React.useState(false)
  const [waiting, setWaiting] = React.useState(true)
  const [behind, setBehind] = React.useState(false)
  const [needsTap, setNeedsTap] = React.useState(false)
  const { volume, muted, setVolume, toggleMute, setMuted } = useStoredVolume(videoRef)
  const controls = useIdleControls(playing)

  // The playlist URL as the last status poll gave it: its ticket is renewed, and
  // the one the player started with may stop working (a new private link).
  const latestPlaylist = React.useRef(playlist)
  latestPlaylist.current = playlist

  React.useEffect(() => {
    const video = videoRef.current
    if (!video || !playlist) return undefined
    const src = `${getUrl()}${playlist}`
    let hls = null
    const tryPlay = () =>
      video.play().catch(() => {
        // Browsers refuse sound before a click; start muted and say so.
        setMuted(true)
        video.muted = true
        video.play().catch(() => setNeedsTap(true))
      })
    if (Hls.isSupported()) {
      // No catching up by playing faster: to keep the pitch, the browser time-stretches
      // sped-up audio, and that crackles, most of all on voices. A viewer who falls
      // well behind (after a stall) jumps forward to the live edge instead.
      hls = new Hls(
        lowLatency
          ? {
              lowLatencyMode: true,
              backBufferLength: 30,
              maxLiveSyncPlaybackRate: 1,
              liveSyncDurationCount: 2,
              liveMaxLatencyDurationCount: 6,
            }
          : {
              lowLatencyMode: false,
              backBufferLength: 30,
              maxLiveSyncPlaybackRate: 1,
              liveSyncDurationCount: 3,
              liveMaxLatencyDurationCount: 10,
            },
      )
      hlsRef.current = hls
      hls.on(Hls.Events.MANIFEST_PARSED, tryPlay)
      hls.on(Hls.Events.ERROR, (_, data) => {
        if (!data.fatal) return
        if (data.type === Hls.ErrorTypes.MEDIA_ERROR) hls.recoverMediaError()
        else
          setTimeout(() => {
            if (hlsRef.current === hls) hls.loadSource(`${getUrl()}${latestPlaylist.current || playlist}`)
          }, 2000)
      })
      hls.loadSource(src)
      hls.attachMedia(video)
    } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
      video.src = src
      video.addEventListener('loadedmetadata', tryPlay, { once: true })
    }
    return () => {
      hls?.destroy()
      hlsRef.current = null
      video.removeAttribute('src')
      video.load()
    }
    // A new ticket on the same playlist doesn't need a new player; a new delivery
    // (another playlist path) does.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playlist?.split('?')[0], lowLatency])

  React.useEffect(() => {
    const video = videoRef.current
    if (!video) return undefined
    const on = {
      play: () => setPlaying(true),
      pause: () => setPlaying(false),
      waiting: () => setWaiting(true),
      playing: () => {
        setWaiting(false)
        setNeedsTap(false)
      },
      canplay: () => setWaiting(false),
    }
    Object.entries(on).forEach(([k, fn]) => video.addEventListener(k, fn))
    const t = setInterval(() => {
      const hls = hlsRef.current
      const latency = hls?.latency ?? (video.seekable.length ? video.seekable.end(0) - video.currentTime : 0)
      setBehind(video.paused || latency > BEHIND_SECONDS + (hls?.targetLatency || 0))
    }, 1000)
    return () => {
      Object.entries(on).forEach(([k, fn]) => video.removeEventListener(k, fn))
      clearInterval(t)
    }
  }, [])

  const toggle = React.useCallback(() => {
    const video = videoRef.current
    if (!video) return
    if (video.paused) video.play().catch(() => {})
    else video.pause()
  }, [])

  const goLive = () => {
    const video = videoRef.current
    const hls = hlsRef.current
    if (!video) return
    const edge = hls?.liveSyncPosition ?? (video.seekable.length ? video.seekable.end(0) - 1 : null)
    if (edge != null) video.currentTime = edge
    video.play().catch(() => {})
  }

  usePlayerKeys({ onToggle: toggle, onMute: toggleMute, onTheater, fullscreenTarget: wrapRef })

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
        maxHeight: theater ? 'calc(100vh - 0px)' : 'calc(100vh - 170px)',
        overflow: 'hidden',
        cursor: controls.visible ? 'default' : 'none',
        '&:fullscreen': { maxHeight: 'none' },
      }}
    >
      <Box
        component="video"
        ref={videoRef}
        playsInline
        sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'contain' }}
      />
      {waiting && !needsTap && (
        <CircularProgress
          size={44}
          sx={{ position: 'absolute', top: '50%', left: '50%', mt: '-22px', ml: '-22px', color: '#fff' }}
        />
      )}
      {(needsTap || (muted && playing)) && (
        <ButtonBase
          onClick={(e) => {
            e.stopPropagation()
            setMuted(false)
            videoRef.current?.play().catch(() => {})
          }}
          sx={{
            position: 'absolute',
            top: 12,
            right: 12,
            px: '12px',
            height: 32,
            borderRadius: '8px',
            bgcolor: 'rgba(2, 13, 26, 0.85)',
            color: '#fff',
            fontWeight: 700,
            fontSize: 13,
          }}
        >
          {needsTap ? 'Click to play' : 'Click to unmute'}
        </ButtonBase>
      )}
      {onHide && (
        <ButtonBase
          onClick={(e) => {
            e.stopPropagation()
            onHide()
          }}
          tabIndex={controls.visible ? 0 : -1}
          sx={{
            position: 'absolute',
            top: 12,
            left: 12,
            px: '12px',
            height: 32,
            gap: '7px',
            borderRadius: '8px',
            bgcolor: 'rgba(10, 25, 41, 0.82)',
            backdropFilter: 'blur(8px)',
            color: '#fff',
            fontWeight: 700,
            fontSize: 13,
            opacity: controls.visible ? 1 : 0,
            transition: 'opacity .2s',
            pointerEvents: controls.visible ? 'auto' : 'none',
            '&:hover': { bgcolor: 'rgba(19, 47, 76, 0.95)' },
            '& svg': { fontSize: 18 },
          }}
        >
          <VisibilityOffOutlinedIcon /> Hide stream
        </ButtonBase>
      )}
      <ControlBar visible={controls.visible}>
        <PlayButton playing={playing} onToggle={toggle} />
        <VolumeControl muted={muted} volume={volume} onMute={toggleMute} onVolume={setVolume} />
        <ButtonBase
          onClick={goLive}
          aria-label={behind ? 'Jump to live' : 'At the live edge'}
          sx={{
            ml: '6px',
            px: '8px',
            height: 30,
            borderRadius: '8px',
            gap: '7px',
            color: '#fff',
            fontSize: 12.5,
            fontWeight: 800,
            letterSpacing: '0.04em',
            '&:hover': { bgcolor: 'rgba(255,255,255,0.10)' },
          }}
        >
          <Box
            component="span"
            sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: behind ? C.faint : '#FF3B4E' }}
          />
          {behind ? 'GO LIVE' : 'LIVE'}
        </ButtonBase>
        <Box sx={{ flex: 1 }} />
        {quality && <Box sx={{ color: C.muted, fontSize: 12.5, mr: '6px' }}>{quality}</Box>}
        {onTheater && <TheaterButton theater={theater} onToggle={onTheater} />}
        <FullscreenButton target={wrapRef} />
      </ControlBar>
    </Box>
  )
}
