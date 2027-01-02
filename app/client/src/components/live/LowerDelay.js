import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import { LIVE_COLORS as C } from './liveUi'

const button = {
  height: 32,
  px: '12px',
  borderRadius: '8px',
  fontFamily: 'inherit',
  fontSize: 13,
  fontWeight: 700,
}

/**
 * The "Lower delay" switch in the player's menu. Turning it on first warns that the video
 * may stop to load, and asks again; turning it off is done at once.
 */
export default function LowerDelay({ on, onChange, sheet }) {
  const [asking, setAsking] = React.useState(false)
  const confirm = React.useRef(null)
  React.useEffect(() => {
    if (asking) confirm.current?.focus()
  }, [asking])
  const answer = (yes) => {
    setAsking(false)
    if (yes) onChange(true)
  }
  return (
    <>
      <ButtonBase
        role="switch"
        aria-checked={on}
        onClick={() => (on ? onChange(false) : setAsking((a) => !a))}
        sx={{
          width: '100%',
          minHeight: sheet ? 56 : 48,
          px: '10px',
          gap: '12px',
          borderRadius: '8px',
          justifyContent: 'space-between',
          textAlign: 'left',
          fontFamily: 'inherit',
          '&:hover, &:focus-visible': { bgcolor: 'rgb(var(--fs-line) / 0.12)' },
        }}
      >
        <Box component="span">
          <Box component="span" sx={{ display: 'block', fontSize: sheet ? 15 : 13.5, fontWeight: 600 }}>
            Lower delay
          </Box>
          <Box component="span" sx={{ display: 'block', fontSize: 12.5, color: C.muted }}>
            Watch closer to live
          </Box>
        </Box>
        <Box
          component="span"
          sx={{
            flexShrink: 0,
            width: 36,
            height: 20,
            p: '2px',
            borderRadius: '10px',
            bgcolor: on ? C.primary : 'rgb(var(--fs-line) / 0.25)',
            transition: 'background-color .15s',
          }}
        >
          <Box
            component="span"
            sx={{
              display: 'block',
              width: 16,
              height: 16,
              borderRadius: '50%',
              bgcolor: '#fff',
              transform: on ? 'translateX(16px)' : 'none',
              transition: 'transform .15s',
            }}
          />
        </Box>
      </ButtonBase>
      {asking && !on && (
        <Box
          role="alert"
          sx={{
            m: '6px 4px 4px',
            p: '9px 11px',
            borderRadius: '8px',
            bgcolor: 'rgba(255,220,72,0.08)',
            border: '1px solid rgba(255,220,72,0.3)',
            fontSize: 12.5,
            lineHeight: 1.45,
            color: 'var(--fs-warn, #FFE58A)',
          }}
        >
          The video may stop to load more often, mostly on Wi-Fi, mobile data or a slow connection. If it does, turn
          this off again.
          <Box sx={{ display: 'flex', gap: '8px', mt: '9px' }}>
            <ButtonBase
              ref={confirm}
              onClick={() => answer(true)}
              sx={{
                ...button,
                bgcolor: C.primary,
                color: '#fff',
                '&:hover, &:focus-visible': { bgcolor: 'rgb(var(--fs-accent))' },
              }}
            >
              Turn on anyway
            </ButtonBase>
            <ButtonBase
              onClick={() => answer(false)}
              sx={{ ...button, color: 'rgb(var(--fs-text))', '&:hover, &:focus-visible': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.10)' } }}
            >
              Cancel
            </ButtonBase>
          </Box>
        </Box>
      )}
    </>
  )
}
