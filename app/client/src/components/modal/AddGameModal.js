import React from 'react'
import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  Stack,
  Typography,
  useMediaQuery,
  useTheme,
} from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'

import { dialogPaperSx, dialogTitleSx, fullScreenDialogPaperSx, helperTextSx, inputSx } from '../../common/modalStyles'
import GameSearch from '../game/GameSearch'

/**
 * Add a game from the Games page by searching SteamGridDB, the same lookup used
 * when tagging media with a game, so a game no longer needs a video or image
 * before it can exist. Games SteamGridDB does not have go through the manual
 * form instead (`onManual`).
 *
 * `onAdded(game, { existed, warning })` receives the game as the server returned
 * it; `existed` is true when it was already in the library.
 */
const AddGameModal = ({ open, onClose, onAdded, onManual, isInLibrary, steamGridConfigured }) => {
  const theme = useTheme()
  const fullScreen = useMediaQuery(theme.breakpoints.down('sm'))
  const [error, setError] = React.useState(null)
  // GameSearch keeps its own state; remount it each time the dialog opens.
  const [searchKey, setSearchKey] = React.useState(0)

  React.useEffect(() => {
    if (!open) return
    setError(null)
    setSearchKey((k) => k + 1)
  }, [open])

  const handleLinked = (game, warning) => {
    onAdded(game, { existed: isInLibrary(game), warning })
  }

  const handleError = (err) => {
    const status = err?.response?.status
    setError(
      status === 403
        ? 'You do not have permission to add games.'
        : (typeof err?.response?.data === 'string' && err.response.data) ||
            'Could not add that game. Try again, or add it manually.',
    )
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      fullWidth
      maxWidth="sm"
      fullScreen={fullScreen}
      PaperProps={{ sx: fullScreen ? fullScreenDialogPaperSx : dialogPaperSx }}
    >
      <DialogTitle
        sx={{
          ...dialogTitleSx,
          px: 3,
          pt: 2.5,
          pb: 1.5,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        Add game
        <IconButton
          onClick={onClose}
          size="small"
          sx={{ color: '#FFFFFF66', '&:hover': { color: 'white', bgcolor: '#FFFFFF14' } }}
        >
          <CloseIcon fontSize="small" />
        </IconButton>
      </DialogTitle>
      <DialogContent sx={{ px: 3, pt: '8px !important', pb: 1 }}>
        <Stack spacing={2}>
          <Typography sx={helperTextSx}>
            {steamGridConfigured === false
              ? 'SteamGridDB is not connected, so only games added by hand show up here. Add an API key in Settings to search SteamGridDB.'
              : 'Search SteamGridDB and pick a game. It is added with its artwork, the same as tagging a video with it.'}
          </Typography>

          {error ? (
            <Alert severity="error" variant="outlined" onClose={() => setError(null)}>
              {error}
            </Alert>
          ) : null}

          <Box>
            <GameSearch
              key={searchKey}
              autoFocus
              placeholder="Search for a game..."
              onGameLinked={handleLinked}
              onError={handleError}
              sx={{ ...inputSx, '& .MuiOutlinedInput-notchedOutline': { border: '1px solid #FFFFFF26' } }}
            />
          </Box>
        </Stack>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2.5, pt: 1.5, gap: 1, justifyContent: 'space-between' }}>
        <Button
          onClick={onManual}
          sx={{ color: '#3399FF', textTransform: 'none', '&:hover': { bgcolor: '#3399FF14' } }}
        >
          Not on SteamGridDB? Add it manually
        </Button>
        <Button onClick={onClose} sx={{ color: '#FFFFFF80', '&:hover': { color: 'white', bgcolor: '#FFFFFF0F' } }}>
          Cancel
        </Button>
      </DialogActions>
    </Dialog>
  )
}

export default AddGameModal
