import React from 'react'
import Box from '@mui/material/Box'
import { clock } from './liveUi'

// The saved stream's seek bar, drawn like the library player's (Video.js 10's default
// skin): a thin rounded track, the buffered part a shade lighter, the played part white,
// a round handle that shows on hover, and the time under the pointer floating above
// the bar. Dragging only reports where it is (onScrub) and seeks once on release.

const ease = 'cubic-bezier(0, 0, 0.2, 1)'
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v))

export default function SeekBar({ value, duration, buffered = 0, onScrub, onSeek, heat, marks, sx }) {
  const rootRef = React.useRef(null)
  const [hoverX, setHoverX] = React.useState(null)
  const [width, setWidth] = React.useState(0)
  const [dragging, setDragging] = React.useState(false)
  const [keyFocus, setKeyFocus] = React.useState(false)
  const drag = React.useRef(null)
  const byPointer = React.useRef(false)

  const max = duration > 0 ? duration : 0
  const pct = max ? clamp(value / max, 0, 1) * 100 : 0
  const bufPct = max ? clamp(buffered / max, 0, 1) * 100 : 0

  // Where along the bar a pointer is, as a fraction and as seconds.
  const measure = (clientX) => {
    const r = rootRef.current.getBoundingClientRect()
    const x = clamp(clientX - r.left, 0, r.width)
    setWidth(r.width)
    return { x, t: r.width ? (x / r.width) * max : 0 }
  }

  const onPointerDown = (e) => {
    if (!max || (e.pointerType === 'mouse' && e.button !== 0)) return
    e.preventDefault()
    byPointer.current = true
    rootRef.current.focus({ preventScroll: true })
    byPointer.current = false
    setKeyFocus(false)
    rootRef.current.setPointerCapture(e.pointerId)
    const { x, t } = measure(e.clientX)
    drag.current = t
    setDragging(true)
    setHoverX(x)
    onScrub?.(t)
  }
  const onPointerMove = (e) => {
    if (!max) return
    const { x, t } = measure(e.clientX)
    setHoverX(x)
    if (drag.current != null) {
      drag.current = t
      onScrub?.(t)
    }
  }
  const finish = (commit) => (e) => {
    if (drag.current == null) return
    const t = drag.current
    drag.current = null
    setDragging(false)
    if (e.pointerType !== 'mouse') setHoverX(null)
    onScrub?.(null)
    if (commit) onSeek?.(t)
  }

  const onKeyDown = (e) => {
    if (!max) return
    const to = {
      ArrowLeft: value - 5,
      ArrowDown: value - 5,
      ArrowRight: value + 5,
      ArrowUp: value + 5,
      PageDown: value - max / 10,
      PageUp: value + max / 10,
      Home: 0,
      End: max,
    }[e.key]
    if (to == null) return
    setKeyFocus(true)
    // Handled here, so the player's own arrow keys don't move it a second time.
    e.preventDefault()
    e.stopPropagation()
    onSeek?.(clamp(to, 0, max))
  }

  const pointing = hoverX != null
  const active = pointing || dragging
  // The floating time: under the pointer, or at the handle when the keyboard moved it.
  const labelX = pointing ? hoverX : keyFocus ? (pct / 100) * width : null
  const labelTime = pointing && width ? (hoverX / width) * max : value
  const showLabel = labelX != null && max > 0
  // Kept while the label and the dot fade out, so they don't jump as they go.
  const last = React.useRef({ x: 0, t: 0, dot: 0 })
  if (showLabel) last.current = { ...last.current, x: labelX, t: labelTime }
  if (pointing) last.current.dot = hoverX

  return (
    <Box
      ref={rootRef}
      role="slider"
      tabIndex={0}
      aria-label="Seek"
      aria-valuemin={0}
      aria-valuemax={Math.round(max)}
      aria-valuenow={Math.round(value)}
      aria-valuetext={`${clock(value)} of ${clock(max)}`}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={finish(true)}
      onPointerCancel={finish(false)}
      onLostPointerCapture={finish(true)}
      onPointerLeave={() => drag.current == null && setHoverX(null)}
      onKeyDown={onKeyDown}
      onFocus={(e) => {
        setWidth(e.currentTarget.getBoundingClientRect().width)
        setKeyFocus(!byPointer.current && e.currentTarget.matches(':focus-visible'))
      }}
      onBlur={() => setKeyFocus(false)}
      sx={{
        position: 'relative',
        flex: 1,
        minWidth: 72,
        height: 32,
        display: 'flex',
        alignItems: 'center',
        cursor: max ? 'pointer' : 'default',
        touchAction: 'none',
        userSelect: 'none',
        outline: 'none',
        WebkitTapHighlightColor: 'transparent',
        ...sx,
      }}
    >
      {heat && (
        <Box
          sx={{
            position: 'absolute',
            left: 0,
            right: 0,
            bottom: 'calc(50% + 8px)',
            pointerEvents: 'none',
          }}
        >
          {heat}
        </Box>
      )}

      {/* The track: 4px at rest, 7px while pointed at, like a highlighted chapter. */}
      <Box
        sx={{
          position: 'relative',
          width: '100%',
          height: active ? 7 : 4,
          borderRadius: '99px',
          bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
          transition: `height .2s ${ease}`,
        }}
      >
        <Box
          sx={{
            position: 'absolute',
            inset: 0,
            right: 'auto',
            width: `${bufPct}%`,
            borderRadius: 'inherit',
            bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
            transition: `width .15s ${ease}`,
          }}
        />
        <Box
          sx={{
            position: 'absolute',
            inset: 0,
            right: 'auto',
            width: `${pct}%`,
            minWidth: 4,
            borderRadius: 'inherit',
            bgcolor: '#fff',
            transition: dragging ? 'none' : `width .1s ${ease}`,
          }}
        />
        {/* A dot under the pointer, until it starts dragging. */}
        <Box
          sx={{
            position: 'absolute',
            top: '50%',
            left: last.current.dot,
            width: 4,
            height: 4,
            borderRadius: '50%',
            bgcolor: '#fff',
            transform: `translate(-50%, -50%) scale(${pointing && !dragging ? 1 : 0.5})`,
            opacity: pointing && !dragging ? 1 : 0,
            transition: `opacity .2s ${ease}, transform .2s ${ease}`,
            pointerEvents: 'none',
          }}
        />
      </Box>

      {/* The handle: hidden at rest, shown while pointed at, dragged or focused. */}
      <Box
        sx={{
          position: 'absolute',
          top: '50%',
          left: `${pct}%`,
          zIndex: 1,
          width: 12,
          height: 12,
          borderRadius: '50%',
          bgcolor: '#fff',
          boxShadow: '0 0 0 1px rgba(0,0,0,0.1), 0 1px 3px 0 rgba(0,0,0,0.35), 0 1px 2px -1px rgba(0,0,0,0.35)',
          outline: '4px solid',
          outlineColor: keyFocus ? 'rgb(var(--fs-tint, var(--fs-text)) / 0.3)' : 'transparent',
          opacity: active || keyFocus ? 1 : 0,
          transform: `translate(-50%, -50%) scale(${dragging ? 0.9 : active || keyFocus ? 1 : 0.8})`,
          transition: dragging
            ? `opacity .15s ${ease}, transform .15s ${ease}`
            : `opacity .15s ${ease}, transform .15s ${ease}, left .1s ${ease}`,
          pointerEvents: 'none',
        }}
      />

      {/* Marks on the bar take the pointer over from it. */}
      {marks && (
        <Box onPointerEnter={() => setHoverX(null)} onPointerMove={(e) => e.stopPropagation()}>
          {marks}
        </Box>
      )}

      {/* The time under the pointer, floating above the bar. */}
      <Box
        aria-hidden
        sx={{
          position: 'absolute',
          left: clamp(last.current.x, 16, Math.max(16, width - 16)),
          bottom: `calc(50% + ${heat ? 52 : 46}px)`,
          fontSize: 13,
          lineHeight: 1.2,
          color: 'rgb(var(--fs-text))',
          fontVariantNumeric: 'tabular-nums',
          textShadow: '0 1px 2px rgba(0,0,0,0.6)',
          whiteSpace: 'nowrap',
          pointerEvents: 'none',
          transformOrigin: 'bottom',
          opacity: showLabel ? 1 : 0,
          filter: showLabel ? 'none' : 'blur(8px)',
          transform: `translateX(-50%) translateY(${showLabel ? 0 : 8}px) scale(${showLabel ? 1 : 0.8})`,
          transition: `opacity .15s ${ease}, filter .15s ${ease}, transform .15s ${ease}`,
        }}
      >
        {clock(last.current.t)}
      </Box>
    </Box>
  )
}
