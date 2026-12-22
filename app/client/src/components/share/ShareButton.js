import React from 'react'
import ButtonBase from '@mui/material/ButtonBase'
import IosShareIcon from '@mui/icons-material/IosShare'
import { pillSx } from '../comments/Reactions'

/** Opens the Share dialog. `short` leaves only its icon, where there is no room for the word. */
export default function ShareButton({ short, onClick, open, sx }) {
  return (
    <ButtonBase
      aria-label="Share"
      aria-haspopup="dialog"
      onClick={onClick}
      sx={{
        ...pillSx,
        ...(short ? { px: 0, width: 36 } : { px: '14px' }),
        ...(open && { bgcolor: '#FFFFFF1F' }),
        ...sx,
      }}
    >
      <IosShareIcon />
      {!short && 'Share'}
    </ButtonBase>
  )
}
