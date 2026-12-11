import React from 'react'
import Box from '@mui/material/Box'

// Settings → General's way back into the setup wizard, from the "Sidebar states"
// board of the design canvas.
export default function SetupGuideRow({ onRestart }) {
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: '16px', lineHeight: 'normal' }}>
      <span style={{ fontSize: 16, fontWeight: 700 }}>Setup guide</span>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '12px 16px',
          padding: 14,
          border: '1px solid #FFFFFF1A',
          borderRadius: '10px',
        }}
      >
        <span style={{ flex: '1 1 220px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
          <span style={{ fontSize: 14, fontWeight: 600 }}>Walk through setup again</span>
          <span style={{ fontSize: 13, lineHeight: 1.45, color: '#B2BAC2' }}>
            Password and two-factor, sharing, game art, Discord and media.
          </span>
        </span>
        <Box
          component="button"
          type="button"
          onClick={onRestart}
          sx={{
            height: 36,
            padding: '0 14px',
            border: '1px solid #FFFFFF26',
            borderRadius: '8px',
            background: 'transparent',
            color: '#FFFFFF',
            font: 'inherit',
            fontSize: 13,
            fontWeight: 600,
            whiteSpace: 'nowrap',
            cursor: 'pointer',
            transition: 'background-color 0.15s, border-color 0.15s',
            '&:hover:not(:disabled)': { background: '#FFFFFF0D', borderColor: '#FFFFFF40' },
            '&:focus-visible': { outline: '2px solid #3399FF', outlineOffset: '2px' },
            '&:disabled': { cursor: 'default', opacity: 0.6 },
          }}
        >
          Restart setup
        </Box>
      </div>
    </Box>
  )
}
