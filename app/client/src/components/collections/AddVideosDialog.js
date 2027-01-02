import React from 'react'
import {
  Alert,
  Box,
  Button,
  Checkbox,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  InputAdornment,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import SearchIcon from '@mui/icons-material/Search'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import { CollectionService, VideoService } from '../../services'
import { getPosterUrl, toHHMMSS, useMobileFullScreenDialog } from '../../common/utils'
import { checkboxSx, dialogTitleSx, inputSx } from '../../common/modalStyles'
import { formatVideoDate } from './CollectionVideoRow'

// Enough to scroll through comfortably; a search narrows a big library down.
const RENDER_LIMIT = 200

/**
 * Pick videos already in the library and link them into a collection.
 *
 * Mirrors the server's rule (collection.may_link_video): a private video can
 * only be added by someone who could edit it, so those show disabled rather
 * than failing on save.
 */
const AddVideosDialog = ({ open, collection, existingIds, currentUser, can = () => false, onClose, onAdded }) => {
  const dialogProps = useMobileFullScreenDialog()
  const [videos, setVideos] = React.useState(null)
  const [query, setQuery] = React.useState('')
  const [selected, setSelected] = React.useState([])
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState(null)

  React.useEffect(() => {
    if (!open) return
    setQuery('')
    setSelected([])
    setError(null)
    setSaving(false)
    setVideos(null)
    VideoService.getVideos('updated_at desc')
      .then((res) => setVideos(res.data?.videos || []))
      .catch(() => {
        setVideos([])
        setError('Could not load your library.')
      })
  }, [open])

  const mayLink = React.useCallback(
    (video) =>
      !video.info?.private ||
      can('edit_any') ||
      (can('edit_own') && Boolean(currentUser?.username) && video.uploader?.username === currentUser.username),
    [can, currentUser?.username],
  )

  const filtered = React.useMemo(() => {
    if (!videos) return []
    const needle = query.trim().toLowerCase()
    if (!needle) return videos
    return videos.filter(
      (v) =>
        (v.info?.title || '').toLowerCase().includes(needle) ||
        (v.info?.description || '').toLowerCase().includes(needle),
    )
  }, [videos, query])

  const selectable = filtered.filter((v) => !existingIds.has(v.video_id) && mayLink(v))
  const selectedSet = new Set(selected)
  const allVisibleSelected = selectable.length > 0 && selectable.every((v) => selectedSet.has(v.video_id))

  // Kept in the order picked, which is the order they join the collection in.
  const toggle = (id) => setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))

  const toggleAllVisible = () => {
    if (allVisibleSelected) {
      const visible = new Set(selectable.map((v) => v.video_id))
      setSelected((prev) => prev.filter((id) => !visible.has(id)))
    } else {
      setSelected((prev) => [...prev, ...selectable.map((v) => v.video_id).filter((id) => !prev.includes(id))])
    }
  }

  const handleAdd = async () => {
    if (!selected.length) return
    setSaving(true)
    setError(null)
    try {
      const res = await CollectionService.addVideos(collection.uuid, selected)
      onAdded(res.data)
    } catch (err) {
      const data = err.response?.data
      setError((data && (data.error || (typeof data === 'string' ? data : null))) || 'Failed to add the videos.')
      setSaving(false)
    }
  }

  return (
    <Dialog open={open} onClose={() => !saving && onClose()} fullWidth maxWidth="md" {...dialogProps}>
      <DialogTitle sx={{ ...dialogTitleSx, px: 3, pt: 2.5, pb: 1, display: 'flex', alignItems: 'center', gap: 1 }}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          Add videos
          <Typography sx={{ fontSize: 13, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))', fontWeight: 400 }} noWrap>
            to {collection?.title}
          </Typography>
        </Box>
        <IconButton
          onClick={onClose}
          size="small"
          disabled={saving}
          sx={{ color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))', '&:hover': { color: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)' } }}
        >
          <CloseIcon fontSize="small" />
        </IconButton>
      </DialogTitle>
      <Box sx={{ px: 3, pb: 1.5, display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
        <TextField
          size="small"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search your library..."
          autoFocus
          sx={{ ...inputSx, flex: 1, minWidth: 220 }}
          InputProps={{
            startAdornment: (
              <InputAdornment position="start">
                <SearchIcon sx={{ color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' }} fontSize="small" />
              </InputAdornment>
            ),
          }}
        />
        <Button
          size="small"
          onClick={toggleAllVisible}
          disabled={!selectable.length || saving}
          sx={{ ml: 0, color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))', textTransform: 'none' }}
        >
          {allVisibleSelected ? 'Clear these' : `Select all${query ? ' matches' : ''}`}
        </Button>
      </Box>
      <DialogContent sx={{ px: 2, pt: 0, minHeight: 320 }}>
        {error && (
          <Alert severity="error" variant="outlined" sx={{ mx: 1, mb: 1 }} onClose={() => setError(null)}>
            {error}
          </Alert>
        )}
        {videos === null ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}>
            <CircularProgress size={28} />
          </Box>
        ) : filtered.length === 0 ? (
          <Typography sx={{ textAlign: 'center', color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))', py: 6 }}>
            {query ? 'No videos match your search.' : 'Your library has no videos yet.'}
          </Typography>
        ) : (
          <>
            {filtered.slice(0, RENDER_LIMIT).map((video) => {
              const already = existingIds.has(video.video_id)
              const allowed = mayLink(video)
              const disabled = already || !allowed || saving
              const checked = already || selectedSet.has(video.video_id)
              const row = (
                <Box
                  key={video.video_id}
                  onClick={() => !disabled && toggle(video.video_id)}
                  sx={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 1.5,
                    p: 0.75,
                    borderRadius: '10px',
                    cursor: disabled ? 'default' : 'pointer',
                    opacity: !allowed && !already ? 0.45 : 1,
                    bgcolor: selectedSet.has(video.video_id) ? 'rgb(var(--fs-accent) / 0.102)' : 'transparent',
                    '&:hover': disabled
                      ? {}
                      : { bgcolor: selectedSet.has(video.video_id) ? 'rgb(var(--fs-accent) / 0.149)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.039)' },
                  }}
                >
                  <Checkbox checked={checked} disabled={disabled} sx={checkboxSx} tabIndex={-1} />
                  <Box
                    sx={{
                      position: 'relative',
                      width: 112,
                      aspectRatio: '16 / 9',
                      flexShrink: 0,
                      borderRadius: '6px',
                      overflow: 'hidden',
                      bgcolor: '#000',
                    }}
                  >
                    <Box
                      component="img"
                      src={getPosterUrl(video.video_id)}
                      alt=""
                      loading="lazy"
                      sx={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
                    />
                    {video.info?.duration > 0 && (
                      <Box
                        sx={{
                          position: 'absolute',
                          right: 3,
                          bottom: 3,
                          px: 0.5,
                          borderRadius: '3px',
                          bgcolor: '#000000CC',
                          color: '#fff',
                          fontSize: 10,
                          fontWeight: 600,
                        }}
                      >
                        {toHHMMSS(video.info.duration)}
                      </Box>
                    )}
                  </Box>
                  <Box sx={{ flex: 1, minWidth: 0 }}>
                    <Typography noWrap sx={{ fontSize: 14, fontWeight: 600, color: 'rgb(var(--fs-text))' }}>
                      {video.info?.title || 'Untitled'}
                    </Typography>
                    <Box
                      sx={{
                        display: 'flex',
                        alignItems: 'center',
                        flexWrap: 'wrap',
                        columnGap: 0.75,
                        rowGap: 0.1,
                        color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))',
                        fontSize: 12,
                        // Each piece wraps whole on a narrow screen instead of in fragments.
                        '& > *': { whiteSpace: 'nowrap' },
                      }}
                    >
                      <span>{formatVideoDate(video)}</span>
                      {video.info?.private && (
                        <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.25 }}>
                          · <VisibilityOffIcon sx={{ fontSize: 12 }} /> Private
                        </Box>
                      )}
                      {already && <span>· Already in this collection</span>}
                    </Box>
                  </Box>
                </Box>
              )
              return !allowed && !already ? (
                <Tooltip key={video.video_id} title="Private, and not yours to edit" placement="left">
                  {row}
                </Tooltip>
              ) : (
                row
              )
            })}
            {filtered.length > RENDER_LIMIT && (
              <Typography sx={{ textAlign: 'center', color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))', fontSize: 13, py: 2 }}>
                Showing {RENDER_LIMIT} of {filtered.length}. Search to narrow it down.
              </Typography>
            )}
          </>
        )}
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2.5, pt: 1.5, gap: 1 }}>
        <Typography sx={{ mr: 'auto', fontSize: 13, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))' }}>
          {selected.length ? `${selected.length} selected` : ''}
        </Typography>
        <Button
          onClick={onClose}
          disabled={saving}
          sx={{ color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))', '&:hover': { color: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.059)' } }}
        >
          Cancel
        </Button>
        <Button
          onClick={handleAdd}
          variant="contained"
          disabled={!selected.length || saving}
          sx={{
            fontWeight: 600,
            px: 3,
            bgcolor: 'rgb(var(--fs-accent))',
            '&:hover': { bgcolor: 'rgb(var(--fs-button-hover))' },
          }}
        >
          {saving ? <CircularProgress size={16} sx={{ mr: 1, color: 'rgb(var(--fs-text))' }} /> : null}
          {selected.length > 1 ? `Add ${selected.length} videos` : 'Add video'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

export default AddVideosDialog
