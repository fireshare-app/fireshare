import React from 'react'
import Autocomplete from '@mui/material/Autocomplete'
import Box from '@mui/material/Box'
import CircularProgress from '@mui/material/CircularProgress'
import InputBase from '@mui/material/InputBase'
import { GameService } from '../../services'
import { LIVE_COLORS as C } from './liveUi'

// The game a stream plays. Typing searches SteamGridDB (and the library's own
// games), as the library's game pickers do; picking a result brings its artwork,
// which the server fetches into the library when the room is saved. Any name can
// also just be typed: with no SteamGridDB key set up, that is all there is.
//
// value: { name, game_id } where game_id is the picked game's SteamGridDB id, or
// null for a name typed by hand.

const SEARCH_DELAY_MS = 250

function year(epoch) {
  const n = Number(epoch)
  return Number.isFinite(n) && n > 0 ? new Date(n * 1000).getUTCFullYear() : null
}

export default function GamePicker({ value, onChange, autoFocus }) {
  const [options, setOptions] = React.useState([])
  const [loading, setLoading] = React.useState(false)
  const timer = React.useRef(null)
  const latest = React.useRef('')

  const search = (query) => {
    clearTimeout(timer.current)
    latest.current = query
    if (!query || query.trim().length < 2) {
      setOptions([])
      setLoading(false)
      return
    }
    setLoading(true)
    timer.current = setTimeout(async () => {
      try {
        const results = (await GameService.searchSteamGrid(query.trim())).data || []
        if (latest.current === query) setOptions(results.slice(0, 12))
      } catch {
        if (latest.current === query) setOptions([])
      } finally {
        if (latest.current === query) setLoading(false)
      }
    }, SEARCH_DELAY_MS)
  }
  React.useEffect(() => () => clearTimeout(timer.current), [])

  const picked = value?.game_id ? { id: value.game_id, name: value.name } : null

  return (
    <Autocomplete
      freeSolo
      options={options}
      value={picked}
      inputValue={value?.name || ''}
      filterOptions={(x) => x}
      getOptionLabel={(o) => (typeof o === 'string' ? o : o.name || '')}
      isOptionEqualToValue={(a, b) => a.id === b.id}
      loading={loading}
      onInputChange={(_, text, reason) => {
        if (reason === 'reset') return
        // Typing by hand lets go of a picked game: the name no longer matches it.
        onChange({ name: text.slice(0, 256), game_id: null })
        search(text)
      }}
      onChange={(_, picked) => {
        if (picked && typeof picked === 'object') onChange({ name: picked.name, game_id: picked.id })
        else if (picked == null) onChange({ name: '', game_id: null })
      }}
      slotProps={{
        paper: {
          sx: {
            bgcolor: '#0b132b',
            border: '1px solid #FFFFFF1A',
            borderRadius: '8px',
            color: 'white',
            boxShadow: '0 8px 32px #00000099',
            '& .MuiAutocomplete-noOptions, & .MuiAutocomplete-loading': { color: '#FFFFFF66' },
          },
        },
      }}
      renderOption={(props, o) => {
        const { key, ...rest } = props
        return (
          <Box component="li" key={key} {...rest} sx={{ display: 'flex', gap: '8px', fontSize: 14 }}>
            <Box sx={{ flex: 1, minWidth: 0 }}>{o.name}</Box>
            {year(o.release_date) && <Box sx={{ color: C.muted, fontSize: 12.5 }}>{year(o.release_date)}</Box>}
          </Box>
        )
      }}
      renderInput={(params) => (
        <InputBase
          ref={params.InputProps.ref}
          inputProps={{ ...params.inputProps, 'aria-label': 'Game' }}
          autoFocus={autoFocus}
          placeholder="Search for a game, or type one"
          endAdornment={loading ? <CircularProgress size={16} sx={{ color: C.muted }} /> : null}
          sx={{
            width: '100%',
            height: 38,
            px: '12px',
            boxSizing: 'border-box',
            borderRadius: '9px',
            // As the Settings inputs (SettingsUI inputBaseSx); a picked game keeps a blue edge.
            border: `1px solid ${value?.game_id ? 'rgba(102, 178, 255, 0.55)' : 'rgba(255, 255, 255, 0.16)'}`,
            bgcolor: 'rgba(255, 255, 255, 0.04)',
            color: '#fff',
            fontSize: 14,
            transition: 'border-color 0.15s, box-shadow 0.15s',
            '& input::placeholder': { color: '#8A9BAD', opacity: 1 },
            '&.Mui-focused': { borderColor: '#3399FF', boxShadow: '0 0 0 3px rgba(51, 153, 255, 0.25)' },
          }}
        />
      )}
    />
  )
}
