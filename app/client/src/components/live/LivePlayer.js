import React from 'react'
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
import ClipButton, { useClip } from './clips/ClipButton'
import MarkButton, { useMark } from './MarkButton'
import PlayerNote from '../player/PlayerNote'
import PlayerMenu from './PlayerMenu'
import openStream, { canLowerDelay, setLowerDelay } from './openStream'
import useLiveQuality from './useLiveQuality'
import { LIVE_COLORS as C } from './liveUi'

// The stream, played with hls.js (Safari plays HLS natively): in low-latency mode
// from this server, or as ordinary HLS when it comes from the S3 bucket ("Large
// audience" delivery, 2-second segments). It keeps near the live edge by speeding
// up a little rather than jumping, and the LIVE button in the bar jumps back when
// a viewer has paused.

const BEHIND_SECONDS = 4
// How long another size may take to start playing before the player stays with this one.
const CHANGE_MS = 15000
const LOWER_DELAY_KEY = 'live_lower_delay'

// `onHide` is given to the streamer watching their own room: a "Hide stream" button
// shown with the controls. The room then takes this player away, so nothing is
// fetched for a picture they have no use for.
//
// `clip` is {allowed, onClip}: onClip is told the time of the frame on screen, as the
// stream gives it, and how far behind live that is. `mark` takes the same and posts a
// marker there, for whoever may. `qualities` are the smaller sizes the server offers, and
// `onAskQuality(height, ticket)` has it make one (useLiveQuality). `quiet` mutes it while a dialog with a
// video of its own is over it.
export default function LivePlayer({
  playlist,
  viewers,
  theater,
  onTheater,
  onHide,
  qualities,
  onAskQuality,
  clip,
  mark,
  quiet = false,
  lowLatency = true,
}) {
  const wrapRef = React.useRef(null)
  // Two videos, one on screen: the other is where the next size gets going (show).
  const first = React.useRef(null)
  const second = React.useRef(null)
  const slots = React.useMemo(() => [first, second], [])
  const [shown, setShown] = React.useState(0)
  const shownRef = React.useRef(0)
  const videoRef = React.useRef(null)
  const setFirst = React.useCallback((el) => {
    first.current = el
    if (shownRef.current === 0) videoRef.current = el
  }, [])
  const setSecond = React.useCallback((el) => {
    second.current = el
    if (shownRef.current === 1) videoRef.current = el
  }, [])
  const streamRef = React.useRef(null)
  const [started, setStarted] = React.useState(false)
  const [source, setSource] = React.useState({ height: null, fps: 0 })
  const [choosing, setChoosing] = React.useState(false)
  const [playing, setPlaying] = React.useState(false)
  const [waiting, setWaiting] = React.useState(true)
  const [behind, setBehind] = React.useState(false)
  const [needsTap, setNeedsTap] = React.useState(false)
  const [lowerDelay, setLower] = React.useState(() => localStorage.getItem(LOWER_DELAY_KEY) === '1')
  // For what opens a stream later on: a retry, or another size.
  const lowerRef = React.useRef(lowerDelay)
  const { volume, muted, setVolume, toggleMute, setMuted } = useStoredVolume(videoRef)
  const controls = useIdleControls(playing)

  // The playlist URL as the last status poll gave it: its ticket is renewed, and
  // the one the player started with may stop working (a new private link).
  const latestPlaylist = React.useRef(playlist)
  latestPlaylist.current = playlist
  // The ticket it started with. Kept for as long as it works, so that a viewer who
  // changes size still counts as one.
  const query = React.useRef('')
  const heard = React.useRef({})
  heard.current = { muted: muted || quiet, volume }

  const tryPlay = (video) =>
    video.play().catch(() => {
      if (video !== videoRef.current) return
      // Browsers refuse sound before a click; start muted and say so.
      setMuted(true)
      video.muted = true
      video.play().catch(() => setNeedsTap(true))
    })

  // Puts the stream itself in the video on screen.
  const openSource = () => {
    streamRef.current?.close()
    const video = videoRef.current
    const address = (search) => `${getUrl()}${(latestPlaylist.current || playlist).split('?')[0]}?${search}`
    const latestQuery = () => (latestPlaylist.current || playlist).split('?')[1] || ''
    query.current = query.current || latestQuery()
    streamRef.current = openStream(video, address(query.current), {
      lowLatency,
      lowerDelay: lowerRef.current,
      onReady: () => {
        const level = streamRef.current?.hls?.levels?.[0]
        setSource({ height: level?.height || null, fps: Math.round(Number(level?.attrs?.['FRAME-RATE']) || 0) })
        tryPlay(video)
      },
      onLost: (retry) =>
        setTimeout(() => {
          query.current = latestQuery()
          retry(address(query.current))
        }, 2000),
    })
  }

  // Changes to a size's playlist, or with null to the stream itself: opened in the other
  // video, out of sight and silent, which takes over once it plays, so the picture never
  // stops. Resolves to whether it did.
  const pending = React.useRef(null)
  const show = (path) =>
    new Promise((resolve) => {
      pending.current?.(false)
      const slot = shownRef.current === 0 ? 1 : 0
      const video = slots[slot].current
      const base = path || (latestPlaylist.current || playlist).split('?')[0]
      let stream = null
      let lost = 0
      let timer = 0
      const finish = (ok) => {
        if (pending.current !== finish) return
        pending.current = null
        clearTimeout(timer)
        video.removeEventListener('playing', took)
        if (!ok) stream?.close()
        resolve(ok)
      }
      const took = () => {
        const before = videoRef.current
        const old = streamRef.current
        shownRef.current = slot
        videoRef.current = video
        streamRef.current = stream
        // Changed while this one was getting going.
        if (lowLatency && stream.hls) setLowerDelay(stream.hls, lowerRef.current)
        video.volume = heard.current.volume
        video.muted = heard.current.muted
        if (before.paused) video.pause()
        else if (video.paused) tryPlay(video)
        setShown(slot)
        setPlaying(!video.paused)
        setWaiting(false)
        lost = 0
        old?.close()
        finish(true)
      }
      pending.current = finish
      timer = setTimeout(() => finish(false), CHANGE_MS)
      video.muted = true
      video.addEventListener('playing', took)
      stream = openStream(video, `${getUrl()}${base}?${query.current}`, {
        lowLatency,
        lowerDelay: lowerRef.current,
        onReady: () => video.play().catch(() => finish(false)),
        onLost: (retry) => {
          lost += 1
          if (pending.current === finish) {
            if (lost > 3) finish(false)
            else setTimeout(() => retry(`${getUrl()}${base}?${query.current}`), 1000)
          } else if (streamRef.current === stream && path && lost <= 3) {
            setTimeout(() => retry(`${getUrl()}${base}?${query.current}`), 1000)
          } else if (streamRef.current === stream && path) {
            // The size went away while it played: the server stopped making it.
            quality.reset()
            openSource()
          } else if (streamRef.current === stream) {
            setTimeout(() => {
              query.current = (latestPlaylist.current || playlist).split('?')[1] || ''
              retry(`${getUrl()}${base}?${query.current}`)
            }, 2000)
          }
        },
      })
    })

  const quality = useLiveQuality({
    sizes: qualities,
    ask: (height) =>
      onAskQuality(height, new URLSearchParams((latestPlaylist.current || '').split('?')[1] || '').get('ticket')),
    show,
    started,
    videoRefs: slots,
    onScreen: () => videoRef.current,
    source,
  })

  React.useEffect(() => {
    if (!videoRef.current || !playlist) return undefined
    openSource()
    return () => {
      pending.current?.(false)
      streamRef.current?.close()
      streamRef.current = null
      setStarted(false)
      quality.reset()
    }
    // A new ticket on the same playlist doesn't need a new player; a new delivery
    // (another playlist path) does.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playlist?.split('?')[0], lowLatency])

  React.useEffect(() => {
    const videos = slots.map((slot) => slot.current)
    const on = {
      play: () => setPlaying(true),
      pause: () => setPlaying(false),
      waiting: () => setWaiting(true),
      playing: () => {
        setWaiting(false)
        setNeedsTap(false)
        setStarted(true)
      },
      canplay: () => setWaiting(false),
    }
    // Only the video on screen speaks for the player.
    const hear = (e) => e.target === videoRef.current && on[e.type]()
    for (const video of videos) Object.keys(on).forEach((k) => video.addEventListener(k, hear))
    const t = setInterval(() => {
      const video = videoRef.current
      const hls = streamRef.current?.hls
      const latency = hls?.latency ?? (video.seekable.length ? video.seekable.end(0) - video.currentTime : 0)
      setBehind(video.paused || latency > BEHIND_SECONDS + (hls?.targetLatency || 0))
    }, 1000)
    return () => {
      for (const video of videos) Object.keys(on).forEach((k) => video.removeEventListener(k, hear))
      clearInterval(t)
    }
  }, [slots])

  const toggle = React.useCallback(() => {
    const video = videoRef.current
    if (!video) return
    if (video.paused) video.play().catch(() => {})
    else video.pause()
  }, [])

  const goLive = () => {
    const video = videoRef.current
    const hls = streamRef.current?.hls
    if (!video) return
    const edge = hls?.liveSyncPosition ?? (video.seekable.length ? video.seekable.end(0) - 1 : null)
    if (edge != null) video.currentTime = edge
    video.play().catch(() => {})
  }

  // Moves the picture to the new distance at once, either way: what lies there has been
  // fetched already. A viewer who paused or fell behind stays where they are.
  const changeLowerDelay = (on) => {
    if (on) localStorage.setItem(LOWER_DELAY_KEY, '1')
    else localStorage.removeItem(LOWER_DELAY_KEY)
    lowerRef.current = on
    setLower(on)
    const hls = streamRef.current?.hls
    if (!hls) return
    setLowerDelay(hls, on)
    if (!behind && !videoRef.current.paused) goLive()
  }

  React.useEffect(() => {
    if (videoRef.current) videoRef.current.muted = muted || quiet
  }, [muted, quiet, volume])

  const onScreen = () => {
    const video = videoRef.current
    const hls = streamRef.current?.hls
    let shown = hls?.playingDate
    if (!shown && video?.getStartDate) {
      // Safari's own player.
      const began = video.getStartDate().getTime()
      if (Number.isFinite(began)) shown = new Date(began + video.currentTime * 1000)
    }
    return { at: shown ? shown.toISOString() : null, behind: Math.max(0, hls?.latency || 0) }
  }
  const clipping = useClip(clip, () => clip.onClip(onScreen()))
  const marking = useMark(mark, onScreen)

  usePlayerKeys({
    onToggle: toggle,
    onMute: toggleMute,
    onTheater,
    fullscreenTarget: wrapRef,
    onClip: clipping.allowed ? clipping.start : undefined,
    onMark: marking.allowed ? marking.start : undefined,
  })

  return (
    <Box
      ref={wrapRef}
      onMouseMove={controls.poke}
      onMouseLeave={controls.hide}
      onClick={choosing ? undefined : toggle}
      className="on-media"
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
      {[setFirst, setSecond].map((ref, slot) => (
        <Box
          key={slot}
          component="video"
          ref={ref}
          playsInline
          aria-hidden={shown !== slot || undefined}
          sx={{
            position: 'absolute',
            inset: 0,
            width: '100%',
            height: '100%',
            objectFit: 'contain',
            // Kept drawn, under the other: a browser may not play a hidden video.
            zIndex: shown === slot ? 1 : 0,
          }}
        />
      ))}
      {waiting && !needsTap && (
        <CircularProgress
          size={44}
          sx={{ position: 'absolute', zIndex: 2, top: '50%', left: '50%', mt: '-22px', ml: '-22px', color: 'rgb(var(--fs-text))' }}
        />
      )}
      {(needsTap || (muted && playing && !quiet)) && (
        <ButtonBase
          onClick={(e) => {
            e.stopPropagation()
            setMuted(false)
            videoRef.current?.play().catch(() => {})
          }}
          sx={{
            position: 'absolute',
            zIndex: 2,
            top: 12,
            right: 12,
            px: '12px',
            height: 32,
            borderRadius: '8px',
            bgcolor: 'rgb(var(--fs-well) / 0.85)',
            color: 'rgb(var(--fs-text))',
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
            zIndex: 2,
            top: 12,
            left: 12,
            px: '12px',
            height: 32,
            gap: '7px',
            borderRadius: '8px',
            bgcolor: 'rgb(var(--fs-card) / 0.82)',
            backdropFilter: 'blur(8px)',
            color: 'rgb(var(--fs-text))',
            fontWeight: 700,
            fontSize: 13,
            opacity: controls.visible ? 1 : 0,
            transition: 'opacity .2s',
            pointerEvents: controls.visible ? 'auto' : 'none',
            '&:hover': { bgcolor: 'rgb(var(--fs-raised) / 0.95)' },
            '& svg': { fontSize: 18 },
          }}
        >
          <VisibilityOffOutlinedIcon /> Hide stream
        </ButtonBase>
      )}
      {quality.note && <PlayerNote busy={quality.note.busy}>{quality.note.text}</PlayerNote>}
      <ControlBar
        visible={controls.visible || clipping.asking || choosing || Boolean(marking.marked)}
        sx={{ zIndex: 3 }}
      >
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
            color: 'rgb(var(--fs-text))',
            fontSize: 12.5,
            fontWeight: 800,
            letterSpacing: '0.04em',
            '&:hover': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.10)' },
          }}
        >
          <Box
            component="span"
            sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: behind ? C.faint : '#FF3B4E' }}
          />
          {behind ? 'GO LIVE' : 'LIVE'}
        </ButtonBase>
        <Box sx={{ flex: 1 }} />
        <MarkButton mark={marking} />
        <ClipButton clip={clipping} tip="Clip the last 90 seconds (c)" />
        <PlayerMenu
          quality={quality}
          lowerDelay={lowLatency && canLowerDelay() ? { on: lowerDelay, onChange: changeLowerDelay } : null}
          open={choosing}
          onOpen={setChoosing}
        />
        {onTheater && <TheaterButton theater={theater} onToggle={onTheater} />}
        <FullscreenButton target={wrapRef} />
      </ControlBar>
    </Box>
  )
}
