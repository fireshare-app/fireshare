import * as React from 'react'
import { keyframes } from '@emotion/react'
import Box from '@mui/material/Box'
import CircularProgress, { circularProgressClasses } from '@mui/material/CircularProgress'

function LoadingProgress({ size, ...rest }) {
  return (
    <Box sx={{ position: 'relative' }}>
      <CircularProgress
        variant="determinate"
        sx={{
          color: (theme) => theme.palette.grey[theme.palette.mode === 'light' ? 200 : 800],
        }}
        size={size ? size : 75}
        thickness={4}
        {...rest}
        value={100}
      />
      <CircularProgress
        variant="indeterminate"
        disableShrink
        sx={{
          color: (theme) => (theme.palette.mode === 'light' ? 'rgb(var(--fs-accent))' : 'rgb(var(--fs-accent))'),
          animationDuration: '550ms',
          position: 'absolute',
          left: 0,
          [`& .${circularProgressClasses.circle}`]: {
            strokeLinecap: 'round',
          },
        }}
        size={size ? size : 75}
        thickness={4}
        {...rest}
      />
    </Box>
  )
}

// Most loads finish in a few hundred ms; showing the spinner for those just
// flashes it before the content (or empty state) appears. Keep it invisible
// for SHOW_DELAY_MS and fade it in only when the wait is actually noticeable.
const SHOW_DELAY_MS = 400
const fadeIn = keyframes`
  from { opacity: 0; }
  to { opacity: 1; }
`

export default function LoadingSpinner({ size }) {
  return (
    <Box
      sx={{
        display: 'flex',
        justifyContent: 'center',
        alignItems: 'center',
        width: '100%',
        minHeight: 'calc(100vh - 64px)',
        animation: `${fadeIn} 200ms ease-out ${SHOW_DELAY_MS}ms both`,
      }}
    >
      <LoadingProgress size={size} />
    </Box>
  )
}
