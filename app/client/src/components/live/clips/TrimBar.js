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

/** The strip's pictures, drawn one after the other from a copy of the video nobody sees.
 * Drawn here rather than on the server: the browser is playing this file already. */
function Filmstrip({ src, from, span, count }) {
  const canvases = React.useRef([])
  const video = React.useRef(null)
  React.useEffect(() => {
    const v = document.createElement('video')
    Object.assign(v, { muted: true, playsInline: true, preload: 'auto', src })
    video.current = v
    return () => {
      v.removeAttribute('src')
      v.load()
      video.current = null
    }
  }, [src])
  React.useEffect(() => {
    const v = video.current
    if (!v || !src) return undefined
    let i = 0
    const next = () => {
      if (i >= count) return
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
      v.removeEventListener('seeked', draw)
      v.removeEventListener('loadedmetadata', ready)
    }
  }, [src, from, span, count])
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

/** The filmstrip with two handles. Drag a handle to trim, or the middle to slide the
 * range; the arrow keys move a handle a second at a time. Every time is in seconds of the
 * video; the strip shows `span` of them starting at `from`. */
export default function TrimBar({
  src,
  from,
  span,
  range,
  onRange,
  playhead,
  heat,
  phone,
  disabled,
  captions,
  onShift,
  canShift,
}) {
  const ref = React.useRef(null)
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
  const onKey = (side) => (e) => {
    const step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key]
    if (!step || disabled) return
    e.preventDefault()
    onRange(moved([a, b], side, (side === 'in' ? a : b) + step * (e.shiftKey ? 5 : 1), limits), side)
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
        bgcolor: '#fff',
        borderRadius: side === 'in' ? '6px 0 0 6px' : '0 6px 6px 0',
        display: 'grid',
        placeItems: 'center',
        '&::after': { content: '""', width: 2, height: 18, borderRadius: 1, bgcolor: '#04122366' },
        // Easier to grab with a finger than it looks.
        '&::before': { content: '""', position: 'absolute', inset: '0 -8px' },
        '&:focus-visible': { outline: '2px solid #3399FF', outlineOffset: 2 },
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
        bgcolor: 'rgba(255,255,255,0.05)',
        '&:hover': { color: '#fff', bgcolor: 'rgba(255,255,255,0.1)' },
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
        <Box ref={ref} sx={{ position: 'relative', flex: 1, height: 56, mx: '7px', userSelect: 'none' }}>
          <Box
            sx={{
              position: 'absolute',
              inset: 0,
              display: 'flex',
              borderRadius: '6px',
              overflow: 'hidden',
              bgcolor: '#0A1929',
            }}
          >
            {src && <Filmstrip src={src} from={from} span={span} count={phone ? 7 : 12} />}
          </Box>
          <Box
            sx={{
              position: 'absolute',
              inset: 0,
              right: 'auto',
              width: pct(a),
              bgcolor: 'rgba(2,13,26,0.74)',
              borderRadius: '6px 0 0 6px',
            }}
          />
          <Box
            sx={{
              position: 'absolute',
              inset: 0,
              left: pct(b),
              bgcolor: 'rgba(2,13,26,0.74)',
              borderRadius: '0 6px 6px 0',
            }}
          />
          <Box
            onPointerDown={drag('move')}
            sx={{
              position: 'absolute',
              top: 0,
              bottom: 0,
              left: pct(a),
              width: `${((b - a) / span) * 100}%`,
              cursor: 'grab',
              touchAction: 'none',
              boxShadow: 'inset 0 3px 0 #fff, inset 0 -3px 0 #fff',
              '&:active': { cursor: 'grabbing' },
            }}
          >
            {playhead != null && (
              <Box
                sx={{
                  position: 'absolute',
                  top: 3,
                  bottom: 3,
                  left: `${playhead * 100}%`,
                  width: 2,
                  ml: '-1px',
                  bgcolor: '#fff',
                  boxShadow: '0 0 0 1px #00000066',
                  pointerEvents: 'none',
                }}
              />
            )}
            {handle('in')}
            {handle('out')}
          </Box>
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
