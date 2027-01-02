import React from 'react'
import {
  Box,
  Typography,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  Autocomplete,
  Checkbox,
  FormControlLabel,
  TextField,
  CircularProgress,
  InputAdornment,
  LinearProgress,
} from '@mui/material'
import CloudUploadIcon from '@mui/icons-material/CloudUpload'
import ImageIcon from '@mui/icons-material/Image'
import styled from '@emotion/styled'
import { ImageService, GameService, TagService } from '../../services'
import { appendLastModified, getSetting, uploadErrorReason, uploadsAllowed } from '../../common/utils'
import { foundInTrash } from '../../common/trash'
import { dialogTitleSx, inputSx, labelSx } from '../../common/modalStyles'
import { useMobileFullScreenDialog } from '../../common/utils'
import { ACCEPTED_IMAGE_TYPES } from '../../common/constants'
import { withinUploadLimit } from '../../common/uploadLimits'
import UploadLimitNote from './UploadLimitNote'
import SidebarUploadButton from './SidebarUploadButton'
import UploadTagField, { resolveUploadTags, withTyped } from './UploadTagField'
import usePerFileDetails from './usePerFileDetails'
import DetailsScopeToggle from './DetailsScopeToggle'
import { ImageIcon as ImageStrokeIcon } from '../settings/settingsIcons'

const Input = styled('input')({ display: 'none' })

const ImageUploadCard = React.forwardRef(function ImageUploadCard(
  { authenticated, handleAlert, onUploadComplete, mini },
  ref,
) {
  const mobileFullScreen = useMobileFullScreenDialog()

  const [dialogOpen, setDialogOpen] = React.useState(false)
  const inputRef = React.useRef(null)
  const [pendingFiles, setPendingFiles] = React.useState([])
  const [allGames, setAllGames] = React.useState([])
  const [selectedGame, setSelectedGame] = React.useState(null)
  const [gameOptions, setGameOptions] = React.useState([])
  const [gameInput, setGameInput] = React.useState('')
  const [gameSearchLoading, setGameSearchLoading] = React.useState(false)
  const [gameCreating, setGameCreating] = React.useState(false)
  const [uploading, setUploading] = React.useState(false)
  const [uploadIndex, setUploadIndex] = React.useState(0)
  const [uploadProgress, setUploadProgress] = React.useState(0)
  const [previews, setPreviews] = React.useState([])
  const [availableFolders, setAvailableFolders] = React.useState([])
  const [selectedFolder, setSelectedFolder] = React.useState('')
  const [uploadToGameFolder, setUploadToGameFolder] = React.useState(false)
  const [allTags, setAllTags] = React.useState([])
  const [selectedTags, setSelectedTags] = React.useState([])
  const [tagInput, setTagInput] = React.useState('')

  const details = usePerFileDetails({
    count: pendingFiles.length,
    // Text still in the Tags field counts, as if Enter had been pressed.
    form: {
      game: selectedGame,
      toGameFolder: uploadToGameFolder,
      folder: selectedFolder,
      tags: withTyped(selectedTags, tagInput, allTags),
    },
    loadForm: (form) => {
      setSelectedGame(form.game)
      setUploadToGameFolder(form.toGameFolder)
      // Empty when it was kept before the folders had loaded.
      setSelectedFolder((current) => form.folder || current)
      setSelectedTags(form.tags)
      setTagInput('')
    },
  })

  React.useImperativeHandle(ref, () => ({
    openFiles(files) {
      openDialog(Array.from(files))
    },
  }))

  const openDialog = (files) => {
    if (!files || files.length === 0) return
    const imageFiles = withinUploadLimit(
      files.filter((f) => f.type.startsWith('image/')),
      handleAlert,
    )
    if (imageFiles.length === 0) return
    setPendingFiles(imageFiles)
    details.reset()
    // Generate previews
    const urls = imageFiles.map((f) => URL.createObjectURL(f))
    setPreviews(urls)
    setSelectedGame(null)
    setGameInput('')
    setGameOptions([])
    setUploadToGameFolder(false)
    setSelectedTags([])
    setTagInput('')
    const foldersFetch = authenticated
      ? ImageService.getUploadFolders()
      : uiConfig?.allow_public_folder_selection
        ? ImageService.getPublicUploadFolders()
        : Promise.resolve({ data: { folders: [], default_folder: '' } })
    Promise.all([GameService.getGames(), TagService.getTags(), foldersFetch])
      .then(([gRes, tRes, fRes]) => {
        setAllTags(tRes.data || [])
        const games = gRes.data || []
        setAllGames(games)
        setGameOptions(games.map((g) => ({ ...g, _source: 'db' })))
        const folders = fRes.data?.folders || []
        const defaultFolder = fRes.data?.default_folder || ''
        // Ensure the default folder is always in the list
        const folderSet = new Set(folders)
        if (defaultFolder && !folderSet.has(defaultFolder)) folderSet.add(defaultFolder)
        const finalFolders = [...folderSet]
        setAvailableFolders(finalFolders)
        setSelectedFolder(finalFolders.includes(defaultFolder) ? defaultFolder : finalFolders[0] || '')
      })
      .catch(() => {
        setAllTags([])
        setAllGames([])
        setGameOptions([])
        setAvailableFolders([])
        setSelectedFolder('')
      })
    setDialogOpen(true)
  }

  const handleFilePick = (e) => {
    const files = Array.from(e.target.files || [])
    openDialog(files)
    e.target.value = ''
  }

  // Revoke preview object URLs on close
  const cleanup = () => {
    previews.forEach((url) => URL.revokeObjectURL(url))
    setPreviews([])
    setPendingFiles([])
    setUploading(false)
    setUploadIndex(0)
    setUploadProgress(0)
  }

  const handleCancel = () => {
    cleanup()
    setDialogOpen(false)
  }

  const handleGameInputChange = async (_, value, reason) => {
    setGameInput(value)
    // 'reset' is the field showing the game just picked, not someone searching.
    if (reason === 'reset' || !value || value.length < 2) {
      setGameOptions(allGames.map((g) => ({ ...g, _source: 'db' })))
      return
    }
    setGameSearchLoading(true)
    try {
      const sgdbResults = (await GameService.searchSteamGrid(value)).data || []
      const dbMatches = allGames
        .filter((g) => g.name.toLowerCase().includes(value.toLowerCase()))
        .map((g) => ({ ...g, _source: 'db' }))
      const existingIds = new Set(allGames.map((g) => g.steamgriddb_id).filter(Boolean))
      const newFromSgdb = sgdbResults.filter((r) => !existingIds.has(r.id)).map((r) => ({ ...r, _source: 'sgdb' }))
      setGameOptions([...dbMatches, ...newFromSgdb])
    } catch {
      setGameOptions(allGames.map((g) => ({ ...g, _source: 'db' })))
    }
    setGameSearchLoading(false)
  }

  const handleGameChange = async (_, newValue) => {
    if (!newValue) {
      setSelectedGame(null)
      setUploadToGameFolder(false)
      return
    }
    if (newValue._source === 'db') {
      setSelectedGame(newValue)
      setUploadToGameFolder(true)
      return
    }
    setGameCreating(true)
    try {
      const created = (await GameService.addSteamGridGame(newValue.id, newValue.name, newValue.release_date)).data
      setAllGames((prev) => [...prev, created])
      setSelectedGame({ ...created, _source: 'db' })
      setUploadToGameFolder(true)
    } catch {
      setSelectedGame(null)
      handleAlert({
        type: 'error',
        message: `Couldn't add ${newValue.name} to your games. Pick it again, or upload without a game.`,
        open: true,
      })
    }
    setGameCreating(false)
  }

  // With each image on its own, the fields are the picked one's. A game being added goes
  // to the image it was picked for.
  const selectPending = (index) => {
    if (!uploading && !gameCreating) details.select(index)
  }

  const handleUpload = async () => {
    setUploading(true)
    // One form after the other, and a shared one once: two files can bring the same new tag.
    const tagIdsOf = new Map()
    try {
      for (const form of details.forms) {
        if (!tagIdsOf.has(form)) tagIdsOf.set(form, await resolveUploadTags(form.tags, '', allTags))
      }
    } catch {
      handleAlert({ type: 'error', message: "Couldn't create the new tags. Upload again without them.", open: true })
      setUploading(false)
      return
    }
    let successCount = 0
    let duplicateCount = 0
    const inTrash = []

    for (let i = 0; i < pendingFiles.length; i++) {
      setUploadIndex(i)
      setUploadProgress(0)
      const file = pendingFiles[i]
      const formData = new FormData()
      formData.append('file', file)
      appendLastModified(formData, file)
      const { game, toGameFolder, folder: pickedFolder } = details.forms[i]
      const tag_ids = tagIdsOf.get(details.forms[i])
      if (game?.id) formData.append('game_id', game.id)
      if (tag_ids) formData.append('tag_ids', tag_ids)
      const folder = (toGameFolder && game ? game.name : pickedFolder) || null
      if (folder) formData.append('folder', folder)
      try {
        const uploadFn = authenticated ? ImageService.upload : ImageService.publicUpload
        await uploadFn(formData, (progress) => setUploadProgress(progress))
        successCount++
      } catch (err) {
        if (err.response?.data?.error === 'in_trash') {
          inTrash.push(err.response.data)
          continue
        }
        // The server keeps one copy of each image and says so with a 409.
        if (err.response?.status === 409) {
          duplicateCount++
          continue
        }
        const reason = uploadErrorReason(err)
        const message = reason ? `Failed to upload ${file.name}: ${reason}` : `Failed to upload ${file.name}`
        handleAlert({ type: 'error', message, open: true })
      }
    }

    const duplicateNote =
      duplicateCount === 0
        ? ''
        : duplicateCount === 1
          ? ' 1 was already in the library, so it was skipped.'
          : ` ${duplicateCount} were already in the library, so they were skipped.`
    if (inTrash.length > 0) foundInTrash(inTrash, successCount)
    if (successCount === 0 && duplicateCount > 0) {
      handleAlert({
        type: 'info',
        message:
          duplicateCount === 1
            ? 'That image is already in the library.'
            : `${inTrash.length > 0 ? 'The other' : 'All'} ${duplicateCount} images are already in the library.`,
        open: true,
      })
    }
    if (successCount > 0) {
      handleAlert({
        type: 'success',
        message: `${successCount} image${successCount > 1 ? 's' : ''} uploaded — they'll appear shortly.${duplicateNote}`,
        autohideDuration: 3500,
        open: true,
      })
      if (onUploadComplete) onUploadComplete()
    }
    cleanup()
    setDialogOpen(false)
  }

  const uiConfig = getSetting('ui_config')
  if (!uploadsAllowed(authenticated, uiConfig)) return null

  return (
    <>
      {/* The sidebar's Images button, beside Videos */}
      <Input
        ref={inputRef}
        accept={ACCEPTED_IMAGE_TYPES}
        id="image-upload-input"
        type="file"
        multiple
        onChange={handleFilePick}
      />
      <SidebarUploadButton
        icon={<ImageStrokeIcon size={18} />}
        label="Images"
        mini={mini}
        onClick={() => inputRef.current?.click()}
      />

      {/* Pre-upload metadata dialog */}
      <Dialog
        open={dialogOpen}
        onClose={uploading ? undefined : handleCancel}
        maxWidth="sm"
        fullWidth
        {...mobileFullScreen}
      >
        <DialogTitle sx={{ px: 3, pt: 2.5, pb: 0 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
            <ImageIcon sx={{ color: 'rgb(var(--fs-text))', fontSize: 24, flexShrink: 0 }} />
            <Typography sx={{ ...dialogTitleSx, fontSize: 16 }}>
              Upload {pendingFiles.length} Image{pendingFiles.length !== 1 ? 's' : ''}
            </Typography>
          </Box>
        </DialogTitle>
        <DialogContent sx={{ pt: '16px !important' }}>
          {/* Preview grid */}
          {previews.length > 0 && (
            <Box
              sx={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fill, minmax(80px, 1fr))',
                gap: 1,
                mb: 2.5,
                maxHeight: 200,
                overflowY: 'auto',
              }}
            >
              {previews.map((url, i) => (
                <Box
                  key={i}
                  component="img"
                  src={url}
                  alt={pendingFiles[i]?.name}
                  title={pendingFiles[i]?.name}
                  {...(details.separate && {
                    role: 'button',
                    tabIndex: 0,
                    'aria-pressed': i === details.active,
                    onClick: () => selectPending(i),
                    onKeyDown: (e) => {
                      if (e.key !== 'Enter' && e.key !== ' ') return
                      e.preventDefault()
                      selectPending(i)
                    },
                  })}
                  sx={{
                    width: '100%',
                    aspectRatio: '1',
                    objectFit: 'cover',
                    borderRadius: '6px',
                    boxSizing: 'border-box',
                    cursor: details.separate && !uploading ? 'pointer' : 'default',
                    border: '2px solid',
                    borderColor: uploading
                      ? i === uploadIndex
                        ? '#BC00E6'
                        : 'transparent'
                      : details.separate && i === details.active
                        ? 'rgb(var(--fs-accent-strong))'
                        : 'transparent',
                  }}
                />
              ))}
            </Box>
          )}

          {pendingFiles.length > 1 && !uploading && (
            <Box sx={{ mb: 2 }}>
              <Typography sx={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' }}>
                {details.separate
                  ? `Game, folder and tags are for ${pendingFiles[details.active]?.name}. Pick another image above to set its own.`
                  : `Game, folder and tags below will be applied to all ${pendingFiles.length} images.`}
              </Typography>
              <DetailsScopeToggle
                noun="image"
                separate={details.separate}
                onChange={details.changeSeparate}
                disabled={gameCreating}
              />
            </Box>
          )}

          {/* Upload progress */}
          {uploading && (
            <Box sx={{ mb: 2 }}>
              <Typography sx={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.467, var(--fs-least, 0)))', mb: 0.5 }}>
                Uploading {uploadIndex + 1} of {pendingFiles.length}…
              </Typography>
              <LinearProgress
                variant="determinate"
                value={uploadProgress * 100}
                sx={{
                  borderRadius: 4,
                  height: 6,
                  bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
                  '& .MuiLinearProgress-bar': { bgcolor: '#BC00E6' },
                }}
              />
            </Box>
          )}

          {/* Game selector */}
          <Box sx={{ mb: 2 }}>
            <Typography sx={labelSx}>Game</Typography>
            <Autocomplete
              options={gameOptions}
              getOptionLabel={(o) => o.name || ''}
              groupBy={(o) => (o._source === 'db' ? 'Already in library' : 'From SteamGridDB')}
              value={selectedGame}
              inputValue={gameInput}
              onInputChange={handleGameInputChange}
              onChange={handleGameChange}
              loading={gameSearchLoading}
              disabled={gameCreating || uploading}
              filterOptions={(x) => x}
              isOptionEqualToValue={(option, value) =>
                option.id === value.id || (option.steamgriddb_id && option.steamgriddb_id === value.steamgriddb_id)
              }
              renderInput={(params) => (
                <TextField
                  {...params}
                  size="small"
                  placeholder="Search for a game..."
                  sx={inputSx}
                  InputProps={{
                    ...params.InputProps,
                    startAdornment: selectedGame?.icon_url ? (
                      <>
                        <InputAdornment position="start" sx={{ ml: 0.5, mr: 0 }}>
                          <img
                            src={selectedGame.icon_url}
                            alt=""
                            onError={(e) => {
                              e.currentTarget.style.display = 'none'
                            }}
                            style={{ width: 18, height: 18, objectFit: 'contain', borderRadius: 3 }}
                          />
                        </InputAdornment>
                        {params.InputProps.startAdornment}
                      </>
                    ) : (
                      params.InputProps.startAdornment
                    ),
                    endAdornment: (
                      <>
                        {(gameSearchLoading || gameCreating) && (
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
                  sx={{ display: 'flex', alignItems: 'center', gap: 1 }}
                  {...props}
                  key={`${option._source}-${option.id}`}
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
                </Box>
              )}
            />
            {selectedGame && (
              <FormControlLabel
                control={
                  <Checkbox
                    checked={uploadToGameFolder}
                    onChange={(e) => setUploadToGameFolder(e.target.checked)}
                    size="small"
                    sx={{ color: 'rgb(var(--fs-text) / max(0.267, var(--fs-least, 0)))', '&.Mui-checked': { color: '#BC00E6' } }}
                  />
                }
                label={<Typography sx={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.467, var(--fs-least, 0)))' }}>Auto-sort into game folder</Typography>}
                sx={{ mt: 0.5, ml: 0 }}
              />
            )}
          </Box>

          {/* Folder selector */}
          <Box sx={{ mb: 2, opacity: uploadToGameFolder && selectedGame ? 0.5 : 1 }}>
            <Typography sx={labelSx}>Upload Folder</Typography>
            <Autocomplete
              options={availableFolders}
              value={uploadToGameFolder && selectedGame ? selectedGame.name : selectedFolder || null}
              onChange={(_, value) => setSelectedFolder(value || '')}
              disableClearable={uploadToGameFolder ? true : !!selectedFolder}
              disabled={(uploadToGameFolder && !!selectedGame) || uploading}
              renderInput={(params) => <TextField {...params} size="small" sx={inputSx} />}
            />
          </Box>

          <UploadTagField
            allTags={allTags}
            game={selectedGame}
            value={selectedTags}
            onChange={setSelectedTags}
            input={tagInput}
            onInputChange={setTagInput}
            disabled={uploading}
          />
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2.5, gap: 1 }}>
          <UploadLimitNote />
          <Button onClick={handleCancel} disabled={uploading} sx={{ color: 'rgb(var(--fs-text) / max(0.467, var(--fs-least, 0)))' }}>
            Cancel
          </Button>
          <Button
            variant="contained"
            onClick={handleUpload}
            disabled={uploading || gameCreating}
            startIcon={uploading || gameCreating ? <CircularProgress size={16} color="inherit" /> : <CloudUploadIcon />}
            sx={{
              background: 'linear-gradient(90deg, #BC00E6, #FF3729)',
              '&:hover': { background: 'linear-gradient(90deg, #CC10F6, #FF4739)' },
              '&.Mui-disabled': { background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.122)', color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' },
              fontWeight: 600,
            }}
          >
            {uploading
              ? 'Uploading…'
              : gameCreating
                ? 'Adding game…'
                : `Upload ${pendingFiles.length} Image${pendingFiles.length !== 1 ? 's' : ''}`}
          </Button>
        </DialogActions>
      </Dialog>
    </>
  )
})

export default ImageUploadCard
