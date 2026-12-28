import React from 'react'
import { ToggleButton, ToggleButtonGroup } from '@mui/material'
import { toggleGroupSx } from '../../common/modalStyles'

// Whether an upload of several files shares one game, folder and tags, or has them set
// for each file.
export default function DetailsScopeToggle({ separate, onChange, disabled, noun }) {
  return (
    <ToggleButtonGroup
      exclusive
      size="small"
      value={separate ? 'each' : 'all'}
      onChange={(_, v) => v && onChange(v === 'each')}
      disabled={disabled}
      aria-label="Who the details below apply to"
      sx={{ mt: 1, ...toggleGroupSx }}
    >
      <ToggleButton value="all" sx={{ px: 1.5 }}>
        Same for all
      </ToggleButton>
      <ToggleButton value="each" sx={{ px: 1.5 }}>
        Each {noun} separately
      </ToggleButton>
    </ToggleButtonGroup>
  )
}
