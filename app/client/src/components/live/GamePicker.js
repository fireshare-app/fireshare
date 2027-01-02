import React from 'react'
import Autocomplete from '@mui/material/Autocomplete'
import Box from '@mui/material/Box'
import CircularProgress from '@mui/material/CircularProgress'
import InputBase from '@mui/material/InputBase'
import { GameService } from '../../services'
import { LIVE_COLORS as C } from './liveUi'

// The game a stream plays, picked the way the upload dialog picks one: the
// library's games are listed as soon as it opens and narrowed as you type, with
// SteamGridDB's results under them. A SteamGridDB game is added to the library, with
// its artwork, when the room is saved. Any name can also just be typed: with no
// SteamGridDB key set up, the library and typed names are all there is.
//
// value: { name, game_id } where game_id is the game's SteamGridDB id (a library
// game's own, custom games included), or null for a name typed by hand.

const SEARCH_DELAY_MS = 250
const LIBRARY = 'Already in library'
const STEAMGRIDDB = 'From SteamGridDB'

function year(epoch) {
  const n = Number(epoch)
  return Number.isFinite(n) && n > 0 ? new Date(n * 1000).getUTCFullYear() : null
}

// The SteamGridDB id an option stands for: a library game's steamgriddb_id, or a
// search result's id.
const sgidOf = (o) => (o?._source === 'db' ? o.steamgriddb_id : o?.id) || null

function GameIcon({ src, size }) {
  if (!src) return <Box sx={{ width: size, height: size, flexShrink: 0 }} />
  return (
    <Box
      component="img"
      src={src}
      alt=""
      onError={(e) => {
        e.currentTarget.style.visibility = 'hidden'
      }}
      sx={{ width: size, height: size, objectFit: 'contain', borderRadius: '3px', flexShrink: 0 }}
    />
  )
}

export default function GamePicker({ value, onChange, autoFocus }) {
  const [library, setLibrary] = React.useState([])
  const [found, setFound] = React.useState([])
  const [loading, setLoading] = React.useState(false)
  const timer = React.useRef(null)
  const latest = React.useRef('')

  React.useEffect(() => {
    let live = true
    GameService.getGames()
      .then((res) => {
        if (!live) return
        const games = (res.data || []).map((g) => ({ ...g, _source: 'db' }))
        setLibrary(games.sort((a, b) => a.name.localeCompare(b.name)))
      })
      .catch(() => {})
    return () => {
      live = false
    }
  }, [])

  const search = (query) => {
    clearTimeout(timer.current)
    latest.current = query
    if (!query || query.trim().length < 2) {
      setFound([])
      setLoading(false)
      return
    }
    setLoading(true)
    timer.current = setTimeout(async () => {
      try {
        const results = (await GameService.searchSteamGrid(query.trim())).data || []
        if (latest.current === query) setFound(results.map((r) => ({ ...r, _source: 'sgdb' })))
      } catch {
        if (latest.current === query) setFound([])
      } finally {
        if (latest.current === query) setLoading(false)
      }
    }, SEARCH_DELAY_MS)
  }
  React.useEffect(() => () => clearTimeout(timer.current), [])

  const text = value?.name || ''
  const options = React.useMemo(() => {
    const q = text.trim().toLowerCase()
    // Opened with a game already picked, or nothing typed: the whole library.
    const pickedName = value?.game_id && library.some((g) => sgidOf(g) === value.game_id && g.name === text)
    if (q.length < 2 || pickedName) return library
    const inLibrary = new Set(library.map(sgidOf).filter(Boolean))
    return [...library.filter((g) => g.name.toLowerCase().includes(q)), ...found.filter((r) => !inLibrary.has(r.id))]
  }, [library, found, text, value?.game_id])

  const picked = value?.game_id
    ? library.find((g) => sgidOf(g) === value.game_id) || { _source: 'sgdb', id: value.game_id, name: value.name }
    : null

  return (
    <Autocomplete
      freeSolo
      openOnFocus
      options={options}
      value={picked}
      inputValue={text}
      filterOptions={(x) => x}
      groupBy={(o) => (o._source === 'db' ? LIBRARY : STEAMGRIDDB)}
      getOptionLabel={(o) => (typeof o === 'string' ? o : o.name || '')}
      isOptionEqualToValue={(a, b) => sgidOf(a) === sgidOf(b)}
      loading={loading}
      onInputChange={(_, text, reason) => {
        if (reason === 'reset') return
        // Typing by hand lets go of a picked game: the name no longer matches it.
        onChange({ name: text.slice(0, 256), game_id: null })
        search(text)
      }}
      onChange={(_, picked) => {
        if (picked && typeof picked === 'object') onChange({ name: picked.name, game_id: sgidOf(picked) })
        else if (picked == null) onChange({ name: '', game_id: null })
      }}
      slotProps={{
        paper: {
          sx: {
            bgcolor: 'rgb(var(--fs-panel))',
            border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)',
            borderRadius: '8px',
            color: 'rgb(var(--fs-text))',
            boxShadow: '0 8px 32px #00000099',
            '& .MuiAutocomplete-noOptions, & .MuiAutocomplete-loading': { color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' },
            '& .MuiAutocomplete-groupLabel': {
              bgcolor: 'rgb(var(--fs-panel))',
              color: C.muted,
              fontSize: 13,
              lineHeight: '36px',
              px: '16px',
            },
            '& .MuiAutocomplete-groupUl .MuiAutocomplete-option': { pl: '16px' },
          },
        },
      }}
      renderOption={(props, o) => {
        const { key, ...rest } = props
        return (
          <Box
            component="li"
            key={`${o._source}-${o.id}`}
            {...rest}
            sx={{ display: 'flex', alignItems: 'center', gap: '10px', fontSize: 14 }}
          >
            <GameIcon src={o.icon_url} size={20} />
            <Box sx={{ flex: 1, minWidth: 0 }}>{o.name}</Box>
            {o._source === 'sgdb' && year(o.release_date) && (
              <Box sx={{ color: C.muted, fontSize: 12.5 }}>{year(o.release_date)}</Box>
            )}
          </Box>
        )
      }}
      renderInput={(params) => (
        <InputBase
          ref={params.InputProps.ref}
          inputProps={{ ...params.inputProps, 'aria-label': 'Game' }}
          autoFocus={autoFocus}
          placeholder="Search for a game, or type one"
          startAdornment={picked?.icon_url ? <GameIcon src={picked.icon_url} size={18} /> : null}
          endAdornment={loading ? <CircularProgress size={16} sx={{ color: C.muted }} /> : null}
          sx={{
            width: '100%',
            height: 38,
            px: '12px',
            gap: '8px',
            boxSizing: 'border-box',
            borderRadius: '9px',
            // As the Settings inputs (SettingsUI inputBaseSx); a picked game keeps a blue edge.
            border: `1px solid ${value?.game_id ? 'rgb(var(--fs-link) / 0.55)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.16)'}`,
            bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.04)',
            color: 'rgb(var(--fs-text))',
            fontSize: 14,
            transition: 'border-color 0.15s, box-shadow 0.15s',
            '& input::placeholder': { color: 'rgb(var(--fs-faint))', opacity: 1 },
            '&.Mui-focused': {
              borderColor: 'rgb(var(--fs-accent))',
              boxShadow: '0 0 0 3px rgb(var(--fs-accent) / 0.25)',
            },
          }}
        />
      )}
    />
  )
}
