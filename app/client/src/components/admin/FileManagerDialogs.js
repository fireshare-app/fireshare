// The dialogs the video and image File Managers share. Each is always rendered
// and shown with `open`.
import React, { useState } from 'react'
import {
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  Modal,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@mui/material'
import CreateNewFolderIcon from '@mui/icons-material/CreateNewFolder'
import DriveFileRenameOutlineIcon from '@mui/icons-material/DriveFileRenameOutline'
import FolderIcon from '@mui/icons-material/Folder'
import Select from 'react-select'
import { folderSelectTheme as selectFolderTheme } from '../../common/reactSelectThemes'
import { dialogPaperSx, dialogTitleSx, inputSx, labelSx, rowBoxSx, toggleGroupSx } from '../../common/modalStyles'
import UploaderPicker from '../user/UploaderPicker'
import { RENAME_OPERATIONS, applyRenameOperation, countOf } from './fileManagerUtils'

const cancelButtonSx = { color: 'rgb(var(--fs-text) / max(0.533, var(--fs-least, 0)))', textTransform: 'none' }
const actionsSx = { px: 3, pb: 2, gap: 1 }
const fieldLabelProps = { sx: { color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' } }

const busyIcon = (busy, icon) => (busy ? <CircularProgress size={14} color="inherit" /> : icon)

// A yes/no question about the selection. children is the explanation; while busy,
// the dialog can't be dismissed and the button shows busyLabel.
export function ConfirmDialog({ open, onClose, busy, title, children, confirmLabel, busyLabel, icon, onConfirm, danger }) {
  return (
    <Dialog
      open={open}
      onClose={() => !busy && onClose()}
      PaperProps={{ sx: { ...dialogPaperSx, minWidth: { sm: 380 } } }}
    >
      <DialogTitle sx={dialogTitleSx}>{title}</DialogTitle>
      <DialogContent>
        <DialogContentText sx={{ color: 'rgb(var(--fs-text) / max(0.667, var(--fs-least, 0)))' }}>{children}</DialogContentText>
      </DialogContent>
      <DialogActions sx={actionsSx}>
        <Button onClick={onClose} disabled={busy} sx={cancelButtonSx}>
          Cancel
        </Button>
        <Button
          variant="contained"
          color={danger ? 'error' : undefined}
          onClick={onConfirm}
          disabled={busy}
          startIcon={busyIcon(busy, icon)}
          sx={{ textTransform: 'none' }}
        >
          {busy ? busyLabel : confirmLabel}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

// Moves the selection to another folder. root is the media directory's name as
// the paths show it ("videos", "images").
export function MoveDialog({ open, onClose, busy, count, noun, root, currentFolders, options, value, onChange, onConfirm }) {
  return (
    <Modal open={open} onClose={() => !busy && onClose()}>
      <Box className="fs-window"
        sx={{
          position: 'absolute',
          top: '50%',
          left: '50%',
          transform: 'translate(-50%, -50%)',
          width: 420,
          p: 4,
          ...dialogPaperSx,
        }}
      >
        <Typography variant="h6" sx={{ fontWeight: 800, color: 'rgb(var(--fs-text))', mb: 2.5 }}>
          Move {countOf(count, noun)}...
        </Typography>

        {currentFolders.size === 1 && (
          <Box sx={{ mb: 2 }}>
            <Typography sx={labelSx}>Current location</Typography>
            <Box sx={{ ...rowBoxSx, fontSize: 14, fontFamily: 'Inter, sans-serif', color: 'rgb(var(--fs-text) / 0.8)' }}>
              {`/${root}/${[...currentFolders][0]}/`}
            </Box>
          </Box>
        )}

        <Box sx={{ mb: 3.5 }}>
          <Typography sx={labelSx}>Move to folder</Typography>
          <Select
            options={options}
            value={value}
            onChange={onChange}
            placeholder="Select a folder…"
            styles={selectFolderTheme}
            isDisabled={busy}
            noOptionsMessage={() => 'No other folders available'}
          />
        </Box>

        <Stack direction="row" spacing={1.5}>
          <Button
            fullWidth
            variant="outlined"
            onClick={onClose}
            disabled={busy}
            sx={{
              color: 'rgb(var(--fs-text))',
              borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.267)',
              '&:hover': { borderColor: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.071)' },
            }}
          >
            Cancel
          </Button>
          <Button
            fullWidth
            variant="contained"
            startIcon={busyIcon(busy, <FolderIcon />)}
            onClick={onConfirm}
            disabled={busy || !value}
            sx={{
              bgcolor: 'rgb(var(--fs-accent))',
              '&:hover': { bgcolor: 'rgb(var(--fs-button-hover))' },
              '&.Mui-disabled': { bgcolor: 'rgb(var(--fs-accent) / 0.267)', color: 'rgb(var(--fs-text) / max(0.267, var(--fs-least, 0)))' },
            }}
          >
            {busy ? 'Moving…' : 'Move'}
          </Button>
        </Stack>
      </Box>
    </Modal>
  )
}

// Names a new folder in the root of the media directory.
// With onRootChange the dialog also asks which of the two directories it goes in.
export function CreateFolderDialog({ open, onClose, busy, root, onRootChange, name, onNameChange, onConfirm }) {
  return (
    <Dialog
      open={open}
      onClose={() => !busy && onClose()}
      PaperProps={{ sx: { ...dialogPaperSx, minWidth: { sm: 360 } } }}
    >
      <DialogTitle sx={dialogTitleSx}>Create New Folder</DialogTitle>
      <DialogContent>
        <DialogContentText sx={{ color: 'rgb(var(--fs-text) / max(0.667, var(--fs-least, 0)))', mb: 2 }}>
          Enter a name for the new folder. It will be created in the root of your {root} directory.
        </DialogContentText>
        {onRootChange && (
          <ToggleButtonGroup
            exclusive
            fullWidth
            size="small"
            value={root}
            onChange={(_, v) => v && onRootChange(v)}
            disabled={busy}
            aria-label="What the folder holds"
            sx={{ mb: 2, ...toggleGroupSx }}
          >
            <ToggleButton value="videos">Videos</ToggleButton>
            <ToggleButton value="images">Images</ToggleButton>
          </ToggleButtonGroup>
        )}
        <TextField
          autoFocus
          fullWidth
          size="small"
          label="Folder Name"
          value={name}
          onChange={(e) => onNameChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && name.trim() && !busy) onConfirm()
          }}
          InputLabelProps={fieldLabelProps}
          sx={inputSx}
        />
      </DialogContent>
      <DialogActions sx={actionsSx}>
        <Button onClick={onClose} disabled={busy} sx={cancelButtonSx}>
          Cancel
        </Button>
        <Button
          variant="contained"
          onClick={onConfirm}
          disabled={busy || !name.trim()}
          startIcon={busyIcon(busy, <CreateNewFolderIcon />)}
          sx={{ textTransform: 'none', '&.Mui-disabled': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.12)', color: 'rgb(var(--fs-text) / max(0.267, var(--fs-least, 0)))' } }}
        >
          {busy ? 'Creating…' : 'Create Folder'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

const RenameField = ({ label, value, onChange, busy, fullWidth }) => (
  <TextField
    fullWidth={fullWidth}
    size="small"
    label={label}
    value={value}
    onChange={(e) => onChange(e.target.value)}
    disabled={busy}
    InputLabelProps={fieldLabelProps}
    sx={inputSx}
  />
)

const previewLineSx = {
  fontSize: 11,
  overflow: 'hidden',
  textOverflow: 'ellipsis',
  whiteSpace: 'nowrap',
}

const titleOf = (f) => f.title || f.filename || ''

// Renames the selected files by one of RENAME_OPERATIONS, previewing the first
// three. count is what the title counts (the whole selection, folders too).
// onApply(rename) is given the chosen operation as a function from a title to
// its new title.
//
// Each time it opens it starts over at Find & Replace, with a lone file's title
// already in Find, ready to edit.
export function BulkRenameDialog({ open, onClose, busy, count, noun, files, fileKey, onApply }) {
  const [op, setOp] = useState(RENAME_OPERATIONS[0])
  const [find, setFind] = useState('')
  const [replace, setReplace] = useState('')
  const [prefix, setPrefix] = useState('')
  const [suffix, setSuffix] = useState('')

  // Reset while rendering the opening, so the fields never show the last use.
  const [wasOpen, setWasOpen] = useState(open)
  if (open !== wasOpen) {
    setWasOpen(open)
    if (open) {
      setOp(RENAME_OPERATIONS[0])
      setFind(files.length === 1 ? titleOf(files[0]) : '')
      setReplace('')
      setPrefix('')
      setSuffix('')
    }
  }

  const rename = (title) => applyRenameOperation(title, op.value, find, replace, prefix, suffix)
  const previewFiles = files.slice(0, 3)

  return (
    <Dialog
      open={open}
      onClose={() => !busy && onClose()}
      PaperProps={{ sx: { ...dialogPaperSx, width: 440, minHeight: 420 } }}
    >
      <DialogTitle sx={dialogTitleSx}>Rename {countOf(count, noun)}</DialogTitle>
      <DialogContent>
        <Box sx={{ mb: 2 }}>
          <Typography sx={{ ...labelSx, mb: 1 }}>Operation</Typography>
          <Select
            options={RENAME_OPERATIONS}
            value={op}
            onChange={setOp}
            styles={selectFolderTheme}
            isSearchable={false}
            isDisabled={busy}
          />
        </Box>

        {op.value === 'find_replace' && (
          <Stack spacing={1.5} sx={{ mb: 2 }}>
            <RenameField label="Find" value={find} onChange={setFind} busy={busy} />
            <RenameField label="Replace with" value={replace} onChange={setReplace} busy={busy} />
          </Stack>
        )}

        {op.value === 'strip_prefix' && (
          <Box sx={{ mb: 2 }}>
            <RenameField fullWidth label="Prefix to strip" value={prefix} onChange={setPrefix} busy={busy} />
          </Box>
        )}

        {op.value === 'strip_suffix' && (
          <Box sx={{ mb: 2 }}>
            <RenameField fullWidth label="Suffix to strip" value={suffix} onChange={setSuffix} busy={busy} />
          </Box>
        )}

        {op.value === 'smart_clean' && (
          <Box sx={{ mb: 2, bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.024)', borderRadius: '6px', p: 1.5, border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.071)' }}>
            <Typography sx={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.533, var(--fs-least, 0)))', lineHeight: 1.6 }}>
              Removes non-alphanumeric characters, strips standalone leading/trailing numbers, and capitalizes the
              first letter of each word.
            </Typography>
          </Box>
        )}

        {previewFiles.length > 0 && (
          <Box sx={{ bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.024)', borderRadius: '6px', p: 1.5, border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.071)' }}>
            <Typography
              sx={{
                fontSize: 11,
                fontWeight: 700,
                color: 'rgb(var(--fs-text) / max(0.333, var(--fs-least, 0)))',
                mb: 1,
                textTransform: 'uppercase',
                letterSpacing: '0.05em',
              }}
            >
              Preview
            </Typography>
            {previewFiles.map((f) => {
              const before = titleOf(f)
              const after = rename(before)
              return (
                <Box key={fileKey(f)} sx={{ mb: 0.75 }}>
                  <Typography sx={{ ...previewLineSx, color: 'rgb(var(--fs-text) / max(0.333, var(--fs-least, 0)))' }}>{before}</Typography>
                  <Typography sx={{ ...previewLineSx, color: 'rgb(var(--fs-accent))' }}>→ {after || '(empty)'}</Typography>
                </Box>
              )
            })}
          </Box>
        )}
      </DialogContent>
      <DialogActions sx={actionsSx}>
        <Button onClick={onClose} disabled={busy} sx={cancelButtonSx}>
          Cancel
        </Button>
        <Button
          variant="contained"
          onClick={() => onApply(rename)}
          disabled={busy || files.some((f) => !rename(titleOf(f)).trim())}
          startIcon={busyIcon(busy, <DriveFileRenameOutlineIcon />)}
          sx={{ textTransform: 'none' }}
        >
          {busy ? 'Applying…' : 'Apply'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

// Attributes the selection to an account, or clears its uploader.
export function SetUploaderDialog({ open, onClose, busy, count, noun, value, onChange, onConfirm }) {
  return (
    <Dialog open={open} onClose={() => !busy && onClose()} fullWidth maxWidth="xs" PaperProps={{ sx: dialogPaperSx }}>
      <DialogTitle sx={dialogTitleSx}>Set uploader</DialogTitle>
      <DialogContent>
        <DialogContentText sx={{ color: 'rgb(var(--fs-text) / max(0.667, var(--fs-least, 0)))', fontSize: 13.5, mb: 2 }}>
          Attribute {count} selected {noun}
          {count === 1 ? '' : 's'} to an account. This is how library content indexed from disk gets an owner, so it
          appears on their profile and comes under their edit and delete permissions.
        </DialogContentText>
        <UploaderPicker value={value} onChange={onChange} disabled={busy} />
      </DialogContent>
      <DialogActions sx={actionsSx}>
        <Button onClick={onClose} disabled={busy} sx={{ color: 'rgb(var(--fs-muted))' }}>
          Cancel
        </Button>
        <Button onClick={onConfirm} variant="contained" disabled={busy}>
          {busy ? 'Applying...' : 'Apply'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}
