import React from 'react'
import ReactDOM from 'react-dom'
import { motion } from 'framer-motion'
import TagChip from '../components/ui/TagChip'
import {
  Box,
  Grid,
  Typography,
  Checkbox,
  Button,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  FormControlLabel,
  Autocomplete,
  Popover,
  TextField,
} from '@mui/material'
import DeleteIcon from '@mui/icons-material/Delete'
import AddIcon from '@mui/icons-material/Add'
import LocalOfferIcon from '@mui/icons-material/LocalOffer'
import { useNavigate } from 'react-router-dom'
import { SketchPicker } from 'react-color'
import { GameService, TagService } from '../services'
import { TAG_COLORS, randomTagColor } from '../common/tagColors'
import { tagSections } from '../common/tagGroups'
import SnackbarAlert from '../components/alert/SnackbarAlert'
import { getImageThumbnailUrl, getPosterUrl } from '../common/utils'
import { alsoDeleteVideos, plural } from '../common/trash'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import EmptyState, { NoResults } from '../components/ui/EmptyState'
import CardEditButton from '../components/cards/CardEditButton'
import SelectionCheckbox from '../components/cards/SelectionCheckbox'
import SelectionToolbar from '../components/selection/SelectionToolbar'
import useSelection from '../components/selection/useSelection'
import { labelSx, inputSx, dialogPaperSx, dialogTitleSx } from '../common/modalStyles'

const DEFAULT_TAG_COLOR = '#1a3a5c'

const normalizeTagColor = (hex) => {
  if (!hex || hex.length < 7) return hex
  const r = parseInt(hex.slice(1, 3), 16) / 255,
    g = parseInt(hex.slice(3, 5), 16) / 255,
    b = parseInt(hex.slice(5, 7), 16) / 255
  const max = Math.max(r, g, b),
    min = Math.min(r, g, b),
    d = max - min
  let h = 0,
    s = 0,
    l = (max + min) / 2
  if (d) {
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min)
    h = (max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4) / 6
  }
  l = Math.max(0.15, Math.min(0.55, l))
  s = Math.min(s, 0.65)
  const q = l < 0.5 ? l * (1 + s) : l + s - l * s,
    p = 2 * l - q
  const hf = (t) => {
    t = ((t % 1) + 1) % 1
    return Math.round(
      255 * (t < 1 / 6 ? p + (q - p) * 6 * t : t < 0.5 ? q : t < 2 / 3 ? p + (q - p) * (2 / 3 - t) * 6 : p),
    )
      .toString(16)
      .padStart(2, '0')
  }
  return `#${hf(h + 1 / 3)}${hf(h)}${hf(h - 1 / 3)}`
}

const cardBorderColor = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
  const factor = (Math.max(r, g, b) + Math.min(r, g, b)) / 510 < 0.25 ? 2.5 : 0.3
  return `#${[r, g, b]
    .map((c) =>
      Math.min(255, Math.round(c * factor))
        .toString(16)
        .padStart(2, '0'),
    )
    .join('')}`
}

// "3 videos · 1 image", without the kind there is none of.
const mediaCounts = ({ video_count: videos = 0, image_count: images = 0 }) =>
  [videos > 0 && plural(videos, 'video'), images > 0 && plural(images, 'image')].filter(Boolean).join(' · ') ||
  plural(0, 'item')

// A tag's card shows one of its videos, or one of its images when it has no videos.
const previewUrl = (tag) =>
  tag.preview_video_id
    ? getPosterUrl(tag.preview_video_id)
    : tag.preview_image_id && getImageThumbnailUrl(tag.preview_image_id)

const Tags = ({ authenticated, searchText, can = () => false }) => {
  // Making a tag needs manage_tags; anyone else only browses them.
  const canManageTags = authenticated && can('manage_tags')
  const [tags, setTags] = React.useState([])
  const [loading, setLoading] = React.useState(true)
  const [deleteDialogOpen, setDeleteDialogOpen] = React.useState(false)
  const [deleteAssociatedVideos, setDeleteAssociatedVideos] = React.useState(false)
  const [newTagDialogOpen, setNewTagDialogOpen] = React.useState(false)
  const [newTagName, setNewTagName] = React.useState('')
  const [newTagColor, setNewTagColor] = React.useState('#1a3a5c')
  const [colorPickerAnchorEl, setColorPickerAnchorEl] = React.useState(null)
  const [editingTag, setEditingTag] = React.useState(null)
  // The game the tag in the dialog belongs to, or null for a general tag.
  const [newTagGame, setNewTagGame] = React.useState(null)
  const [games, setGames] = React.useState([])
  // Why the last save was refused (the name is taken), shown under the name.
  const [tagError, setTagError] = React.useState('')
  const [toolbarTarget, setToolbarTarget] = React.useState(null)
  const [alert, setAlert] = React.useState({ open: false })
  const navigate = useNavigate()

  const filteredTags = React.useMemo(() => {
    if (!searchText) return tags
    return tags.filter((t) => (t.name || '').toLowerCase().includes(searchText.toLowerCase()))
  }, [tags, searchText])

  const loadTags = React.useCallback(() => {
    TagService.getTags()
      .then((res) => {
        setTags(res.data)
        setLoading(false)
      })
      .catch((err) => {
        console.error('Error fetching tags:', err)
        setLoading(false)
      })
  }, [])

  React.useEffect(() => {
    loadTags()
  }, [loadTags])

  React.useEffect(() => {
    setToolbarTarget(document.getElementById('navbar-toolbar-extra'))
  }, [])

  // The games a tag can be put under, for the dialog.
  React.useEffect(() => {
    if (!canManageTags) return
    GameService.getGames()
      .then((res) => setGames([...(res.data || [])].sort((a, b) => (a.name || '').localeCompare(b.name || ''))))
      .catch(() => setGames([]))
  }, [canManageTags])

  const sections = React.useMemo(() => tagSections(filteredTags), [filteredTags])
  const selection = useSelection(
    React.useMemo(() => sections.flatMap((section) => section.tags.map((t) => t.id)), [sections]),
  )
  const selectedTags = selection.selected

  const closeTagDialog = () => {
    setNewTagDialogOpen(false)
    setColorPickerAnchorEl(null)
  }

  // A new tag starts on one of the suggested colours, picked at random.
  const openNewTagDialog = () => {
    setEditingTag(null)
    setNewTagName('')
    setNewTagColor(randomTagColor(tags))
    setNewTagGame(null)
    setTagError('')
    setNewTagDialogOpen(true)
  }

  // The server's reason for refusing a tag, e.g. that its name is taken.
  const tagErrorMessage = (err, fallback) => {
    const data = err.response?.data
    return (typeof data === 'string' ? data : data?.error) || fallback
  }

  const handleDeleteConfirm = async () => {
    const tagIds = Array.from(selectedTags)
    const results = await Promise.allSettled(tagIds.map((tagId) => TagService.deleteTag(tagId, deleteAssociatedVideos)))
    const failedIds = tagIds.filter((_, i) => results[i].status === 'rejected')
    loadTags()
    setDeleteDialogOpen(false)
    setDeleteAssociatedVideos(false)
    if (failedIds.length) {
      // The server refuses to delete videos the user cannot delete, so keep the
      // tags that were refused selected and say why.
      const err = results.find((r) => r.status === 'rejected').reason
      console.error('Error deleting tags:', err)
      selection.select(failedIds)
      setAlert({ open: true, type: 'error', message: err.response?.data || 'Error deleting tags' })
      return
    }
    selection.stop()
  }

  const handleTagClick = (tagId, shiftKey) => {
    if (selection.active) {
      selection.toggle(tagId, shiftKey)
    } else {
      navigate(`/tags/${tagId}`)
    }
  }

  const handleCreateTag = async () => {
    if (!newTagName.trim()) return
    try {
      await TagService.createTag({ name: newTagName.trim(), color: newTagColor, game_id: newTagGame?.id ?? null })
      loadTags()
      closeTagDialog()
    } catch (err) {
      console.error('Error creating tag:', err)
      setTagError(tagErrorMessage(err, 'The tag could not be created.'))
    }
  }

  const handleOpenEditTag = (tag) => {
    setEditingTag(tag)
    setNewTagName(tag.name || '')
    setNewTagColor(tag.color || DEFAULT_TAG_COLOR)
    setNewTagGame(tag.game ? games.find((g) => g.id === tag.game.id) || tag.game : null)
    setTagError('')
    setNewTagDialogOpen(true)
  }

  const handleSaveTag = async () => {
    if (editingTag) {
      if (!newTagName.trim()) return
      try {
        await TagService.updateTag(editingTag.id, {
          name: newTagName.trim(),
          color: newTagColor,
          game_id: newTagGame?.id ?? null,
        })
        loadTags()
        closeTagDialog()
      } catch (err) {
        console.error('Error updating tag:', err)
        setTagError(tagErrorMessage(err, 'The tag could not be saved.'))
      }
    } else {
      handleCreateTag()
    }
  }

  if (loading) return <LoadingSpinner />

  return (
    <>
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert({ ...alert, open })}>
        {alert.message}
      </SnackbarAlert>
      {toolbarTarget &&
        canManageTags &&
        ReactDOM.createPortal(
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'nowrap', minWidth: 0 }}>
            {!selection.active && (
              <Button
                variant="outlined"
                startIcon={<AddIcon />}
                onClick={openNewTagDialog}
                sx={{
                  height: 38,
                  width: 120,
                  flexShrink: 0,
                  color: 'white',
                  borderRadius: '8px',
                  bgcolor: 'rgb(var(--fs-accent))',
                  '&:hover': { bgcolor: 'rgb(var(--fs-button-hover))' },
                }}
              >
                New Tag
              </Button>
            )}
            <SelectionToolbar
              selection={selection}
              actions={[
                { label: 'Delete', Icon: DeleteIcon, danger: true, onClick: () => setDeleteDialogOpen(true) },
              ]}
            />
          </Box>,
          toolbarTarget,
        )}
      {/* Padding is for the grid; the empty state brings its own, like the other pages. */}
      <Box sx={{ p: filteredTags.length === 0 ? 0 : 3 }}>
        {filteredTags.length === 0 ? (
          tags.length === 0 ? (
            <EmptyState
              icon={LocalOfferIcon}
              title="No tags yet"
              description={
                canManageTags
                  ? 'Tags group related videos and images so they’re easy to find. Create one, then add it to any video or image.'
                  : 'Tags group related videos and images so they’re easy to find. None have been made yet.'
              }
              primaryAction={canManageTags ? { label: 'New tag', icon: AddIcon, onClick: openNewTagDialog } : undefined}
            />
          ) : (
            <NoResults query={searchText} />
          )
        ) : (
          sections.map((section) => (
            <Box key={section.key} sx={{ '&:not(:last-of-type)': { mb: 4 } }}>
              {section.title && (
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5 }}>
                  {section.game?.icon_url && (
                    <img
                      src={section.game.icon_url}
                      alt=""
                      onError={(e) => {
                        e.currentTarget.style.display = 'none'
                      }}
                      style={{ width: 22, height: 22, objectFit: 'contain', borderRadius: 4 }}
                    />
                  )}
                  <Typography sx={{ fontWeight: 700, fontSize: 16, color: 'rgb(var(--fs-text))' }}>{section.title}</Typography>
                  <Typography sx={{ fontSize: 13, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))' }}>
                    {section.tags.length} tag{section.tags.length !== 1 ? 's' : ''}
                  </Typography>
                </Box>
              )}
              <Grid container spacing={1.5}>
                {section.tags.map((tag, index) => {
                  const isSelected = selectedTags.has(tag.id)
                  const color = normalizeTagColor(tag.color || '#1a3a5c')
                  const preview = previewUrl(tag)

                  return (
                    <Grid item xs={12} sm={6} md={4} lg={3} xl={2} key={tag.id}>
                      <motion.div
                        initial={{ opacity: 0, y: 16 }}
                        animate={{ opacity: 1, y: 0 }}
                        transition={{ duration: 0.25, delay: index * 0.035 }}
                      >
                        <Box
                          onClick={(e) => handleTagClick(tag.id, e.shiftKey)}
                          onMouseDown={(e) => selection.active && e.shiftKey && e.preventDefault()}
                          sx={{
                            position: 'relative',
                            height: 140,
                            borderRadius: 2,
                            overflow: 'hidden',
                            cursor: 'pointer',
                            border: '2px solid',
                            borderColor: isSelected ? 'rgb(var(--fs-accent-strong))' : cardBorderColor(color),
                            ...(!preview && { bgcolor: `${color}44` }),
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            gap: 0.25,
                            py: 2,
                            transition: 'transform 0.2s ease, box-shadow 0.2s ease',
                            '&:hover': {
                              transform: 'scale(1.03)',
                              boxShadow: `inset 0 0 0 1px ${cardBorderColor(color)}, 0 8px 32px #00000088, 0 4px 20px ${color}44`,
                            },
                            boxShadow: `inset 0 0 0 1px ${cardBorderColor(color)}, 0 4px 16px #00000066`,
                          }}
                        >
                          {preview && (
                            <>
                              <Box
                                sx={{
                                  position: 'absolute',
                                  inset: 0,
                                  backgroundImage: `url(${preview})`,
                                  backgroundSize: 'cover',
                                  backgroundPosition: 'center',
                                  filter: 'saturate(0.25)',
                                  zIndex: 0,
                                }}
                              ></Box>
                              <Box
                                sx={{
                                  position: 'absolute',
                                  inset: 0,
                                  bgcolor: color,
                                  mixBlendMode: 'multiply',
                                  zIndex: 0,
                                }}
                              ></Box>
                              <Box
                                sx={{
                                  position: 'absolute',
                                  inset: 0,
                                  bgcolor: '#00000077',
                                  zIndex: 0,
                                }}
                              ></Box>
                            </>
                          )}
                          <SelectionCheckbox
                            editMode={selection.active}
                            selected={isSelected}
                            onToggle={canManageTags && ((shiftKey) => selection.toggle(tag.id, shiftKey))}
                          />
                          {canManageTags && !selection.active && (
                            <CardEditButton label="Edit tag" onClick={() => handleOpenEditTag(tag)} />
                          )}
                          <Box
                            sx={{
                              position: 'relative',
                              zIndex: 1,
                              display: 'flex',
                              flexDirection: 'column',
                              alignItems: 'center',
                              gap: 0.25,
                              px: 2,
                              width: '100%',
                            }}
                          >
                            <Typography
                              sx={{
                                fontWeight: 800,
                                fontSize:
                                  tag.name.length <= 4
                                    ? 40
                                    : tag.name.length <= 6
                                      ? 32
                                      : tag.name.length <= 8
                                        ? 26
                                        : tag.name.length <= 10
                                          ? 20
                                          : 17,
                                color: 'rgb(var(--fs-text))',
                                textAlign: 'center',
                                lineHeight: 1.2,
                                fontFamily:
                                  '"Montserrat",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif',
                                width: '100%',
                              }}
                            >
                              {tag.name.replace(/_/g, ' ')}
                            </Typography>
                            <Typography
                              sx={{
                                fontSize: 13,
                                color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))',
                                textAlign: 'center',
                                textTransform: 'uppercase',
                                letterSpacing: '0.08em',
                              }}
                            >
                              {mediaCounts(tag)}
                            </Typography>
                          </Box>
                        </Box>
                      </motion.div>
                    </Grid>
                  )
                })}
              </Grid>
            </Box>
          ))
        )}

        {/* Delete Confirmation Dialog */}
        <Dialog open={deleteDialogOpen} onClose={() => setDeleteDialogOpen(false)} PaperProps={{ sx: dialogPaperSx }}>
          <DialogTitle sx={dialogTitleSx}>
            Delete {selectedTags.size} Tag{selectedTags.size > 1 ? 's' : ''}?
          </DialogTitle>
          <DialogContent>
            <Typography sx={{ mb: 2, fontSize: 14, color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))' }}>
              Are you sure you want to delete the selected tag{selectedTags.size > 1 ? 's' : ''}?
            </Typography>
            <FormControlLabel
              control={
                <Checkbox
                  checked={deleteAssociatedVideos}
                  onChange={(e) => setDeleteAssociatedVideos(e.target.checked)}
                  sx={{ color: 'error.main', '&.Mui-checked': { color: 'error.main' } }}
                />
              }
              label={alsoDeleteVideos(selectedTags.size)}
            />
          </DialogContent>
          <DialogActions>
            <Button
              onClick={() => {
                setDeleteDialogOpen(false)
                setDeleteAssociatedVideos(false)
              }}
              sx={{ borderRadius: '8px', color: 'rgb(var(--fs-text))', borderColor: 'rgb(var(--fs-text))' }}
            >
              Cancel
            </Button>
            <Button onClick={handleDeleteConfirm} variant="contained" color="error" sx={{ borderRadius: '8px' }}>
              Delete
            </Button>
          </DialogActions>
        </Dialog>

        {/* Create / Edit Tag Dialog */}
        <Dialog
          open={newTagDialogOpen}
          onClose={closeTagDialog}
          TransitionProps={{ onExited: () => setEditingTag(null) }}
          PaperProps={{ sx: dialogPaperSx }}
        >
          <DialogTitle sx={dialogTitleSx}>{editingTag ? 'Edit Tag' : 'Create New Tag'}</DialogTitle>
          <DialogContent
            sx={{ display: 'flex', flexDirection: 'column', gap: 2, pt: '20px !important', minWidth: 300 }}
          >
            <Box>
              <Typography sx={labelSx}>Tag Name</Typography>
              <TextField
                autoFocus
                value={newTagName}
                onChange={(e) => {
                  setNewTagName(e.target.value)
                  setTagError('')
                }}
                onKeyDown={(e) => e.key === 'Enter' && handleSaveTag()}
                fullWidth
                error={Boolean(tagError)}
                helperText={tagError || undefined}
                sx={inputSx}
                inputProps={{ maxLength: 12 }}
              />
            </Box>
            <Box>
              <Typography sx={labelSx}>Game (optional)</Typography>
              <Autocomplete
                options={games}
                value={newTagGame}
                onChange={(_, game) => setNewTagGame(game)}
                getOptionLabel={(game) => game.name || ''}
                isOptionEqualToValue={(option, value) => option.id === value.id}
                noOptionsText="No games in the library yet"
                renderOption={(props, game) => (
                  <Box component="li" {...props} key={game.id} sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                    {game.icon_url && (
                      <img
                        src={game.icon_url}
                        alt=""
                        onError={(e) => {
                          e.currentTarget.style.display = 'none'
                        }}
                        style={{ width: 20, height: 20, objectFit: 'contain', borderRadius: 3 }}
                      />
                    )}
                    {game.name}
                  </Box>
                )}
                renderInput={(params) => (
                  <TextField {...params} size="small" placeholder="General: not tied to a game" sx={inputSx} />
                )}
              />
              <Typography sx={{ mt: 0.75, fontSize: 12, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))' }}>
                Tags for a game are listed first when you tag one of its clips.
              </Typography>
            </Box>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
              <Typography sx={labelSx}>Color</Typography>
              <Box
                onClick={(e) => setColorPickerAnchorEl(e.currentTarget)}
                sx={{
                  width: 36,
                  height: 36,
                  borderRadius: 1,
                  bgcolor: newTagColor,
                  cursor: 'pointer',
                  border: '2px solid rgb(var(--fs-tint, var(--fs-text)) / 0.3)',
                }}
              />
              <TagChip name={newTagName || 'Preview'} color={newTagColor} />
            </Box>
            <Popover
              open={Boolean(colorPickerAnchorEl)}
              anchorEl={colorPickerAnchorEl}
              onClose={() => setColorPickerAnchorEl(null)}
              anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }}
              transformOrigin={{ vertical: 'top', horizontal: 'left' }}
            >
              <SketchPicker
                color={newTagColor}
                presetColors={TAG_COLORS}
                disableAlpha
                onChangeComplete={(color) => setNewTagColor(color.hex)}
                styles={{
                  default: {
                    picker: { background: '#1e1e2e', boxShadow: '0 4px 20px rgba(0,0,0,0.5)' },
                    label: { color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))' },
                    hash: { color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))', background: '#2a2a3e' },
                    input: { color: '#fff', background: '#2a2a3e', border: '1px solid #444', boxShadow: 'none' },
                  },
                }}
              />
            </Popover>
          </DialogContent>
          <DialogActions>
            <Button onClick={closeTagDialog} sx={{ borderRadius: '8px', color: 'rgb(var(--fs-text))', borderColor: 'rgb(var(--fs-text))' }}>
              Cancel
            </Button>
            <Button
              onClick={handleSaveTag}
              variant="contained"
              disabled={!newTagName.trim()}
              sx={{ borderRadius: '8px', bgcolor: 'rgb(var(--fs-accent))', '&:hover': { bgcolor: 'rgb(var(--fs-button-hover))' } }}
            >
              {editingTag ? 'Save' : 'Create'}
            </Button>
          </DialogActions>
        </Dialog>
      </Box>
    </>
  )
}

export default Tags
