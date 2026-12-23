import React from 'react'
import { IconButton } from '@mui/material'
import EditIcon from '@mui/icons-material/Edit'

/**
 * The pencil in the top-right corner of a tag's or game's card or banner, for editing
 * just that one. It appears while the pointer is over the card (a direct parent of
 * this button), and is always there on touch screens, which have no hover.
 */
const CardEditButton = ({ label, onClick }) => (
  <IconButton
    size="small"
    title={label}
    aria-label={label}
    onClick={(e) => {
      // The card behind would otherwise open.
      e.stopPropagation()
      onClick()
    }}
    sx={{
      position: 'absolute',
      top: 8,
      right: 8,
      zIndex: 2,
      bgcolor: '#00000099',
      color: 'white',
      transition: 'opacity 0.2s ease',
      '&:hover': { bgcolor: '#000000D9' },
      '@media (hover: hover)': {
        opacity: 0,
        '*:hover > &, &:focus-visible': { opacity: 1 },
      },
    }}
  >
    <EditIcon fontSize="small" />
  </IconButton>
)

export default CardEditButton
