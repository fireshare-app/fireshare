import React from 'react'
import { Autocomplete, Button, Dialog, DialogActions, DialogContent, DialogTitle, TextField } from '@mui/material'
import { GameService, TagService } from '../../services'
import { dialogPaperSx, dialogTitleSx, inputSx } from '../../common/modalStyles'
import { tagKey, tagNamed, tagOptionProps } from '../../common/tagGroups'
import TagChip from '../ui/TagChip'

/**
 * Pick the tags to put on a selection. A name no tag has yet is passed on without an
 * id, for the caller to make.
 *
 * what: what is being tagged, e.g. "3 videos".
 * gameId: the game all of it is of, whose tags are listed first, or null.
 * onTag: called with the tags; the dialog stays busy until it settles.
 */
const TagMediaDialog = ({ open, what, gameId, onClose, onTag, alertHandler }) => {
  const [allTags, setAllTags] = React.useState([])
  const [game, setGame] = React.useState(null)
  const [picked, setPicked] = React.useState([])
  const [input, setInput] = React.useState('')
  const [busy, setBusy] = React.useState(false)

  React.useEffect(() => {
    if (!open) return
    setPicked([])
    setInput('')
    setGame(null)
    Promise.all([TagService.getTags(), gameId ? GameService.getGames() : null])
      .then(([tagsRes, gamesRes]) => {
        setAllTags(tagsRes.data || [])
        setGame(gamesRes?.data?.find((g) => g.id === gameId) || null)
      })
      .catch((err) => {
        console.error('Error fetching tags:', err)
        alertHandler({ open: true, type: 'error', message: 'Error fetching tags' })
      })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  // Typed names, several with commas between them, stand for the tags that have them.
  // Each tag is listed once.
  const pick = (values) => {
    const tags = values
      .flatMap((v) => (typeof v === 'string' ? v.split(',').map((name) => ({ name: name.trim() })) : [v]))
      .map((t) => (t.id || t.create ? t : tagNamed(t.name, allTags)))
    setPicked(tags.filter((t, i) => t.name && tags.findIndex((other) => tagKey(other.name) === tagKey(t.name)) === i))
    setInput('')
  }

  const handleTag = async () => {
    setBusy(true)
    await onTag(picked)
    setBusy(false)
  }

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth PaperProps={{ sx: dialogPaperSx }}>
      <DialogTitle sx={dialogTitleSx}>Tag {what}</DialogTitle>
      <DialogContent sx={{ pt: '8px !important' }}>
        <Autocomplete
          multiple
          freeSolo
          disabled={busy}
          componentsProps={{ root: { sx: { '& .MuiAutocomplete-tag': { my: 0.25 } } } }}
          sx={{ ...inputSx, '& .MuiOutlinedInput-root': { ...inputSx['& .MuiOutlinedInput-root'], gap: 0.5 } }}
          {...tagOptionProps(allTags, picked, game)}
          getOptionLabel={(option) => (typeof option === 'string' ? option : option.name)}
          value={picked}
          inputValue={input}
          onInputChange={(_, value) => setInput(value)}
          onChange={(_, values) => pick(values)}
          renderTags={(value, getTagProps) =>
            value.map((tag, index) => (
              <TagChip
                key={tag.id ?? `new-${index}`}
                name={tag.name}
                color={tag.color}
                size="small"
                onDelete={getTagProps({ index }).onDelete}
              />
            ))
          }
          renderInput={(params) => (
            <TextField
              {...params}
              placeholder={picked.length === 0 ? 'Select or create tags...' : ''}
              onKeyDown={(e) => {
                // Enter is the Autocomplete's own.
                if (e.key === ',' && input.trim()) {
                  e.preventDefault()
                  pick([...picked, input])
                }
              }}
            />
          )}
        />
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} sx={{ borderRadius: '8px', color: 'rgb(var(--fs-text))' }}>
          Cancel
        </Button>
        <Button
          onClick={handleTag}
          variant="contained"
          disabled={picked.length === 0 || busy}
          sx={{
            borderRadius: '8px',
            bgcolor: 'rgb(var(--fs-accent))',
            '&:hover': { bgcolor: 'rgb(var(--fs-button-hover))' },
          }}
        >
          Tag
        </Button>
      </DialogActions>
    </Dialog>
  )
}

export default TagMediaDialog
