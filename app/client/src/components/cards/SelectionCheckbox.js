// The checkbox in a card's top-left corner. In edit mode it's always shown.
// Otherwise, where the card can be selected, it appears while the pointer is over
// the card (a direct parent of this box), so selecting one item starts edit mode
// without a trip to the Edit button first. Touch screens have no hover, so they
// keep the Edit button.
import React from 'react'
import { Box } from '@mui/material'
import CheckIcon from '@mui/icons-material/Check'

export default function SelectionCheckbox({ editMode, selected, onToggle, size = 32 }) {
  if (!onToggle) return null
  return (
    <Box
      role="checkbox"
      aria-checked={selected}
      aria-label={selected ? 'Deselect' : 'Select'}
      // Keep a shift-click from selecting the text between the two cards.
      onMouseDown={(e) => e.shiftKey && e.preventDefault()}
      onClick={(e) => {
        // The card behind would otherwise open the item, or select it a second time.
        e.stopPropagation()
        onToggle(e.shiftKey)
      }}
      className="card-check"
      sx={{
        position: 'absolute',
        top: 8,
        left: 8,
        width: size,
        height: size,
        borderRadius: `${size / 4}px`,
        bgcolor: selected ? 'rgb(var(--fs-accent-deep) / 0.8)' : '#00000055',
        border: '2px solid',
        borderColor: selected ? 'rgb(var(--fs-pale))' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.5)',
        display: editMode ? 'flex' : 'none',
        alignItems: 'center',
        justifyContent: 'center',
        // Above the game suggestion bar and the hover buttons.
        zIndex: 4,
        cursor: 'pointer',
        '&:hover': { borderColor: 'rgb(var(--fs-pale))' },
        '@media (hover: hover)': { '*:hover > &': { display: 'flex' } },
      }}
    >
      {selected && <CheckIcon sx={{ fontSize: size * 0.625, color: 'rgb(var(--fs-text))' }} />}
    </Box>
  )
}
