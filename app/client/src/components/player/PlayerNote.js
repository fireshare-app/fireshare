import React from 'react'
import Box from '@mui/material/Box'
import CircularProgress from '@mui/material/CircularProgress'

/** A line over the top of the picture, saying what the player is waiting for or gave up on. */
export default function PlayerNote({ busy, children }) {
  return (
    <Box
      role="status"
      sx={{
        position: 'absolute',
        zIndex: 5,
        top: { xs: 12, sm: 22 },
        left: '50%',
        transform: 'translateX(-50%)',
        display: 'flex',
        alignItems: 'center',
        gap: '10px',
        minHeight: 38,
        width: 'max-content',
        maxWidth: 'calc(100% - 24px)',
        px: '14px',
        borderRadius: '999px',
        bgcolor: 'rgb(var(--fs-panel) / 0.88)',
        border: '1px solid rgb(var(--fs-line) / 0.11)',
        color: 'rgb(var(--fs-text))',
        fontSize: { xs: 12.5, sm: 13.5 },
        fontWeight: 600,
        pointerEvents: 'none',
      }}
    >
      {busy && <CircularProgress size={16} thickness={5} sx={{ color: 'rgb(var(--fs-accent))', flexShrink: 0 }} />}
      <span>{children}</span>
    </Box>
  )
}
