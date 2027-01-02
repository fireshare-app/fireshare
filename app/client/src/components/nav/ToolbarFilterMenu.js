import * as React from 'react'

import Box from '@mui/material/Box'
import Popover from '@mui/material/Popover'
import Typography from '@mui/material/Typography'
import IconButton from '@mui/material/IconButton'
import TuneIcon from '@mui/icons-material/Tune'
import Select from 'react-select'

import { folderSelectTheme } from '../../common/reactSelectThemes'

// The app bar on a phone has to fit the drawer toggle, the page's filter
// selects and the edit/search buttons in ~400px. Three selects alone overflow
// that, so on xs the filters collapse behind this single button and open in a
// popover where each one gets a full-width row and a label.
const MENU_WIDTH = 260

// A multi-select (the tag filter) is active when anything is picked.
const isFilterActive = (filter) =>
  Array.isArray(filter.value)
    ? filter.value.length > 0
    : filter.defaultValue !== undefined && filter.value?.value !== undefined && filter.value.value !== filter.defaultValue

export default function ToolbarFilterMenu({ filters }) {
  const [anchorEl, setAnchorEl] = React.useState(null)

  const visible = filters.filter(Boolean)
  if (visible.length === 0) return null

  const activeCount = visible.filter(isFilterActive).length

  return (
    <>
      <IconButton
        onClick={(e) => setAnchorEl(e.currentTarget)}
        aria-label="filters"
        sx={{
          position: 'relative',
          border: '1px solid',
          borderColor: anchorEl ? 'rgb(var(--fs-tint, var(--fs-text)) / 0.333)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
          borderRadius: '8px',
          height: '38px',
          width: '38px',
          flexShrink: 0,
          bgcolor: anchorEl ? 'rgb(var(--fs-tint, var(--fs-text)) / 0.094)' : 'transparent',
          color: 'rgb(var(--fs-text) / 0.8)',
          '&:hover': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)' },
        }}
      >
        <TuneIcon fontSize="small" />
        {activeCount > 0 && (
          <Box
            sx={{
              position: 'absolute',
              top: 4,
              right: 4,
              width: 7,
              height: 7,
              borderRadius: '50%',
              bgcolor: 'rgb(var(--fs-accent))',
            }}
          />
        )}
      </IconButton>
      <Popover
        open={Boolean(anchorEl)}
        anchorEl={anchorEl}
        onClose={() => setAnchorEl(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        slotProps={{
          paper: {
            sx: {
              mt: 1,
              width: MENU_WIDTH,
              maxWidth: 'calc(100vw - 24px)',
              p: 1.5,
              borderRadius: '8px',
              backgroundColor: 'rgb(var(--fs-panel))',
              border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)',
              boxShadow: '0 8px 24px #00000066',
              backgroundImage: 'none',
            },
          },
        }}
      >
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
          {visible.map((filter) => (
            <Box key={filter.key}>
              <Typography
                sx={{
                  fontSize: 11,
                  fontWeight: 600,
                  letterSpacing: '0.06em',
                  textTransform: 'uppercase',
                  color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))',
                  mb: 0.5,
                }}
              >
                {filter.label}
              </Typography>
              {/* A filter can bring its own control, as the tag filter does. */}
              {filter.render || (
                <Select
                  value={filter.value}
                  options={filter.options}
                  onChange={filter.onChange}
                  styles={folderSelectTheme}
                  menuPortalTarget={document.body}
                  menuPosition="fixed"
                  blurInputOnSelect
                  isSearchable={false}
                  {...filter.selectProps}
                />
              )}
            </Box>
          ))}
        </Box>
      </Popover>
    </>
  )
}
