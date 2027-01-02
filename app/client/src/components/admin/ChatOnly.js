// What the File Managers show of files sent to a room in Hearth only: the
// website's lists leave those out until someone puts them in the library.
import React from 'react'
import { Button, Chip, IconButton, Tooltip } from '@mui/material'
import ForumOutlinedIcon from '@mui/icons-material/ForumOutlined'
import LibraryAddIcon from '@mui/icons-material/LibraryAdd'

const PUT_IN = 'Show the selected chat only files in Home, Videos and Images'

export function ChatOnlyMark() {
  return (
    <Tooltip title="Sent to a room in Hearth. It isn't in Home, Videos or Images.">
      <Chip
        label="Chat only"
        size="small"
        sx={{
          height: 17,
          fontSize: 10,
          bgcolor: 'rgb(var(--fs-accent) / 0.094)',
          color: 'rgb(var(--fs-link))',
          border: '1px solid rgb(var(--fs-accent) / 0.2)',
          '& .MuiChip-label': { px: 0.75 },
        }}
      />
    </Tooltip>
  )
}

/** Narrows the table to them. Not there while there are none. */
export function ChatOnlyFilter({ count, active, onToggle }) {
  if (!count && !active) return null
  return (
    <Tooltip title={active ? 'Show every file again' : 'Show only files that were sent to a room in Hearth'}>
      <Chip
        size="small"
        icon={<ForumOutlinedIcon sx={{ fontSize: 14, color: 'inherit !important' }} />}
        label={`${count} chat only`}
        onClick={onToggle}
        sx={{
          height: 28,
          fontSize: 12,
          cursor: 'pointer',
          bgcolor: active ? 'rgb(var(--fs-accent) / 0.133)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
          color: active ? 'rgb(var(--fs-link))' : 'rgb(var(--fs-text) / max(0.533, var(--fs-least, 0)))',
          border: '1px solid',
          borderColor: active ? 'rgb(var(--fs-accent) / 0.4)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.118)',
          '&:hover': { bgcolor: active ? 'rgb(var(--fs-accent) / 0.188)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.086)' },
        }}
      />
    </Tooltip>
  )
}

/** Puts the selected ones in the library. small is the one of the phone's toolbar. */
export function PutInLibrary({ small, disabled, onClick }) {
  return (
    <Tooltip title={PUT_IN}>
      <span>
        {small ? (
          <IconButton
            size="small"
            aria-label={PUT_IN}
            onClick={onClick}
            disabled={disabled}
            sx={{
              border: '1px solid rgb(var(--fs-accent) / 0.267)',
              borderRadius: 1,
              color: 'rgb(var(--fs-link))',
              '&:hover': { bgcolor: 'rgb(var(--fs-accent) / 0.071)' },
            }}
          >
            <LibraryAddIcon sx={{ fontSize: 20 }} />
          </IconButton>
        ) : (
          <Button
            size="small"
            variant="outlined"
            startIcon={<LibraryAddIcon />}
            onClick={onClick}
            disabled={disabled}
            sx={{
              textTransform: 'none',
              borderColor: 'rgb(var(--fs-accent) / 0.267)',
              color: 'rgb(var(--fs-link))',
              '&:hover': { borderColor: 'rgb(var(--fs-accent))', bgcolor: 'rgb(var(--fs-accent) / 0.071)' },
            }}
          >
            Show in Library
          </Button>
        )}
      </span>
    </Tooltip>
  )
}
