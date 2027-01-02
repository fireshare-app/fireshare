import React from 'react'
import Box from '@mui/material/Box'
import useMediaQuery from '@mui/material/useMediaQuery'
import { nameOf } from './Moments'
import { FramePicture } from './videoFrames'
import { LIVE_COLORS as C, clock } from './liveUi'

/** A saved stream's moments on its seek bar: a yellow mark each, with its name and picture
 * when pointed at. */
export default function MarkPins({ markers, duration, frames, onSeek, onWant }) {
  const phone = useMediaQuery('(max-width: 599.95px)')
  const [hover, setHover] = React.useState(null)
  const bar = React.useRef(null)
  if (!duration) return null
  const width = phone ? 160 : 208
  // Kept on the player at the ends of the bar.
  const shift = (left) => {
    const w = bar.current?.clientWidth || 0
    return Math.min(Math.max(0, width / 2 - 40 - left * w), 400) - Math.max(0, width / 2 - 100 - (1 - left) * w)
  }
  return (
    <Box ref={bar} sx={{ position: 'absolute', left: 0, right: 0, bottom: '50%', height: 0, zIndex: 2 }}>
      {markers
        .filter((m) => m.at <= duration)
        .map((m) => {
          const on = hover === m.id
          const left = m.at / duration
          const size = (on ? 12 : 9) - (phone ? 2 : 0)
          return (
            <Box
              key={m.id}
              component="button"
              type="button"
              aria-label={`${nameOf(m)}, ${clock(m.at)}`}
              onPointerDown={(e) => e.stopPropagation()}
              onKeyDown={(e) => e.stopPropagation()}
              onClick={() => onSeek(m.at)}
              onPointerEnter={() => {
                setHover(m.id)
                onWant()
              }}
              onPointerLeave={() => setHover(null)}
              onFocus={(e) => {
                if (!e.currentTarget.matches(':focus-visible')) return
                setHover(m.id)
                onWant()
              }}
              onBlur={() => setHover(null)}
              sx={{
                position: 'absolute',
                left: `${left * 100}%`,
                bottom: -7,
                ml: '-7px',
                width: 14,
                height: 14,
                p: 0,
                border: 0,
                background: 'none',
                outline: 0,
                cursor: 'pointer',
                display: 'grid',
                placeItems: 'center',
                zIndex: on ? 1 : 0,
              }}
            >
              <Box
                sx={{
                  width: size,
                  height: size,
                  transform: 'rotate(45deg)',
                  borderRadius: '2px',
                  bgcolor: '#FFDC48',
                  border: '2px solid rgb(var(--fs-panel))',
                  boxSizing: 'border-box',
                }}
              />
              {on && (
                <Box
                  sx={{
                    position: 'absolute',
                    bottom: 26,
                    left: '50%',
                    transform: `translateX(calc(-50% + ${shift(left)}px))`,
                    width,
                    borderRadius: '10px',
                    overflow: 'hidden',
                    bgcolor: 'rgb(var(--fs-raised))',
                    border: '1px solid rgb(var(--fs-edge))',
                    color: 'rgb(var(--fs-text))',
                    textAlign: 'left',
                    boxShadow: '0 14px 34px rgba(0,0,0,0.55)',
                    pointerEvents: 'none',
                  }}
                >
                  {!phone && <FramePicture frame={frames[m.at]} sx={{ width: '100%' }} />}
                  <Box sx={{ p: '9px 11px 10px', fontSize: 13, fontWeight: 700, overflowWrap: 'anywhere' }}>
                    {nameOf(m)}
                    <Box sx={{ color: C.muted, fontWeight: 500, fontSize: 12.5, mt: '1px' }}>{clock(m.at)}</Box>
                  </Box>
                </Box>
              )}
            </Box>
          )
        })}
    </Box>
  )
}
