import React from 'react'
import {
  Autocomplete,
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  InputAdornment,
  TextField,
} from '@mui/material'
import { GameService } from '../../services'
import { dialogPaperSx, dialogTitleSx, inputSx } from '../../common/modalStyles'

const fromLibrary = (games) => games.map((g) => ({ ...g, _source: 'db' }))

/**
 * Pick the game to link a selection to: one in the library, or one from SteamGridDB,
 * which is added to the library when picked.
 *
 * what: what is being linked, e.g. "3 videos".
 * onLink: called with the game; the dialog stays busy until it settles.
 */
const LinkGameDialog = ({ open, what, onClose, onLink, alertHandler }) => {
  const [games, setGames] = React.useState([])
  const [options, setOptions] = React.useState([])
  const [game, setGame] = React.useState(null)
  const [input, setInput] = React.useState('')
  const [searching, setSearching] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  // Only the latest search may set the options: answers can arrive out of order.
  const searchRef = React.useRef(0)

  React.useEffect(() => {
    if (!open) return
    setGame(null)
    setInput('')
    setOptions([])
    GameService.getGames()
      .then((res) => {
        setGames(res.data || [])
        setOptions(fromLibrary(res.data || []))
      })
      .catch((err) => {
        console.error('Error fetching games:', err)
        alertHandler({ open: true, type: 'error', message: 'Error fetching games' })
      })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const handleInputChange = async (_, value, reason) => {
    setInput(value)
    const search = ++searchRef.current
    setSearching(false)
    // Picking a game puts its name in the field, which is not a search.
    if (reason === 'reset') return
    if (!value || value.length < 2) {
      setOptions(fromLibrary(games))
      return
    }
    setSearching(true)
    let found = []
    try {
      found = (await GameService.searchSteamGrid(value)).data || []
    } catch {
      // No SteamGridDB key, or it can't be reached: the library's games still match.
    }
    if (search !== searchRef.current) return
    const known = new Set(games.map((g) => g.steamgriddb_id))
    setOptions([
      ...fromLibrary(games.filter((g) => g.name.toLowerCase().includes(value.toLowerCase()))),
      ...found.filter((g) => !known.has(g.id)).map((g) => ({ ...g, _source: 'sgdb' })),
    ])
    setSearching(false)
  }

  const handleChange = async (_, picked) => {
    if (!picked || picked._source === 'db') {
      setGame(picked)
      return
    }
    setBusy(true)
    try {
      const created = (await GameService.addSteamGridGame(picked.id, picked.name, picked.release_date)).data
      setGames((prev) => [...prev, created])
      setGame({ ...created, _source: 'db' })
    } catch (err) {
      console.error('Error adding game:', err)
      alertHandler({ open: true, type: 'error', message: `Couldn’t add ${picked.name}.` })
      setGame(null)
    }
    setBusy(false)
  }

  const handleLink = async () => {
    setBusy(true)
    await onLink(game)
    setBusy(false)
  }

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth PaperProps={{ sx: dialogPaperSx }}>
      <DialogTitle sx={dialogTitleSx}>Link {what} to a game</DialogTitle>
      <DialogContent sx={{ pt: '8px !important' }}>
        <Autocomplete
          options={options}
          getOptionLabel={(o) => o.name || ''}
          groupBy={(o) => (o._source === 'db' ? 'Already in library' : 'From SteamGridDB')}
          value={game}
          inputValue={input}
          onInputChange={handleInputChange}
          onChange={handleChange}
          loading={searching}
          disabled={busy}
          filterOptions={(x) => x}
          isOptionEqualToValue={(option, value) => option._source === value._source && option.id === value.id}
          renderInput={(params) => (
            <TextField
              {...params}
              size="small"
              placeholder="Search for a game..."
              sx={inputSx}
              InputProps={{
                ...params.InputProps,
                endAdornment: (
                  <>
                    {(searching || busy) && (
                      <InputAdornment position="end">
                        <CircularProgress size={16} sx={{ mr: 1 }} />
                      </InputAdornment>
                    )}
                    {params.InputProps.endAdornment}
                  </>
                ),
              }}
            />
          )}
          renderOption={(props, option) => (
            <Box
              component="li"
              {...props}
              key={`${option._source}-${option.id}`}
              sx={{ display: 'flex', alignItems: 'center', gap: 1 }}
            >
              {option.icon_url && (
                <img
                  src={option.icon_url}
                  alt=""
                  onError={(e) => {
                    e.currentTarget.style.display = 'none'
                  }}
                  style={{ width: 20, height: 20, objectFit: 'contain', borderRadius: 3, flexShrink: 0 }}
                />
              )}
              {option.name}
              {option._source === 'sgdb' &&
                option.release_date &&
                ` (${new Date(option.release_date * 1000).getFullYear()})`}
            </Box>
          )}
        />
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} sx={{ borderRadius: '8px', color: 'rgb(var(--fs-text))' }}>
          Cancel
        </Button>
        <Button
          onClick={handleLink}
          variant="contained"
          disabled={!game || busy}
          sx={{
            borderRadius: '8px',
            bgcolor: 'rgb(var(--fs-accent))',
            '&:hover': { bgcolor: 'rgb(var(--fs-button-hover))' },
          }}
        >
          Link
        </Button>
      </DialogActions>
    </Dialog>
  )
}

export default LinkGameDialog
