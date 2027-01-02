import React from 'react'
import { useNavigate } from 'react-router-dom'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import CircularProgress from '@mui/material/CircularProgress'
import Dialog from '@mui/material/Dialog'
import IconButton from '@mui/material/IconButton'
import CheckIcon from '@mui/icons-material/Check'
import CloseIcon from '@mui/icons-material/Close'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import EditIcon from '@mui/icons-material/Edit'
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline'
import LockIcon from '@mui/icons-material/Lock'
import PauseIcon from '@mui/icons-material/Pause'
import PlayArrowIcon from '@mui/icons-material/PlayArrow'
import ReplayIcon from '@mui/icons-material/Replay'
import VolumeOffIcon from '@mui/icons-material/VolumeOff'
import VolumeUpIcon from '@mui/icons-material/VolumeUp'
import { LiveStreamService } from '../../../services'
import {
  copyToClipboard,
  getPublicWatchUrl,
  getUrl,
  getVideoUrl,
  useMobileFullScreenDialog,
} from '../../../common/utils'
import { fmtBytes } from '../../editor/ui'
import { ChipToggle, Field, SButton, Segmented, TextInput } from '../../settings/SettingsUI'
import GamePicker from '../GamePicker'
import { heatOf } from '../ChatHeat'
import { ControlButton } from '../PlayerChrome'
import { Avatar, LIVE_COLORS as C, clock, stamp } from '../liveUi'
import TrimBar, { MAX_SECONDS, MIN_SECONDS, cutAt, moved } from './TrimBar'

// Making a clip. Over a live room it trims a capture, the last 90 seconds the server put
// by as Clip was pressed; over a saved stream, the few minutes around the moment that was
// playing. Either way it saves a video of its own.

const CAPTURE_SECONDS = 90
const FIRST_LENGTH = 30
// How long a seek may take before a later one replaces it.
const SEEK_PATIENCE_MS = 250
// With less than this loaded past where it is playing, the preview gets the connection to itself.
const AHEAD_SECONDS = 5

const minutes = (seconds) => (seconds === MAX_SECONDS ? '3 min' : `${seconds} s`)

export function DialogHead({ title, sub, phone, onClose, disabled }) {
  return (
    <Box
      sx={{
        display: 'flex',
        alignItems: 'flex-start',
        gap: 1.5,
        p: phone ? '14px 8px 12px 16px' : '20px 16px 16px 24px',
        flexShrink: 0,
      }}
    >
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Box
          component="h2"
          sx={{ m: 0, fontSize: phone ? 18 : 20, fontWeight: 800, letterSpacing: '-0.02em', lineHeight: 1.3 }}
        >
          {title}
        </Box>
        <Box sx={{ fontSize: 13, color: C.muted, mt: '3px', overflowWrap: 'anywhere' }}>{sub}</Box>
      </Box>
      <IconButton aria-label="Close" onClick={onClose} disabled={disabled} sx={{ color: C.muted }}>
        <CloseIcon sx={{ fontSize: 20 }} />
      </IconButton>
    </Box>
  )
}

export function Banner({ children, action }) {
  return (
    <Box
      role="alert"
      sx={{
        display: 'flex',
        alignItems: 'flex-start',
        gap: '10px',
        p: '10px 12px',
        borderRadius: '10px',
        bgcolor: 'rgba(255, 122, 134, 0.09)',
        border: '1px solid rgba(255, 122, 134, 0.38)',
        fontSize: 13,
        lineHeight: 1.5,
        color: 'var(--fs-bad, #FFD0D4)',
      }}
    >
      <ErrorOutlineIcon sx={{ fontSize: 19, color: C.danger, flexShrink: 0 }} />
      <Box sx={{ flex: 1 }}>
        {children}
        {action && <Box sx={{ mt: '8px' }}>{action}</Box>}
      </Box>
    </Box>
  )
}

function TimeField({ label, value, onStep, disabled }) {
  return (
    <Box sx={{ flex: 1, minWidth: 0 }}>
      <Box sx={{ fontSize: 13, fontWeight: 600, color: 'rgb(var(--fs-bright))', mb: '6px' }}>{label}</Box>
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          height: 38,
          pl: '12px',
          pr: '3px',
          borderRadius: '9px',
          border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.16)',
          bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.04)',
          opacity: disabled ? 0.6 : 1,
        }}
      >
        <Box sx={{ flex: 1, fontSize: 14, fontVariantNumeric: 'tabular-nums' }}>{value}</Box>
        {[-1, 1].map((d) => (
          <ButtonBase
            key={d}
            aria-label={`${label} one second ${d < 0 ? 'earlier' : 'later'}`}
            onClick={() => onStep(d)}
            disabled={disabled}
            sx={{
              width: 30,
              height: 30,
              borderRadius: '7px',
              fontSize: 17,
              color: C.muted,
              '&:hover': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.08)', color: 'rgb(var(--fs-text))' },
            }}
          >
            {d < 0 ? '−' : '+'}
          </ButtonBase>
        ))}
      </Box>
    </Box>
  )
}

/** Whether the video has what it needs to go on from where it is. On its last frame that is
 * only the frame. */
const canGoOn = (v) => v.readyState >= (v.currentTime >= v.duration - 0.25 ? 2 : 3)

/** Whether the video has enough loaded past where it is, or all there is to load. */
function comfortable(v) {
  if (!canGoOn(v)) return false
  const t = v.currentTime
  for (let i = 0; i < v.buffered.length; i += 1) {
    if (v.buffered.start(i) <= t + 0.1 && t <= v.buffered.end(i)) {
      return v.buffered.end(i) >= Math.min(v.duration - 0.5, t + AHEAD_SECONDS)
    }
  }
  return false
}

const cutSx = {
  height: 28,
  px: '9px',
  borderRadius: '7px',
  fontFamily: 'inherit',
  fontSize: 12.5,
  fontWeight: 700,
  color: 'rgb(var(--fs-text))',
  whiteSpace: 'nowrap',
  bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.14)',
  '&:hover': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.24)' },
}

/** The video being cut, playing from any moment on the strip (`limits`), not only what the
 * clip will have (`range`). Started inside the range, it stops at the clip's end, to show
 * how the clip ends. `onHungry` is told whether it is short of video to play. */
const Preview = React.forwardRef(function Preview(
  { src, range, limits, label, onTime, onHungry, onCut, phone, capturing, failed, disabled },
  ref,
) {
  const videoRef = React.useRef(null)
  const [playing, setPlaying] = React.useState(false)
  const [waiting, setWaiting] = React.useState(true)
  const [muted, setMuted] = React.useState(false)
  const [time, setTime] = React.useState(range[0])
  const [a] = range
  const latest = React.useRef({})
  latest.current = { range, limits }
  // Where to go once the seek under way is done, so that dragging shows the pictures on the
  // way instead of starting over at each move. One still loading by then is given up on.
  const wanted = React.useRef(null)
  const patience = React.useRef(null)
  React.useEffect(() => () => clearTimeout(patience.current), [])
  const goTo = (t) => {
    wanted.current = null
    clearTimeout(patience.current)
    patience.current = null
    videoRef.current.currentTime = t
  }
  // Playing the clip, rather than what is around it.
  const inClip = React.useRef(true)
  const show = (t) => {
    setTime(t)
    onTime(t)
  }
  const seek = (t) => {
    const v = videoRef.current
    if (!v) return
    const [start, end] = latest.current.range
    inClip.current = t >= start - 0.05 && t < end - 0.05
    if (v.readyState >= 1 && !v.seeking) goTo(t)
    else {
      wanted.current = t
      patience.current ??= setTimeout(() => {
        patience.current = null
        if (wanted.current != null && videoRef.current?.readyState >= 1) goTo(wanted.current)
      }, SEEK_PATIENCE_MS)
    }
    show(t)
  }
  const play = () => {
    const v = videoRef.current
    if (!v) return
    const [start, end] = latest.current.range
    const t = wanted.current ?? v.currentTime
    // At the end of the clip, or of the strip, there is nothing more to play.
    if (Math.abs(t - end) <= 0.1 || t >= latest.current.limits[1] - 0.1) seek(start)
    else inClip.current = t >= start - 0.05 && t < end
    v.play().catch(() => {})
  }
  React.useImperativeHandle(ref, () => ({
    /** Show the frame at `t`, which stops it playing. */
    look(t) {
      videoRef.current?.pause()
      seek(t)
    },
    seek,
    stop: () => videoRef.current?.pause(),
    element: () => videoRef.current,
  }))
  const toggle = () => {
    if (disabled) return
    if (videoRef.current?.paused) play()
    else videoRef.current?.pause()
  }
  const check = (e) => {
    const v = e.currentTarget
    setWaiting(!canGoOn(v))
    onHungry(!comfortable(v))
  }
  const onTimeUpdate = (e) => {
    const v = e.currentTarget
    onHungry(!comfortable(v))
    if (wanted.current != null || v.seeking) return
    const {
      range: [start, end],
      limits: [, last],
    } = latest.current
    if (!v.paused && inClip.current && v.currentTime >= end) {
      v.pause()
      seek(start)
    } else if (!v.paused && v.currentTime >= last) {
      v.pause()
      seek(last)
    } else show(v.currentTime)
  }
  const onSeeked = (e) => {
    if (wanted.current != null) goTo(wanted.current)
    check(e)
  }
  return (
    <Box
      sx={{
        position: 'relative',
        aspectRatio: '16 / 9',
        borderRadius: phone ? 0 : '8px',
        overflow: 'hidden',
        bgcolor: '#000',
        flexShrink: 0,
      }}
    >
      {src && (
        <>
          <Box
            component="video"
            ref={videoRef}
            src={src}
            playsInline
            preload="auto"
            muted={muted}
            onClick={toggle}
            onLoadedMetadata={() => goTo(wanted.current ?? latest.current.range[0])}
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
            onTimeUpdate={onTimeUpdate}
            onSeeked={onSeeked}
            // The file can end a frame before the clip's end.
            onEnded={() => inClip.current && seek(latest.current.range[0])}
            onSeeking={check}
            onWaiting={check}
            onPlaying={check}
            onCanPlay={check}
            onProgress={check}
            sx={{ width: '100%', height: '100%', objectFit: 'contain', display: 'block' }}
          />
          {waiting && (
            <Box
              role="status"
              aria-label="Loading the video"
              sx={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', pointerEvents: 'none' }}
            >
              {/* Not for the moment a seek takes when the video is there already. */}
              <CircularProgress
                size={34}
                sx={{
                  color: 'rgb(var(--fs-text))',
                  '@keyframes clip-wait': { from: { opacity: 0 }, to: { opacity: 1 } },
                  animation: 'clip-wait .2s .35s both',
                }}
              />
            </Box>
          )}
          <Box
            sx={{
              position: 'absolute',
              inset: 'auto 0 0',
              height: 64,
              background: 'linear-gradient(transparent, rgba(0,0,0,0.6))',
              pointerEvents: 'none',
            }}
          />
          <Box
            sx={{
              position: 'absolute',
              left: 8,
              right: 8,
              bottom: 6,
              display: 'flex',
              alignItems: 'center',
              gap: '4px',
            }}
          >
            <ControlButton label={playing ? 'Pause' : 'Play'} onClick={toggle}>
              {playing ? <PauseIcon /> : <PlayArrowIcon />}
            </ControlButton>
            <ControlButton
              label="Play the clip from its start"
              onClick={() => {
                if (disabled) return
                seek(a)
                play()
              }}
            >
              <ReplayIcon />
            </ControlButton>
            <ControlButton label={muted ? 'Unmute' : 'Mute'} onClick={() => setMuted((m) => !m)}>
              {muted ? <VolumeOffIcon /> : <VolumeUpIcon />}
            </ControlButton>
            <Box
              sx={{
                ml: '6px',
                flex: 1,
                fontSize: 13,
                fontWeight: 500,
                fontVariantNumeric: 'tabular-nums',
                textShadow: '0 1px 2px #000',
              }}
            >
              {label(time)}
            </Box>
            <ButtonBase type="button" disabled={disabled} onClick={() => onCut('in', time)} sx={cutSx}>
              Start here
            </ButtonBase>
            <ButtonBase type="button" disabled={disabled} onClick={() => onCut('out', time)} sx={cutSx}>
              End here
            </ButtonBase>
          </Box>
        </>
      )}
      {(capturing || failed) && (
        <Box
          sx={{
            position: 'absolute',
            inset: 0,
            display: 'grid',
            placeItems: 'center',
            bgcolor: 'rgb(var(--fs-card))',
            px: 2,
          }}
          role="status"
        >
          <Box sx={{ textAlign: 'center' }}>
            {failed ? (
              <Box sx={{ fontSize: 14, fontWeight: 600 }}>There is nothing to clip</Box>
            ) : (
              <>
                <CircularProgress size={26} sx={{ color: 'rgb(var(--fs-text))' }} />
                <Box sx={{ fontSize: 14, fontWeight: 600, mt: '12px' }}>Holding on to the last 90 seconds</Box>
                <Box sx={{ fontSize: 13, color: C.muted, mt: '2px' }}>You can name it while this finishes.</Box>
              </>
            )}
          </Box>
        </Box>
      )}
    </Box>
  )
})

/** What the server said, when it is meant to be read, or a line of our own. */
function reason(e, otherwise) {
  const { status, data } = e?.response || {}
  return typeof data === 'string' &&
    data &&
    data.length < 300 &&
    status !== 404 &&
    status < 508 &&
    !data.startsWith('<')
    ? data
    : otherwise
}

/** The new clip, to watch where it was made. `picture`, the frame that was on screen, is
 * there until it loads. */
function SavedVideo({ clip, picture }) {
  const canvasRef = React.useRef(null)
  const [ready, setReady] = React.useState(false)
  const [tries, setTries] = React.useState(0)
  React.useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || !picture) return
    canvas.width = picture.width
    canvas.height = picture.height
    canvas.getContext('2d').drawImage(picture, 0, 0)
  }, [picture])
  const timer = React.useRef(null)
  React.useEffect(() => () => clearTimeout(timer.current), [])
  const fill = { position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'contain', display: 'block' }
  return (
    <Box sx={{ position: 'relative', aspectRatio: '16 / 9', flexShrink: 0, bgcolor: '#000' }}>
      <Box
        component="video"
        src={getVideoUrl(clip.video_id, 'original', '.mp4', tries || undefined)}
        controls
        playsInline
        preload="auto"
        aria-label={clip.title}
        onLoadedData={() => setReady(true)}
        // It is listed a moment before its file can be served.
        onError={() => {
          if (tries < 5) timer.current = setTimeout(() => setTries(tries + 1), 1000)
        }}
        sx={fill}
      />
      {!ready && picture && <Box component="canvas" ref={canvasRef} sx={{ ...fill, pointerEvents: 'none' }} />}
      {!ready && (
        <Box
          sx={{
            position: 'absolute',
            right: 12,
            top: 12,
            px: '7px',
            height: 22,
            display: 'flex',
            alignItems: 'center',
            borderRadius: '5px',
            bgcolor: 'rgb(var(--fs-well) / 0.85)',
            fontSize: 12.5,
            fontWeight: 800,
            fontFamily: 'monospace',
          }}
        >
          {stamp(Math.round(clip.duration)).slice(3)}
        </Box>
      )}
    </Box>
  )
}

function Saved({ clip, picture, phone, backLabel, onClose }) {
  const navigate = useNavigate()
  const [copied, setCopied] = React.useState(false)
  const url = `${getPublicWatchUrl()}${clip.video_id}`
  const tall = phone ? { height: 42 } : undefined
  return (
    <>
      <SavedVideo clip={clip} picture={picture} />
      <Box
        sx={{
          p: phone ? '18px 16px 20px' : '18px 24px 22px',
          flex: phone ? 1 : 'none',
          display: 'flex',
          flexDirection: 'column',
          gap: '18px',
        }}
      >
        <Box sx={{ display: 'flex', gap: '12px', alignItems: 'center' }}>
          <Box
            sx={{
              width: 36,
              height: 36,
              borderRadius: '50%',
              bgcolor: 'rgb(var(--fs-text))',
              color: 'rgb(var(--fs-panel))',
              display: 'grid',
              placeItems: 'center',
              flexShrink: 0,
            }}
          >
            <CheckIcon sx={{ fontSize: 22 }} />
          </Box>
          <Box sx={{ minWidth: 0 }} role="status">
            <Box component="h2" sx={{ m: 0, fontSize: 19, fontWeight: 800, letterSpacing: '-0.02em' }}>
              Clip saved
            </Box>
            <Box sx={{ fontSize: 13.5, color: C.muted, overflowWrap: 'anywhere' }}>
              “{clip.title}” is in your videos.
            </Box>
          </Box>
        </Box>
        <Box
          sx={{
            height: 42,
            display: 'flex',
            alignItems: 'center',
            gap: '6px',
            pl: '14px',
            pr: '8px',
            borderRadius: '8px',
            border: `1px solid ${C.border}`,
            bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.02)',
          }}
        >
          <Box
            sx={{
              flex: 1,
              minWidth: 0,
              fontFamily: 'Consolas, Menlo, Monaco, monospace',
              fontSize: 12.5,
              color: 'rgb(var(--fs-soft))',
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
            }}
          >
            {url}
          </Box>
          <IconButton
            size="small"
            aria-label={copied ? 'Copied' : 'Copy link'}
            onClick={() => {
              copyToClipboard(url)
              setCopied(true)
              setTimeout(() => setCopied(false), 1500)
            }}
            sx={{ color: C.muted, '&:hover': { color: 'rgb(var(--fs-text))' } }}
          >
            {copied ? <CheckIcon sx={{ fontSize: 17 }} /> : <ContentCopyIcon sx={{ fontSize: 17 }} />}
          </IconButton>
        </Box>
        {phone && <Box sx={{ flex: 1 }} />}
        <Box sx={{ display: 'flex', gap: '8px', flexDirection: phone ? 'column-reverse' : 'row' }}>
          <SButton variant="ghost" onClick={onClose} sx={tall}>
            {backLabel}
          </SButton>
          {!phone && <Box sx={{ flex: 1 }} />}
          {clip.can_edit && (
            <SButton startIcon={<EditIcon />} onClick={() => navigate(`/edit/${clip.video_id}`)} sx={tall}>
              Edit
            </SButton>
          )}
          <SButton variant="primary" autoFocus onClick={() => navigate(`/watch/${clip.video_id}`)} sx={tall}>
            Watch clip
          </SButton>
        </Box>
      </Box>
    </>
  )
}

/** The dialog's body. `capture` is the promise of a live capture; `vod` the saved stream
 * and `at` where it was playing. */
function Clipper({ phone, capture, vod, at, token, stream, messages, onSaved, onClose, onBusy }) {
  const live = Boolean(capture)
  const navigate = useNavigate()
  // Seconds in the video being cut: the capture, or the whole saved stream.
  const [held, setHeld] = React.useState(null)
  const total = live ? held?.duration || CAPTURE_SECONDS : vod.duration || 0
  // On a phone the strip covers two minutes, so the handles stay easy to grab, and widens
  // for a longer clip.
  const [wide, setWide] = React.useState(!phone)
  const span = live ? total : Math.min(total, wide ? 240 : 120)
  const fit = React.useCallback((t, size) => Math.min(Math.max(0, t), Math.max(0, total - size)), [total])
  const [from, setFrom] = React.useState(() => (live ? 0 : fit(at - span * 0.625, span)))
  const [range, setRange] = React.useState(() => {
    if (live) return [CAPTURE_SECONDS - FIRST_LENGTH, CAPTURE_SECONDS]
    // Pressed just after it happened, so mostly what came before.
    const end = Math.min(total, Math.max(at + 5, FIRST_LENGTH))
    return [Math.max(0, end - FIRST_LENGTH), end]
  })
  const [title, setTitle] = React.useState('')
  const [game, setGame] = React.useState({ name: stream.game?.name || '', game_id: stream.game?.id || null })
  const [who, setWho] = React.useState(stream.private ? 'private' : 'public')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState(null)
  const [lost, setLost] = React.useState(false)
  const [free, setFree] = React.useState(null)
  const [now, setNow] = React.useState(null)
  // Nothing else is downloaded while the preview is short of video.
  const [hungry, setHungry] = React.useState(true)
  const preview = React.useRef(null)

  React.useEffect(() => {
    LiveStreamService.clipRoom()
      .then((r) => setFree(r.data.free_bytes))
      .catch(() => {})
  }, [])

  React.useEffect(() => {
    if (!capture) return undefined
    let gone = false
    capture
      .then((r) => {
        if (gone) return
        setHeld(r.data)
        setRange([Math.max(0, r.data.duration - FIRST_LENGTH), r.data.duration])
      })
      .catch((e) => {
        if (gone) return
        setLost(true)
        setError({ text: reason(e, 'The last moments couldn’t be captured. Close this and try again.') })
      })
    return () => {
      gone = true
    }
  }, [capture])

  const src = live
    ? held && `${getUrl()}${held.video_url}`
    : `${getUrl()}${vod.video_url}${vod.video_url.includes('?') ? '&' : '?'}for=clip`
  const capturing = live && !held && !lost
  const [a, b] = range
  const length = b - a
  const perSecond = live ? held && held.size / held.duration : vod.duration && vod.file_size / vod.duration
  const size = perSecond ? perSecond * length : null
  const full = free != null && size != null && size > free
  const change = (next, part) => {
    setRange(next)
    preview.current?.look(part === 'out' ? Math.max(next[0], next[1] - 0.05) : next[0])
  }
  const limits = live ? [0, total] : [from, from + span]
  const step = (side) => (d) => change(moved(range, side, (side === 'in' ? a : b) + d, limits), side)
  const cut = (side, t) => setRange(cutAt(range, side, t, limits))
  const preset = (seconds) => {
    let [start, room] = [from, span]
    if (!live && seconds > span) {
      room = Math.min(total, 240)
      start = fit(from - (room - span) / 2, room)
      setWide(true)
      setFrom(start)
    }
    const end = Math.min(start + room, Math.max(b, start + seconds))
    change([Math.max(start, end - seconds), end], 'in')
  }
  const shift = (direction) => {
    const start = fit(from + direction * (span / 4), span)
    const by = start - from
    setFrom(start)
    change([a + by, b + by], 'move')
  }
  const times = live ? held?.chat : messages
  const bars = phone ? 60 : 110
  const heat = React.useMemo(() => heatOf(times, from, span, bars), [times, from, span, bars])
  const show = (t) => (live ? `-${clock(Math.round(total - t))}` : clock(Math.round(t)))

  const save = async (e) => {
    e?.preventDefault()
    if (busy || capturing || lost || full) return
    setBusy(true)
    onBusy(true)
    setError(null)
    preview.current?.stop()
    const body = {
      start: a,
      end: b,
      title: title.trim(),
      game: game.name,
      game_id: game.game_id,
      private: who === 'private',
    }
    try {
      const r = live
        ? await LiveStreamService.clipCapture(held.id, body)
        : await LiveStreamService.clipVod(vod.id, body, token)
      onSaved(r.data, pictureOf(preview.current?.element()))
    } catch (err) {
      setError({
        text: reason(err, 'The clip couldn’t be saved. Your choices are still here, so try again.'),
        room: [413, 507].includes(err.response?.status),
      })
    } finally {
      setBusy(false)
      onBusy(false)
    }
  }

  const host = stream.streamer?.name || 'the streamer'
  const alert = full
    ? {
        text: `This clip is about ${fmtBytes(size)} and you have ${free > 0 ? fmtBytes(free) : 'nothing'} left. Shorten it, or free up some space.`,
        room: true,
      }
    : error
  const banner = alert && (
    <Banner
      action={
        alert.room && (
          <SButton size="sm" onClick={() => navigate('/videos')}>
            Open your videos
          </SButton>
        )
      }
    >
      {alert.text}
    </Banner>
  )

  const video = (
    <Preview
      ref={preview}
      src={src}
      range={range}
      limits={limits}
      label={show}
      onTime={setNow}
      onHungry={setHungry}
      onCut={cut}
      phone={phone}
      capturing={capturing}
      failed={lost}
      disabled={busy}
    />
  )
  const trim = (
    <Box sx={{ opacity: capturing || lost ? 0.35 : 1, pointerEvents: capturing || lost ? 'none' : 'auto' }}>
      <TrimBar
        src={src}
        strip={live && held?.strip ? { ...held.strip, url: `${getUrl()}${held.strip.url}` } : null}
        hold={hungry}
        from={from}
        span={span}
        range={range}
        onRange={change}
        playhead={capturing || lost ? null : (now ?? a)}
        onSeek={(t) => preview.current?.seek(t)}
        heat={heat}
        phone={phone}
        disabled={busy || capturing || lost}
        captions={
          live
            ? [`${Math.min(90, Math.round(total))} seconds ago`, 'When you pressed Clip']
            : [clock(from), clock(from + span)]
        }
        onShift={live ? undefined : shift}
        canShift={(d) => (d < 0 ? from > 0.5 : from + span < total - 0.5)}
      />
      <Box sx={{ display: 'flex', gap: '12px', mt: '14px', alignItems: 'flex-end', flexWrap: 'wrap' }}>
        <Box sx={{ display: 'flex', gap: '12px', flex: phone ? '1 1 100%' : '0 1 300px' }}>
          <TimeField label="Start" value={show(a)} onStep={step('in')} disabled={busy} />
          <TimeField label="End" value={show(b)} onStep={step('out')} disabled={busy} />
        </Box>
        <Box sx={{ display: 'flex', gap: '6px', height: 38, alignItems: 'center', ml: phone ? 0 : 'auto' }}>
          {(live ? [15, 30, 60, 90] : [15, 30, 60, 180])
            .filter((s) => s <= total + 1)
            .map((s) => (
              <ChipToggle
                key={s}
                selected={Math.round(length) === s}
                disabled={busy}
                onClick={() => preset(Math.min(s, total))}
              >
                {minutes(s)}
              </ChipToggle>
            ))}
        </Box>
      </Box>
    </Box>
  )

  const visibility = stream.private ? (
    <Box component="span" sx={{ display: 'flex', gap: '6px' }}>
      <LockIcon sx={{ fontSize: 15, mt: '2px' }} />
      {stream.streamer?.name ? `${stream.streamer.name}’s` : 'This'} room is private, so clips from it are too. Only
      people with the link can watch.
    </Box>
  ) : who === 'private' ? (
    'Only people with the link can watch.'
  ) : (
    `Shows on the public feed${game.name ? ` and the ${game.name} page` : ''}.`
  )
  const form = (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: '16px', flex: 1 }}>
      <Field label="Title" htmlFor="clip-title">
        <TextInput
          id="clip-title"
          value={title}
          autoFocus={!phone}
          disabled={busy}
          maxLength={256}
          placeholder={stream.title}
          onChange={(e) => setTitle(e.target.value)}
        />
      </Field>
      <Field label="Game">
        <Box sx={busy ? { opacity: 0.6, pointerEvents: 'none' } : undefined}>
          <GamePicker value={game} onChange={setGame} />
        </Box>
      </Field>
      <Field label="Visibility" hint={visibility}>
        <Segmented
          fullWidth
          label="Visibility"
          value={who}
          onChange={setWho}
          options={[
            { value: 'public', label: 'Public feed', disabled: stream.private || busy },
            { value: 'private', label: 'Private', disabled: busy },
          ]}
        />
      </Field>
      <Box
        sx={{
          display: 'flex',
          gap: '10px',
          alignItems: 'center',
          mt: 'auto',
          p: '10px 12px',
          borderRadius: '10px',
          bgcolor: C.chat,
          border: `1px solid ${C.rowBorder}`,
        }}
      >
        <Avatar name={host} src={stream.streamer?.avatar_url} size={28} />
        <Box sx={{ fontSize: 12.5, lineHeight: 1.5, color: C.muted }}>
          {stream.mine ? (
            'Saved to your videos, as a clip of your stream.'
          ) : (
            <>
              Saved to your videos and credited to{' '}
              <Box component="b" sx={{ color: 'rgb(var(--fs-text))', fontWeight: 600 }}>
                {host}
              </Box>
              , who can delete clips of their streams.
            </>
          )}
        </Box>
      </Box>
    </Box>
  )

  return (
    <Box
      component="form"
      onSubmit={save}
      sx={{ display: 'flex', flexDirection: 'column', minHeight: 0, flex: phone ? 1 : 'initial' }}
    >
      <DialogHead
        phone={phone}
        onClose={onClose}
        disabled={busy}
        title={live ? 'Clip the stream' : 'Clip this moment'}
        sub={
          !live
            ? `From “${stream.title}”. Up to 3 minutes.`
            : `The last 90 seconds of what you saw.${phone ? '' : ' The stream keeps playing behind this, muted.'}`
        }
      />
      {phone ? (
        <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
          {video}
          <Box sx={{ p: '14px 16px 20px', display: 'flex', flexDirection: 'column', gap: '18px' }}>
            {banner}
            {trim}
            {form}
          </Box>
        </Box>
      ) : (
        <Box
          sx={{
            display: 'grid',
            gridTemplateColumns: 'minmax(0, 1fr) 300px',
            gap: '24px',
            px: '24px',
            pb: '22px',
            minHeight: 0,
            overflowY: 'auto',
            // Two columns need the width; beside each other they'd be too narrow to use.
            '@media (max-width: 760px)': { gridTemplateColumns: 'minmax(0, 1fr)' },
          }}
        >
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            {video}
            {trim}
          </Box>
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            {banner}
            {form}
          </Box>
        </Box>
      )}
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: 1,
          p: phone ? '12px 16px' : '14px 24px',
          borderTop: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
          flexShrink: 0,
        }}
      >
        <Box sx={{ flex: 1, minWidth: 0, fontSize: 13, color: C.muted }}>
          {!capturing && !lost && (
            <>
              <Box component="b" sx={{ color: 'rgb(var(--fs-text))', fontWeight: 700, fontVariantNumeric: 'tabular-nums' }}>
                {clock(Math.round(length))}
              </Box>
              {phone ? '' : ' long'}
              {size ? `${phone ? ' · ' : ', about '}${fmtBytes(size)}` : ''}
            </>
          )}
        </Box>
        {!phone && (
          <SButton variant="ghost" type="button" disabled={busy} onClick={onClose}>
            Cancel
          </SButton>
        )}
        <SButton
          variant="primary"
          type="submit"
          disabled={busy || capturing || lost || full || length < MIN_SECONDS - 0.5}
          startIcon={busy ? <CircularProgress size={14} sx={{ color: 'rgb(var(--fs-text))' }} /> : undefined}
          sx={phone ? { height: 42, px: '22px', fontSize: 14 } : undefined}
        >
          {busy ? 'Saving…' : error && !lost ? 'Try again' : 'Save clip'}
        </SButton>
      </Box>
    </Box>
  )
}

/** The frame on screen, kept for the saved dialog: the new video's own poster is still
 * being made. */
function pictureOf(video) {
  if (!video?.videoWidth || video.readyState < 2) return null
  const canvas = document.createElement('canvas')
  canvas.width = Math.min(1280, video.videoWidth)
  canvas.height = Math.round((canvas.width * video.videoHeight) / video.videoWidth)
  canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height)
  return canvas
}

/** Clip a live room (`capture`, the promise of what the server put by) or a saved stream
 * (`vod` and `at`). `stream` is {title, game, streamer, private, mine}. */
export default function ClipDialog({ open, onClose, onMade, capture, ...rest }) {
  const { fullScreen, PaperProps } = useMobileFullScreenDialog()
  const [saved, setSaved] = React.useState(null)
  const [busy, setBusy] = React.useState(false)
  React.useEffect(() => {
    if (open) setSaved(null)
  }, [open])
  const close = () => {
    if (busy) return
    // Nobody will come back for it.
    if (!saved) capture?.then((r) => LiveStreamService.dropCapture(r.data.id)).catch(() => {})
    onClose()
  }
  return (
    <Dialog
      open={open}
      onClose={close}
      fullScreen={fullScreen}
      maxWidth={false}
      aria-label={saved ? 'Clip saved' : 'Clip'}
      PaperProps={{
        sx: {
          ...PaperProps.sx,
          color: 'rgb(var(--fs-text))',
          backgroundImage: 'none',
          overflow: 'hidden',
          ...(!fullScreen && { width: saved ? 480 : 964, maxHeight: 'calc(100% - 32px)', m: 2 }),
        },
      }}
    >
      {saved ? (
        <Saved {...saved} phone={fullScreen} backLabel="Back to the stream" onClose={close} />
      ) : (
        open && (
          <Clipper
            phone={fullScreen}
            capture={capture}
            onClose={close}
            onBusy={setBusy}
            onSaved={(clip, picture) => {
              setSaved({ clip, picture })
              onMade?.(clip)
            }}
            {...rest}
          />
        )
      )}
    </Dialog>
  )
}
