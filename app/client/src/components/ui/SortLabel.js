import React from 'react'
import { Box } from '@mui/material'
import ArrowDownwardIcon from '@mui/icons-material/ArrowDownward'
import ArrowForwardIcon from '@mui/icons-material/ArrowForward'
import ArrowUpwardIcon from '@mui/icons-material/ArrowUpward'

const ARROWS = { '→': ArrowForwardIcon, '↓': ArrowDownwardIcon, '↑': ArrowUpwardIcon }

// formatOptionLabel for the sort selects. An arrow character sits on the text's baseline,
// at whatever height the font gives it, so the arrows in a label are drawn as icons,
// centered on the line.
export default function sortOptionLabel({ label }) {
  const parts = label
    .trim()
    .split(/([→↓↑])/)
    .filter(Boolean)
  if (parts.length === 1) return label
  return (
    <Box component="span" aria-label={label.trim()} sx={{ display: 'inline-flex', alignItems: 'center', gap: '3px' }}>
      {parts.map((part, i) => {
        const Arrow = ARROWS[part]
        return Arrow ? <Arrow key={i} sx={{ fontSize: '0.95em' }} /> : <span key={i}>{part.trim()}</span>
      })}
    </Box>
  )
}
