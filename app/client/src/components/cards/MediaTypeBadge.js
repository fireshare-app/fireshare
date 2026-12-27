import React from 'react'
import { Box } from '@mui/material'

// What a card holds, video or photo, where the two are listed together. A small mark in
// the thumbnail's top-right corner, clear of the picture. It gives way on hover to the
// copy link button, which has the same corner.
export default function MediaTypeBadge({ Icon, label, hidden }) {
  return (
    <Box
      role="img"
      aria-label={label}
      sx={{
        position: 'absolute',
        top: 8,
        right: 8,
        width: 28,
        height: 28,
        borderRadius: '6px',
        bgcolor: '#000000A6',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        pointerEvents: 'none',
        zIndex: 1,
        opacity: hidden ? 0 : 1,
        transition: 'opacity 0.2s ease-in-out',
      }}
    >
      <Icon sx={{ fontSize: 18, color: 'rgba(255,255,255,0.85)' }} />
    </Box>
  )
}
