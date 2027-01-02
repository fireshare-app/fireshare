import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft'
import ChevronRightIcon from '@mui/icons-material/ChevronRight'
import ChatHeat from '../ChatHeat'
import { LIVE_COLORS as C, clock } from '../liveUi'

export const MIN_SECONDS = 5
export const MAX_SECONDS = 180

/** The range with its start or end moved to `t`, kept inside the strip and between the
 * shortest and longest clip. */
export function moved([a, b], side, t, [lo, hi]) {
  return side === 'in'
    ? [Math.max(lo, b - MAX_SECONDS, Math.min(t, b - MIN_SECONDS)), b]
    : [a, Math.min(hi, a + MAX_SECONDS, Math.max(t, a + MIN_SECONDS))]
}

/** The range with its start or end put at `t`, the moment on screen. The other end stays
 * where it is when that leaves a clip that is neither too short nor too long. */
export function cutAt([a, b], side, t, [lo, hi]) {
  const length = Math.max(MIN_SECONDS, b - a)
  if (side === 'in') {
    const start = Math.max(lo, Math.min(t, hi - MIN_SECONDS))
    const end = b - start < MIN_SECONDS ? start + length : Math.min(b, start + MAX_SECONDS)
    return [start, Math.min(hi, end)]
  }
  const end = Math.min(hi, Math.max(t, lo + MIN_SECONDS))
  const start = end - a < MIN_SECONDS ? end - length : Math.max(a, end - MAX_SECONDS)
  return [Math.max(lo, start), end]
}

/** The strip's pictures from the one image the server made of the whole video: {url,
 * frames}, that many side by side. */
function StripImage({ strip, count, onFail }) {
  const [shown, setShown] = React.useState(false)
  return Array.from({ length: count }, (_, i) => {
    const frame = Math.floor(((i + 0.5) / count) * strip.frames)
    return (
      <Box key={i} sx={{ position: 'relative', flex: 1, minWidth: 0, height: '100%', overflow: 'hidden' }}>
        <Box
          component="img"
          src={strip.url}
          alt=""
          draggable={false}
          onLoad={i === 0 ? () => setShown(true) : undefined}
          onError={i === 0 ? onFail : undefined}
          sx={{
            position: 'absolute',
            top: 0,
            left: '50%',
            height: '100%',
            width: 'auto',
            maxWidth: 'none',
            transform: `translateX(-${((frame + 0.5) / strip.frames) * 100}%)`,
            opacity: shown ? 1 : 0,
            transition: 'opacity .2s',
          }}
        />
      </Box>
    )
  })
}

/** The strip's pictures, drawn one after the other from a copy of the video nobody sees.
 * That copy is a second download of the same video, and the one being played comes first:
 * it is opened once `hold` is let go, and draws no further picture while it is set. */
function Filmstrip({ src, from, span, count, hold }) {
  const canvases = React.useRef([])
  const video = React.useRef(null)
  const holding = React.useRef(hold)
  // The next picture, where it was stopped for `hold`.
  const parked = React.useRef(null)
  const [open, setOpen] = React.useState(!hold)
  React.useEffect(() => {
    holding.current = hold
    if (hold) return
    setOpen(true)
    const go = parked.current
    parked.current = null
    go?.()
  }, [hold])
  React.useEffect(() => {
    if (!open || !src) return undefined
    const v = document.createElement('video')
    Object.assign(v, { muted: true, playsInline: true, preload: 'metadata', src })
    video.current = v
    return () => {
      v.removeAttribute('src')
      v.load()
      video.current = null
    }
  }, [src, open])
  React.useEffect(() => {
    const v = video.current
    if (!v || !src) return undefined
    let i = 0
    const next = () => {
      if (i >= count) return
      if (holding.current) {
        parked.current = next
        return
      }
      const at = from + ((i + 0.5) / count) * span
      v.currentTime = Number.isFinite(v.duration) ? Math.min(at, Math.max(0, v.duration - 0.1)) : at
    }
    const draw = () => {
      const canvas = canvases.current[i]
      if (canvas && v.videoWidth) {
        // The picture fills its slot, as object-fit: cover would.
        const box = { w: canvas.clientWidth || 60, h: canvas.clientHeight || 56 }
        const scale = Math.min(2, window.devicePixelRatio || 1)
        canvas.width = box.w * scale
        canvas.height = box.h * scale
        const k = Math.max(canvas.width / v.videoWidth, canvas.height / v.videoHeight)
        const [w, h] = [v.videoWidth * k, v.videoHeight * k]
        canvas.getContext('2d').drawImage(v, (canvas.width - w) / 2, (canvas.height - h) / 2, w, h)
      }
      i += 1
      next()
    }
    const ready = () => next()
    v.addEventListener('seeked', draw)
    if (v.readyState >= 1) next()
    else v.addEventListener('loadedmetadata', ready, { once: true })
    return () => {
      parked.current = null
      v.removeEventListener('seeked', draw)
      v.removeEventListener('loadedmetadata', ready)
    }
  }, [src, open, from, span, count])
  return Array.from({ length: count }, (_, i) => (
    <Box
      key={i}
      component="canvas"
      ref={(el) => {
        canvases.current[i] = el
      }}
      sx={{ flex: 1, minWidth: 0, width: 0, height: '100%', display: 'block' }}
    />
  ))
}

/** The filmstrip with two handles and a playhead. Press or drag anywhere on it to see that
 * moment, drag a handle to trim, or the grip under the range to slide it; the arrow keys
 * move whichever has focus a second at a time. Every time is in seconds of the video; the
 * strip shows `span` of them starting at `from`. `strip` is the server's picture of the
 * whole video, where it has one; without it the pictures are drawn from `src`, except
 * while `hold` is set. */
export default function TrimBar({
  src,
  strip,
  hold,
  from,
  span,
  range,
  onRange,
  playhead,
  onSeek,
  heat,
  phone,
  disabled,
  captions,
  onShift,
  canShift,
}) {
  const ref = React.useRef(null)
  const headRef = React.useRef(null)
  const [noStrip, setNoStrip] = React.useState(false)
  const [a, b] = range
  const limits = [from, from + span]
  const pct = (t) => `${Math.min(100, Math.max(0, ((t - from) / span) * 100))}%`
  const drag = (part) => (e) => {
    if (disabled || e.button > 0) return
    e.preventDefault()
    e.stopPropagation()
    const el = e.currentTarget
    el.setPointerCapture(e.pointerId)
    el.focus?.()
    const { width } = ref.current.getBoundingClientRect()
    const x0 = e.clientX
    const move = (ev) => {
      const d = ((ev.clientX - x0) / width) * span
      if (part === 'move') {
        const k = Math.min(Math.max(d, limits[0] - a), limits[1] - b)
        onRange([a + k, b + k], 'move')
      } else onRange(moved([a, b], part, (part === 'in' ? a : b) + d, limits), part)
    }
    const up = () => {
      el.removeEventListener('pointermove', move)
      el.removeEventListener('pointerup', up)
      el.removeEventListener('pointercancel', up)
    }
    el.addEventListener('pointermove', move)
    el.addEventListener('pointerup', up)
    el.addEventListener('pointercancel', up)
  }
  const scrub = (e) => {
    if (disabled || e.button > 0) return
    e.preventDefault()
    const el = e.currentTarget
    el.setPointerCapture(e.pointerId)
    headRef.current?.focus({ preventScroll: true })
    const { left, width } = el.getBoundingClientRect()
    const to = (ev) => onSeek(from + Math.min(1, Math.max(0, (ev.clientX - left) / width)) * span)
    to(e)
    const up = () => {
      el.removeEventListener('pointermove', to)
      el.removeEventListener('pointerup', up)
      el.removeEventListener('pointercancel', up)
    }
    el.addEventListener('pointermove', to)
    el.addEventListener('pointerup', up)
    el.addEventListener('pointercancel', up)
  }
  const steps = (e) => {
    const step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key]
    if (!step || disabled) return 0
    e.preventDefault()
    return step * (e.shiftKey ? 5 : 1)
  }
  const onKey = (side) => (e) => {
    const by = steps(e)
    if (by) onRange(moved([a, b], side, (side === 'in' ? a : b) + by, limits), side)
  }
  const onHeadKey = (e) => {
    const by = steps(e)
    if (by) onSeek(Math.min(limits[1], Math.max(limits[0], playhead + by)))
  }
  const handle = (side) => (
    <Box
      role="slider"
      tabIndex={disabled ? -1 : 0}
      aria-label={side === 'in' ? 'Start of the clip' : 'End of the clip'}
      aria-valuemin={Math.round(limits[0])}
      aria-valuemax={Math.round(limits[1])}
      aria-valuenow={Math.round(side === 'in' ? a : b)}
      aria-valuetext={clock(side === 'in' ? a : b)}
      onPointerDown={drag(side)}
      onKeyDown={onKey(side)}
      sx={{
        position: 'absolute',
        top: 0,
        bottom: 0,
        [side === 'in' ? 'left' : 'right']: -7,
        width: 14,
        cursor: 'ew-resize',
        touchAction: 'none',
        pointerEvents: 'auto',
        bgcolor: 'rgb(var(--fs-text))',
        borderRadius: side === 'in' ? '6px 0 0 6px' : '0 6px 6px 0',
        display: 'grid',
        placeItems: 'center',
        '&::after': { content: '""', width: 2, height: 18, borderRadius: 1, bgcolor: 'rgb(var(--fs-panel) / 0.4)' },
        // Easier to grab with a finger than it looks.
        '&::before': { content: '""', position: 'absolute', inset: '0 -8px' },
        '&:focus-visible': { outline: '2px solid rgb(var(--fs-accent))', outlineOffset: 2 },
      }}
    />
  )
  const edge = (label, Icon, direction) => (
    <ButtonBase
      aria-label={label}
      disabled={disabled || !canShift?.(direction)}
      onClick={() => onShift(direction)}
      sx={{
        width: 28,
        height: 56,
        flexShrink: 0,
        borderRadius: '6px',
        color: C.muted,
        bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.05)',
        '&:hover': { color: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.1)' },
        '&.Mui-disabled': { opacity: 0.4 },
      }}
    >
      <Icon sx={{ fontSize: 20 }} />
    </ButtonBase>
  )
  const side = onShift ? '43px' : '7px'
  return (
    <Box sx={{ opacity: disabled ? 0.55 : 1 }}>
      <Box sx={{ mx: side, mb: '4px', height: 14 }} title={heat ? 'How busy chat was' : undefined}>
        <ChatHeat values={heat} height={14} />
      </Box>
      <Box sx={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
        {onShift && edge('Earlier in the stream', ChevronLeftIcon, -1)}
        <Box
          ref={ref}
          onPointerDown={scrub}
          sx={{
            position: 'relative',
            flex: 1,
            height: 56,
            mx: '7px',
            userSelect: 'none',
            cursor: disabled ? 'default' : 'pointer',
            touchAction: 'none',
          }}
        >
          <Box
            sx={{
              position: 'absolute',
              inset: 0,
              display: 'flex',
              borderRadius: '6px',
              overflow: 'hidden',
              bgcolor: 'rgb(var(--fs-card))',
            }}
          >
            {strip && !noStrip ? (
              <StripImage strip={strip} count={phone ? 7 : 12} onFail={() => setNoStrip(true)} />
            ) : (
              src && <Filmstrip src={src} from={from} span={span} count={phone ? 7 : 12} hold={hold} />
            )}
          </Box>
          <Box
            sx={{
              position: 'absolute',
              inset: 0,
              right: 'auto',
              width: pct(a),
              bgcolor: 'rgb(var(--fs-well) / 0.74)',
              borderRadius: '6px 0 0 6px',
            }}
          />
          <Box
            sx={{
              position: 'absolute',
              inset: 0,
              left: pct(b),
              bgcolor: 'rgb(var(--fs-well) / 0.74)',
              borderRadius: '0 6px 6px 0',
            }}
          />
          <Box
            sx={{
              position: 'absolute',
              top: 0,
              bottom: 0,
              left: pct(a),
              width: `${((b - a) / span) * 100}%`,
              boxShadow: 'inset 0 3px 0 rgb(var(--fs-text)), inset 0 -3px 0 rgb(var(--fs-text))',
              // Pressing inside the range seeks, as it does anywhere on the strip.
              pointerEvents: 'none',
            }}
          >
            {handle('in')}
            {handle('out')}
            <Box
              title="Drag to move the whole range"
              onPointerDown={drag('move')}
              sx={{
                position: 'absolute',
                bottom: -5,
                left: '50%',
                transform: 'translateX(-50%)',
                width: 36,
                height: 10,
                borderRadius: '5px',
                bgcolor: 'rgb(var(--fs-text))',
                display: 'grid',
                placeItems: 'center',
                pointerEvents: 'auto',
                cursor: 'grab',
                touchAction: 'none',
                '&:active': { cursor: 'grabbing' },
                '&::after': {
                  content: '""',
                  width: 14,
                  height: 2,
                  borderRadius: 1,
                  bgcolor: 'rgb(var(--fs-panel) / 0.4)',
                },
                '&::before': { content: '""', position: 'absolute', inset: '-4px -6px -8px' },
              }}
            />
          </Box>
          {playhead != null && (
            <Box
              ref={headRef}
              role="slider"
              tabIndex={disabled ? -1 : 0}
              aria-label="Moment on screen"
              aria-valuemin={Math.round(limits[0])}
              aria-valuemax={Math.round(limits[1])}
              aria-valuenow={Math.round(playhead)}
              aria-valuetext={clock(playhead)}
              onKeyDown={onHeadKey}
              sx={{
                position: 'absolute',
                top: -5,
                bottom: -2,
                left: pct(playhead),
                width: 2,
                ml: '-1px',
                bgcolor: 'rgb(var(--fs-accent))',
                boxShadow: '0 0 0 1px #00000066',
                outline: 0,
                // The handle it may be over can still be taken hold of.
                pointerEvents: 'none',
                '&::before': {
                  content: '""',
                  position: 'absolute',
                  top: -4,
                  left: -4,
                  width: 10,
                  height: 10,
                  borderRadius: '50%',
                  bgcolor: 'rgb(var(--fs-accent))',
                  boxShadow: '0 0 0 1px #00000066',
                },
                '&:focus-visible::before': { boxShadow: '0 0 0 3px rgb(var(--fs-link) / 0.533)' },
              }}
            />
          )}
        </Box>
        {onShift && edge('Later in the stream', ChevronRightIcon, 1)}
      </Box>
      <Box
        sx={{
          display: 'flex',
          justifyContent: 'space-between',
          height: 18,
          mt: '6px',
          mx: side,
          fontSize: 11.5,
          color: C.faint,
          fontVariantNumeric: 'tabular-nums',
        }}
      >
        <span>{captions[0]}</span>
        <span>{captions[1]}</span>
      </Box>
    </Box>
  )
}
