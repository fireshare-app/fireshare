import React from 'react'
import Box from '@mui/material/Box'

/** How busy the chat was from `start` for `span` seconds, as `count` numbers from 0 to 1
 * (the busiest), or null when nobody chatted. `times` are when each message was sent, in
 * seconds. */
export function heatOf(times, start, span, count) {
  if (!span || !times?.length) return null
  const counts = new Array(count).fill(0)
  for (const at of times) {
    const i = Math.min(count - 1, Math.floor(((at - start) / span) * count))
    if (at >= start && at <= start + span) counts[i] += 1
  }
  const max = Math.max(...counts)
  return max ? counts.map((c) => c / max) : null
}

export default function ChatHeat({ values, height = 12 }) {
  if (!values) return null
  return (
    <Box role="img" aria-label="Chat activity" sx={{ display: 'flex', alignItems: 'flex-end', gap: '1px', height }}>
      {values.map((v, i) => (
        <Box
          key={i}
          sx={{
            flex: 1,
            height: `${Math.max(2, v * height)}px`,
            borderRadius: '1px',
            bgcolor: v > 0.66 ? 'rgb(var(--fs-tint, var(--fs-text)) / 0.75)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.28)',
          }}
        />
      ))}
    </Box>
  )
}
