// What the File Managers show of files sent to a room in the desktop app only: the
// website's lists leave those out until someone puts them in the library.
import React from 'react'
import { Button, Chip, IconButton, Tooltip } from '@mui/material'
import ForumOutlinedIcon from '@mui/icons-material/ForumOutlined'
import LibraryAddIcon from '@mui/icons-material/LibraryAdd'

const PUT_IN = 'Show the selected chat only files in Home, Videos and Images'

export function ChatOnlyMark() {
  return (
    <Tooltip title="Sent to a room in the desktop app. It isn't in Home, Videos or Images.">
      <Chip
        label="Chat only"
        size="small"
        sx={{
          height: 17,
          fontSize: 10,
          bgcolor: '#3399FF18',
          color: '#66B2FF',
          border: '1px solid #3399FF33',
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
    <Tooltip title={active ? 'Show every file again' : 'Show only files that were sent to a room in the desktop app'}>
      <Chip
        size="small"
        icon={<ForumOutlinedIcon sx={{ fontSize: 14, color: 'inherit !important' }} />}
        label={`${count} chat only`}
        onClick={onToggle}
        sx={{
          height: 28,
          fontSize: 12,
          cursor: 'pointer',
          bgcolor: active ? '#3399FF22' : '#FFFFFF0D',
          color: active ? '#66B2FF' : '#FFFFFF88',
          border: '1px solid',
          borderColor: active ? '#3399FF66' : '#FFFFFF1E',
          '&:hover': { bgcolor: active ? '#3399FF30' : '#FFFFFF16' },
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
              border: '1px solid #3399FF44',
              borderRadius: 1,
              color: '#66B2FF',
              '&:hover': { bgcolor: '#3399FF12' },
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
              borderColor: '#3399FF44',
              color: '#66B2FF',
              '&:hover': { borderColor: '#3399FF', bgcolor: '#3399FF12' },
            }}
          >
            Show in Library
          </Button>
        )}
      </span>
    </Tooltip>
  )
}
