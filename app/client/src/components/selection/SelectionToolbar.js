import React from 'react'
import { Box, IconButton, useMediaQuery, useTheme } from '@mui/material'
import EditIcon from '@mui/icons-material/Edit'
import CheckIcon from '@mui/icons-material/Check'
import DoneAllIcon from '@mui/icons-material/DoneAll'
import RemoveDoneIcon from '@mui/icons-material/RemoveDone'
import OutlinedIconButton from '../ui/OutlinedIconButton'

const DANGER = 'var(--fs-bad, #FF6B6B)'

/**
 * The toolbar controls for selecting several cards: the button that starts and ends
 * it and, in between, Select All and what can be done with the selection. Below the
 * md breakpoint the buttons are icons, and the search bar makes room for them.
 *
 * selection: from useSelection or useMediaSelection.
 * actions: [{ label, Icon, onClick, danger }]
 */
const SelectionToolbar = ({ selection, actions }) => {
  const { active, selected, allSelected, toggleAll, start, stop } = selection
  const theme = useTheme()
  const isMdDown = useMediaQuery(theme.breakpoints.down('md'))
  const count = selected.size

  React.useEffect(() => {
    const search = document.getElementById('navbar-search-container')
    if (!search || !active || !isMdDown) return
    search.style.display = 'none'
    return () => {
      search.style.display = ''
    }
  }, [active, isMdDown])

  const selectAllLabel = allSelected ? 'Select None' : 'Select All'
  const SelectAllIcon = allSelected ? RemoveDoneIcon : DoneAllIcon

  return (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: { xs: 0.5, sm: 1 }, flexWrap: 'nowrap', minWidth: 0 }}>
      {active && (
        <>
          <OutlinedIconButton
            onClick={toggleAll}
            title={selectAllLabel}
            aria-label={selectAllLabel}
            icon={isMdDown ? <SelectAllIcon sx={{ fontSize: 16 }} /> : undefined}
          >
            {isMdDown ? null : selectAllLabel}
          </OutlinedIconButton>
          {actions.map(({ label, Icon, onClick, danger }) => (
            <OutlinedIconButton
              key={label}
              onClick={onClick}
              disabled={count === 0}
              title={label}
              aria-label={count > 0 ? `${label} (${count})` : label}
              icon={<Icon sx={{ fontSize: 16 }} />}
              sx={{
                ...(danger && count > 0 && { color: DANGER, borderColor: `${DANGER}66` }),
                '&:disabled': { opacity: 0.45, pointerEvents: 'none' },
              }}
            >
              {isMdDown ? null : `${label}${count > 0 ? ` (${count})` : ''}`}
            </OutlinedIconButton>
          ))}
        </>
      )}
      <IconButton
        onClick={active ? stop : start}
        title={active ? 'Done' : 'Select items'}
        aria-label={active ? 'Done' : 'Select items'}
        sx={{
          border: '1px solid',
          borderColor: active ? 'rgb(var(--fs-tint, var(--fs-text)) / 0.333)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
          borderRadius: '8px',
          height: '38px',
          width: '38px',
          flexShrink: 0,
          bgcolor: active ? 'rgb(var(--fs-tint, var(--fs-text)) / 0.094)' : 'transparent',
          color: 'rgb(var(--fs-text) / 0.8)',
          '&:hover': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)' },
        }}
      >
        {active ? <CheckIcon /> : <EditIcon />}
      </IconButton>
    </Box>
  )
}

export default SelectionToolbar
