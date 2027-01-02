import React from 'react'
import { Box, InputAdornment, TextField } from '@mui/material'
import SearchIcon from '@mui/icons-material/Search'
import { useDebounce } from '../../common/utils'

const Search = ({ searchHandler, placeholder, sx, autoFocus }) => {
  const [search, setSearch] = React.useState('')
  const debouncedSearch = useDebounce(search, 500)

  React.useEffect(() => searchHandler(debouncedSearch), [debouncedSearch, searchHandler])

  return (
    <Box {...sx}>
      <TextField
        size="small"
        fullWidth
        autoFocus={autoFocus}
        placeholder={placeholder}
        onChange={(e) => setSearch(e.target.value)}
        InputProps={{
          startAdornment: (
            <InputAdornment position="start">
              <SearchIcon sx={{ color: 'rgb(var(--fs-text) / max(0.376, var(--fs-least, 0)))' }} />
            </InputAdornment>
          ),
          sx: {
            borderRadius: '8px',
            bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
            color: 'rgb(var(--fs-text))',
            '& fieldset': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.149)' },
            '&:hover fieldset': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.333)' },
            '&.Mui-focused fieldset': { borderColor: 'rgb(var(--fs-accent))' },
            '& input::placeholder': { color: 'rgb(var(--fs-text) / max(0.376, var(--fs-least, 0)))', opacity: 1 },
          },
        }}
      />
    </Box>
  )
}

export default Search
