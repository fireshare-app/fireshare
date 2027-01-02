import React from 'react'
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  IconButton,
  InputAdornment,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import VisibilityIcon from '@mui/icons-material/Visibility'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import { CollectionService } from '../../services'
import { Hover } from '../../common/movingPicture'
import { useMobileFullScreenDialog } from '../../common/utils'
import { dialogTitleSx, helperTextSx, inputSx, labelSx } from '../../common/modalStyles'
import AssetCropField from '../game/AssetCropField'
import { SettingSwitch } from '../settings/SettingsUI'
import UserAvatar from '../user/UserAvatar'
import { ACCESS_MODES, collectionThumbnailUrl } from './collectionAccess'

const errorMessage = (err, fallback) => {
  const data = err?.response?.data
  return (data && (data.error || (typeof data === 'string' ? data : null))) || fallback
}

const toggleSx = {
  '& .MuiToggleButton-root': {
    color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))',
    borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.149)',
    textTransform: 'none',
    px: 2,
    '&.Mui-selected': { color: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-accent) / 0.2)', '&:hover': { bgcolor: 'rgb(var(--fs-accent) / 0.267)' } },
  },
}

/**
 * Create a collection, or edit one: title, description, who can open it, and
 * its thumbnail. `collection` is null to create. onSaved gets the server's
 * { collection, videos } once everything (including the thumbnail) is stored.
 */
const CollectionDialog = ({ open, collection, onClose, onSaved, onDeleted }) => {
  const isEdit = Boolean(collection)
  const dialogProps = useMobileFullScreenDialog()

  const [title, setTitle] = React.useState('')
  const [description, setDescription] = React.useState('')
  const [access, setAccess] = React.useState('private')
  const [password, setPassword] = React.useState('')
  const [showPassword, setShowPassword] = React.useState(false)
  const [audience, setAudience] = React.useState('all')
  const [members, setMembers] = React.useState([])
  const [memberOptions, setMemberOptions] = React.useState(null)
  const [thumbnail, setThumbnail] = React.useState(null)
  const [removeThumbnail, setRemoveThumbnail] = React.useState(false)
  const [comments, setComments] = React.useState(true)
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState(null)
  const [confirmDelete, setConfirmDelete] = React.useState(false)

  React.useEffect(() => {
    if (!open) return
    setTitle(collection?.title || '')
    setDescription(collection?.description || '')
    setAccess(collection?.access || 'private')
    setPassword('')
    setShowPassword(false)
    setAudience(collection?.audience || 'all')
    setMembers(collection?.members || [])
    setThumbnail(null)
    setRemoveThumbnail(false)
    setComments(!collection?.comments_off)
    setSaving(false)
    setError(null)
    setConfirmDelete(false)
  }, [open, collection])

  const wantsMembers = access === 'users' && audience === 'specific'
  React.useEffect(() => {
    if (!open || !wantsMembers || memberOptions) return
    CollectionService.getMemberOptions()
      .then((res) => setMemberOptions(res.data || []))
      .catch(() => setMemberOptions([]))
  }, [open, wantsMembers, memberOptions])

  // A password is needed when the collection doesn't already have one.
  const hadPassword = isEdit && collection.access === 'password'
  const needsPassword = access === 'password' && !hadPassword && !password
  const canSave = Boolean(title.trim()) && !needsPassword && !saving

  const handleSave = async () => {
    if (!canSave) return
    const body = { title: title.trim(), description, access, comments_off: !comments }
    if (access === 'password' && password) body.password = password
    if (access === 'users') {
      body.audience = audience
      if (audience === 'specific') body.member_ids = members.map((m) => m.id)
    }
    setSaving(true)
    setError(null)
    try {
      let res = isEdit
        ? await CollectionService.updateCollection(collection.uuid, body)
        : await CollectionService.createCollection(body)
      const uuid = res.data.collection.uuid
      if (thumbnail?.file) {
        const crop = thumbnail.area
          ? { ...thumbnail.area, naturalWidth: thumbnail.width, naturalHeight: thumbnail.height }
          : null
        try {
          res = await CollectionService.uploadThumbnail(uuid, thumbnail.file, crop)
        } catch (err) {
          // The collection itself is saved; say what didn't make it rather than losing it.
          onSaved(res.data)
          setError(errorMessage(err, 'The collection was saved, but the thumbnail could not be.'))
          setSaving(false)
          return
        }
      } else if (removeThumbnail && collection?.has_custom_thumbnail) {
        res = await CollectionService.deleteThumbnail(uuid)
      }
      onSaved(res.data)
    } catch (err) {
      setError(errorMessage(err, 'Failed to save the collection.'))
      setSaving(false)
    }
  }

  const handleDelete = async () => {
    setSaving(true)
    setError(null)
    try {
      await CollectionService.deleteCollection(collection.uuid)
      onDeleted?.(collection.uuid)
    } catch (err) {
      setError(errorMessage(err, 'Failed to delete the collection.'))
      setSaving(false)
    }
  }

  const handleClose = () => {
    if (!saving) onClose()
  }

  const currentThumb =
    isEdit && collection.has_custom_thumbnail && !removeThumbnail ? collectionThumbnailUrl(collection) : null

  return (
    <Dialog open={open} onClose={handleClose} fullWidth maxWidth="sm" {...dialogProps}>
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
        {isEdit ? 'Edit collection' : 'New collection'}
        <IconButton
          onClick={handleClose}
          size="small"
          disabled={saving}
          sx={{ color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))', '&:hover': { color: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)' } }}
        >
          <CloseIcon fontSize="small" />
        </IconButton>
      </DialogTitle>
      <DialogContent sx={{ px: 3, pt: '8px !important', pb: 1 }}>
        <Stack spacing={2.5}>
          {error ? (
            <Alert severity="error" variant="outlined" onClose={() => setError(null)}>
              {error}
            </Alert>
          ) : null}

          <Box>
            <Typography sx={labelSx}>Title</Typography>
            <TextField
              fullWidth
              size="small"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              disabled={saving}
              autoFocus={!isEdit}
              placeholder="e.g. Summer Trip 2026"
              inputProps={{ maxLength: 128 }}
              sx={inputSx}
            />
          </Box>

          <Box>
            <Typography sx={labelSx}>Description</Typography>
            <TextField
              fullWidth
              multiline
              minRows={2}
              maxRows={6}
              size="small"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              disabled={saving}
              placeholder="Optional"
              inputProps={{ maxLength: 2048 }}
              sx={inputSx}
            />
          </Box>

          <Box>
            <Typography sx={labelSx}>Who can watch</Typography>
            <Box role="radiogroup" sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 1 }}>
              {ACCESS_MODES.map(({ value, label, Icon, description: hint }) => {
                const selected = access === value
                return (
                  <Box
                    key={value}
                    role="radio"
                    aria-checked={selected}
                    tabIndex={0}
                    onClick={() => !saving && setAccess(value)}
                    onKeyDown={(e) => {
                      if (!saving && (e.key === 'Enter' || e.key === ' ')) {
                        e.preventDefault()
                        setAccess(value)
                      }
                    }}
                    sx={{
                      display: 'flex',
                      gap: 1.25,
                      p: 1.5,
                      borderRadius: '10px',
                      cursor: saving ? 'default' : 'pointer',
                      border: '1px solid',
                      borderColor: selected ? 'rgb(var(--fs-accent))' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.122)',
                      bgcolor: selected ? 'rgb(var(--fs-accent) / 0.122)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.031)',
                      transition: 'border-color 0.15s ease, background-color 0.15s ease',
                      outline: 'none',
                      '&:hover': { borderColor: selected ? 'rgb(var(--fs-accent))' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.267)' },
                      '&:focus-visible': { boxShadow: '0 0 0 2px rgb(var(--fs-accent) / 0.533)' },
                    }}
                  >
                    <Icon sx={{ fontSize: 20, mt: '1px', color: selected ? 'rgb(var(--fs-link))' : 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))' }} />
                    <Box>
                      <Typography sx={{ fontSize: 14, fontWeight: 700, color: 'rgb(var(--fs-text))' }}>{label}</Typography>
                      <Typography sx={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))', lineHeight: 1.4, mt: 0.25 }}>
                        {hint}
                      </Typography>
                    </Box>
                  </Box>
                )
              })}
            </Box>
          </Box>

          {access === 'password' && (
            <Box>
              <Typography sx={labelSx}>Password</Typography>
              <TextField
                fullWidth
                size="small"
                type={showPassword ? 'text' : 'password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={saving}
                autoComplete="new-password"
                placeholder={hadPassword ? 'Leave blank to keep the current password' : 'Choose a password'}
                inputProps={{ maxLength: 1024 }}
                sx={inputSx}
                InputProps={{
                  endAdornment: (
                    <InputAdornment position="end">
                      <IconButton
                        size="small"
                        onClick={() => setShowPassword((v) => !v)}
                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                        sx={{ color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))' }}
                      >
                        {showPassword ? <VisibilityOffIcon fontSize="small" /> : <VisibilityIcon fontSize="small" />}
                      </IconButton>
                    </InputAdornment>
                  ),
                }}
              />
              <Typography sx={{ ...helperTextSx, fontSize: 12, mt: 0.75 }}>
                It also opens the videos in it that have a password of their own, when whoever added them can edit
                them.
              </Typography>
            </Box>
          )}

          {access === 'users' && (
            <Box>
              <Typography sx={labelSx}>Which accounts</Typography>
              <ToggleButtonGroup
                exclusive
                size="small"
                value={audience}
                onChange={(_, v) => v && setAudience(v)}
                disabled={saving}
                sx={toggleSx}
              >
                <ToggleButton value="all">All users</ToggleButton>
                <ToggleButton value="specific">Specific users</ToggleButton>
              </ToggleButtonGroup>
              {audience === 'specific' && (
                <Box sx={{ mt: 1.5 }}>
                  <Autocomplete
                    multiple
                    options={memberOptions || []}
                    loading={memberOptions === null}
                    value={members}
                    onChange={(_, value) => setMembers(value)}
                    disabled={saving}
                    isOptionEqualToValue={(a, b) => a.id === b.id}
                    getOptionLabel={(u) => (u.display_name ? `${u.display_name} (@${u.username})` : `@${u.username}`)}
                    renderOption={(props, u) => (
                      <Box component="li" {...props} key={u.id} sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                        <Hover>
                          {(overName, name) => (
                            <>
                              <UserAvatar user={u} size={24} play={overName} />
                              <span {...name}>{u.display_name || u.username}</span>
                            </>
                          )}
                        </Hover>
                        {u.display_name && (
                          <Typography component="span" sx={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))' }}>
                            @{u.username}
                          </Typography>
                        )}
                      </Box>
                    )}
                    renderInput={(params) => (
                      <TextField {...params} size="small" placeholder="Add people..." sx={inputSx} />
                    )}
                    ChipProps={{ size: 'small', sx: { color: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.102)' } }}
                  />
                  <Typography sx={{ ...helperTextSx, fontSize: 12, mt: 0.75 }}>
                    People who manage collections can always open it.
                  </Typography>
                </Box>
              )}
            </Box>
          )}

          <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
            <Box sx={{ flex: 1 }}>
              <Typography component="label" htmlFor="collection-comments" sx={{ ...labelSx, mb: 0 }}>
                Comments
              </Typography>
              <Typography sx={{ ...helperTextSx, fontSize: 12, mt: 0.25 }}>
                On each video, in this collection only. The ones on a video’s own page are separate.
              </Typography>
            </Box>
            <SettingSwitch id="collection-comments" checked={comments} onChange={setComments} disabled={saving} />
          </Box>

          <Divider sx={{ borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)' }} />

          <Box sx={{ maxWidth: 360 }}>
            <AssetCropField
              type="collection"
              value={thumbnail}
              onChange={setThumbnail}
              currentUrl={currentThumb}
              disabled={saving}
            />
            {currentThumb && !thumbnail && (
              <Button
                size="small"
                onClick={() => setRemoveThumbnail(true)}
                disabled={saving}
                sx={{ mt: 1, ml: 0, color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))', textTransform: 'none' }}
              >
                Use the first video instead
              </Button>
            )}
          </Box>

          {isEdit && (
            <>
              <Divider sx={{ borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)' }} />
              {confirmDelete ? (
                <Box
                  sx={{
                    p: 1.5,
                    borderRadius: '10px',
                    border: '1px solid #EF535066',
                    bgcolor: '#EF53501A',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 1.5,
                    flexWrap: 'wrap',
                  }}
                >
                  <Typography sx={{ fontSize: 14, color: 'rgb(var(--fs-text))', flex: 1, minWidth: 200 }}>
                    Delete “{collection.title}”? Its videos stay in your library.
                  </Typography>
                  <Button
                    size="small"
                    onClick={() => setConfirmDelete(false)}
                    disabled={saving}
                    sx={{ color: 'rgb(var(--fs-text))' }}
                  >
                    Keep it
                  </Button>
                  <Button size="small" variant="contained" color="error" onClick={handleDelete} disabled={saving}>
                    Delete
                  </Button>
                </Box>
              ) : (
                <Box>
                  <Button
                    size="small"
                    startIcon={<DeleteOutlineIcon />}
                    onClick={() => setConfirmDelete(true)}
                    disabled={saving}
                    sx={{ ml: 0, color: 'var(--fs-bad, #EF5350)', textTransform: 'none' }}
                  >
                    Delete collection
                  </Button>
                </Box>
              )}
            </>
          )}
        </Stack>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2.5, pt: 1.5, gap: 1 }}>
        {needsPassword && title.trim() ? (
          <Typography sx={{ ...helperTextSx, fontSize: 12, mr: 'auto' }}>Choose a password to continue.</Typography>
        ) : null}
        <Button
          onClick={handleClose}
          disabled={saving}
          sx={{ color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))', '&:hover': { color: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.059)' } }}
        >
          Cancel
        </Button>
        <Button
          onClick={handleSave}
          variant="contained"
          disabled={!canSave}
          sx={{ fontWeight: 600, px: 3, bgcolor: 'rgb(var(--fs-accent))', '&:hover': { bgcolor: 'rgb(var(--fs-button-hover))' } }}
        >
          {saving ? <CircularProgress size={16} sx={{ mr: 1, color: 'rgb(var(--fs-text))' }} /> : null}
          {saving ? 'Saving…' : isEdit ? 'Save changes' : 'Create'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

export default CollectionDialog
