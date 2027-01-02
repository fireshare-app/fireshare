import React from 'react'
import { Autocomplete, Box, IconButton, TextField, Typography } from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import GameSearch from '../game/GameSearch'
import TagChip from '../ui/TagChip'
import { tagNamed, tagOptionProps } from '../../common/tagGroups'
import { inputSx, labelSx, rowBoxSx } from './MediaModalShell'

// Edit-mode fields the video and image modals share.

// The linked game with a button to unlink it, or a search to link one.
export const GameField = ({ game, onLinked, onUnlink, onError }) => (
  <Box>
    <Typography sx={labelSx}>Game</Typography>
    {game ? (
      <Box sx={rowBoxSx}>
        {game.icon_url && (
          <img
            src={game.icon_url}
            alt=""
            onError={(e) => {
              e.currentTarget.style.display = 'none'
            }}
            style={{ width: 20, height: 20, objectFit: 'contain', borderRadius: 3, flexShrink: 0 }}
          />
        )}
        <Typography
          sx={{ fontSize: 14, color: 'rgb(var(--fs-text))', flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
        >
          {game.name}
        </Typography>
        <IconButton
          size="small"
          aria-label="Unlink game"
          onClick={onUnlink}
          sx={{ color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))', '&:hover': { color: 'rgb(var(--fs-text))' }, p: 0.25 }}
        >
          <CloseIcon sx={{ fontSize: 16 }} />
        </IconButton>
      </Box>
    ) : (
      <Box
        sx={{
          ...rowBoxSx,
          py: 0,
          overflow: 'hidden',
          '& .MuiInputBase-root': { color: 'rgb(var(--fs-text))', px: 0 },
          '& input::placeholder': { color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))', opacity: 1 },
          '& .MuiSvgIcon-root': { color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' },
        }}
      >
        <GameSearch onGameLinked={onLinked} onError={onError} placeholder="Search for a game..." />
      </Box>
    )}
  </Box>
)

// Tags as chips with a box to add more. Typing a name that doesn't exist yet
// creates it; a comma adds several at once. game is the media's, whose tags are
// listed first.
export const TagsField = ({ tags, allTags, game, onAdd, onRemove }) => {
  const [inputValue, setInputValue] = React.useState('')

  return (
    <Box>
      <Typography sx={labelSx}>Tags</Typography>
      <Autocomplete
        multiple
        freeSolo
        componentsProps={{ root: { sx: { '& .MuiAutocomplete-tag': { my: 0.25 } } } }}
        sx={{ '& .MuiOutlinedInput-root': { gap: 0.5 } }}
        // Grouped by game once any tag has one, with this media's game first.
        {...tagOptionProps(allTags, tags, game)}
        getOptionLabel={(option) => (typeof option === 'string' ? option : option.name)}
        value={tags}
        inputValue={inputValue}
        onInputChange={(_, v) => setInputValue(v)}
        // Enter only ever arrives here: the Autocomplete adds the highlighted
        // suggestion, or else what was typed, and clears the input. Adding on Enter in
        // onKeyDown as well sent the same new tag twice, and the second create failed.
        onChange={(_, newValues) => {
          if (newValues.length <= tags.length) return
          const added = newValues[newValues.length - 1]
          if (typeof added !== 'string') return onAdd(added)
          if (added.trim()) onAdd(tagNamed(added, allTags))
        }}
        renderTags={(value) =>
          value.map((tag) => (
            <TagChip key={tag.id} name={tag.name} color={tag.color} size="small" onDelete={() => onRemove(tag.id)} />
          ))
        }
        renderInput={(params) => (
          <TextField
            {...params}
            size="small"
            placeholder={tags.length === 0 ? 'Add a tag...' : ''}
            sx={inputSx}
            inputProps={{ ...params.inputProps, maxLength: 12 }}
            onKeyDown={(e) => {
              if (e.key === ',') {
                e.preventDefault()
                const parts = inputValue
                  .split(',')
                  .map((s) => s.trim())
                  .filter(Boolean)
                setInputValue('')
                parts.forEach((p) => onAdd(tagNamed(p, allTags)))
              }
            }}
          />
        )}
      />
    </Box>
  )
}
