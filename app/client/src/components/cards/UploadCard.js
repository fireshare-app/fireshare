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
  TextField,
  CircularProgress,
  InputAdornment,
  Checkbox,
  FormControlLabel,
  Link,
} from '@mui/material'
import CloudUploadIcon from '@mui/icons-material/CloudUpload'
import styled from '@emotion/styled'
import { keyframes } from '@emotion/react'
import { VideoService, GameService, TagService, CollectionService } from '../../services'
import { appendLastModified, getSetting, uploadErrorReason, uploadsAllowed } from '../../common/utils'
import { foundInTrash } from '../../common/trash'

const FINISHED_STATUSES = new Set(['done', 'error', 'duplicate', 'in_trash'])
// Still to be sent, all or in part. `waiting` is for room on the server's disk.
const NOT_SENT_STATUSES = new Set(['queued', 'waiting', 'uploading'])
const isFinished = (item) => FINISHED_STATUSES.has(item.status)

function summarizeBatch(succeeded, duplicates, failed, total) {
  if (duplicates.length === 0 && failed === 0) {
    return succeeded === 1
      ? 'Your upload will be available in a few seconds.'
      : `${succeeded} uploads will be available in a few seconds.`
  }
  if (succeeded === 0 && failed === 0) {
    return duplicates.length === 1
      ? `${duplicates[0].file.name} is already in the library.`
      : `All ${duplicates.length} of those videos are already in the library.`
  }
  const parts = []
  if (duplicates.length > 0) parts.push(`${duplicates.length} already in the library`)
  if (failed > 0) parts.push(`${failed} failed`)
  return `${succeeded} of ${total} uploads succeeded — ${parts.join(', ')}.`
}

// Links to the existing copies of duplicate uploads. They open in a new tab so
// the page the uploader is sitting on is left alone. The server leaves out the
// link to a private video the uploader couldn't otherwise see, so those get none.
function renderDuplicateLinks(allItems) {
  const items = allItems.filter((item) => item.duplicate?.url)
  if (items.length === 0) return null
  const link = (item, label) => (
    <Link
      href={item.duplicate.url}
      target="_blank"
      rel="noopener"
      color="inherit"
      underline="always"
      sx={{ fontWeight: 700 }}
    >
      {label}
    </Link>
  )
  if (allItems.length === 1) return link(items[0], 'Open the existing video')
  return (
    <>
      Open the existing videos:{' '}
      {items.map((item, idx) => (
        <React.Fragment key={item.id}>
          {idx > 0 && ', '}
          {link(item, item.duplicate.title || item.file.name)}
        </React.Fragment>
      ))}
    </>
  )
}

// Turned away here, before any of it is sent, rather than by the server once it has all arrived.
function checkVideoType(file, handleAlert) {
  const reason = unsupportedVideoReason(file.name)
  if (!reason) return true
  handleAlert?.({ type: 'error', message: `${file.name}: ${reason}`, open: true })
  return false
}

import { dialogTitleSx, inputSx, labelSx, checkboxSx, helperTextSx } from '../../common/modalStyles'
import { useMobileFullScreenDialog } from '../../common/utils'
import logo from '../../assets/logo.png'
import LightTooltip from '../ui/LightTooltip'
import { ACCEPTED_VIDEO_TYPES, unsupportedVideoReason } from '../../common/constants'
import {
  releaseUploadRoom,
  uploadRemaining,
  waitForUploadRoom,
  withinUploadLimit,
  withinUploadResolution,
} from '../../common/uploadLimits'
import SidebarUploadButton from './SidebarUploadButton'
import UploadLimitNote from './UploadLimitNote'
import UploadTagField, { resolveUploadTags, withTyped } from './UploadTagField'
import usePerFileDetails from './usePerFileDetails'
import DetailsScopeToggle from './DetailsScopeToggle'
import { VideoIcon } from '../settings/settingsIcons'

const Input = styled('input')({
  display: 'none',
})

// A finished file's status and bar. White for done, as the navy theme's accents are.
const QUEUE_STATUS_COLOR = { waiting: 'rgb(var(--fs-muted))', done: 'rgb(var(--fs-text))', duplicate: 'var(--fs-warn, #FFDC48)', error: 'var(--fs-bad, #FF99A2)' }

const uploadButtonSx = {
  background: 'linear-gradient(90deg, #BC00E6, #FF3729)',
  '&:hover': { background: 'linear-gradient(90deg, #CC10F6, #FF4739)' },
  '&.Mui-disabled': { background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.122)', color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' },
  fontWeight: 600,
  px: 3,
}

const numberFormat = new Intl.NumberFormat('en-US')

const logoPulse = keyframes`
  0%, 100% { opacity: 1; }
  50% { opacity: 0.45; }
`

const borderSpin = keyframes`
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
`

const shimmer = keyframes`
  0% { background-position: -400px 0; }
  100% { background-position: 400px 0; }
`

const fadeIn = keyframes`
  from { opacity: 0; }
  to { opacity: 1; }
`

const maskCss = {
  maskImage: `url(${logo})`,
  maskSize: 'contain',
  maskRepeat: 'no-repeat',
  maskPosition: 'center',
  WebkitMaskImage: `url(${logo})`,
  WebkitMaskSize: 'contain',
  WebkitMaskRepeat: 'no-repeat',
  WebkitMaskPosition: 'center',
}

function LogoProgress({ progress, size = 44 }) {
  const isProcessing = progress >= 1
  const fillPct = isProcessing ? 100 : progress * 100
  return (
    <Box sx={{ position: 'relative', width: size, height: size, flexShrink: 0 }}>
      {/* white base — full logo shape */}
      <Box sx={{ position: 'absolute', inset: 0, bgcolor: 'white', ...maskCss }} />
      {/* Colored fill — clips from top, grows upward */}
      <Box
        sx={{
          position: 'absolute',
          inset: 0,
          background: 'linear-gradient(to top, #FF6B00, #FF2E80, #BC00E6)',
          clipPath: `inset(${100 - fillPct}% 0 0 0)`,
          transition: isProcessing ? 'none' : 'clip-path 0.6s cubic-bezier(0.25, 0.1, 0.25, 1)',
          animation: isProcessing ? `${logoPulse} 1.5s ease-in-out infinite` : 'none',
          ...maskCss,
        }}
      />
    </Box>
  )
}

const UploadCard = React.forwardRef(function UploadCard(
  { authenticated, handleAlert, mini, onUploadComplete, dropOnly = false },
  ref,
) {
  const mobileFullScreen = useMobileFullScreenDialog()

  // Upload queue — supports multiple concurrent uploads, each with its own progress
  const [uploadQueue, setUploadQueue] = React.useState([])
  const startedUploadsRef = React.useRef(new Set())
  const uiConfig = getSetting('ui_config')

  // Pre-upload metadata dialog
  const [pendingFiles, setPendingFiles] = React.useState([])
  // Per-file editable display titles, parallel to pendingFiles (batch uploads only)
  const [pendingTitles, setPendingTitles] = React.useState([])
  const [dialogOpen, setDialogOpen] = React.useState(false)
  const [allGames, setAllGames] = React.useState([])
  const [allTags, setAllTags] = React.useState([])
  const [selectedGame, setSelectedGame] = React.useState(null)
  const [selectedTags, setSelectedTags] = React.useState([])
  const [tagInput, setTagInput] = React.useState('')
  const [gameOptions, setGameOptions] = React.useState([])
  const [gameSearchLoading, setGameSearchLoading] = React.useState(false)
  const [gameCreating, setGameCreating] = React.useState(false)
  const [gameInput, setGameInput] = React.useState('')
  const [uploadToGameFolder, setUploadToGameFolder] = React.useState(false)
  const [titleInput, setTitleInput] = React.useState('')
  const [editingTitle, setEditingTitle] = React.useState(false)
  const [titleDraft, setTitleDraft] = React.useState('')
  const [thumbnail, setThumbnail] = React.useState(null)
  const [thumbnailReady, setThumbnailReady] = React.useState(false)
  const [previewUrl, setPreviewUrl] = React.useState(null)
  const [previewPlayable, setPreviewPlayable] = React.useState(false)
  const [availableFolders, setAvailableFolders] = React.useState([])
  const [selectedFolder, setSelectedFolder] = React.useState('')
  // Collections the uploader may add to; empty for anyone who can't manage them.
  const [allCollections, setAllCollections] = React.useState([])
  const [selectedCollection, setSelectedCollection] = React.useState(null)
  const previewUrlRef = React.useRef(null)
  const inputRef = React.useRef(null)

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

  // Called once the dialog has closed, by Upload or Cancel; see options.onClosed.
  const onClosedRef = React.useRef(null)
  const runOnClosed = () => {
    const onClosed = onClosedRef.current
    onClosedRef.current = null
    onClosed?.()
  }

  // options.collection: the uuid of a collection to preselect, when the upload
  // was started from that collection's page. options.onClosed: called when the
  // dialog closes, or straight away when none of the files can be uploaded.
  const intakeFiles = async (files, options = {}) => {
    onClosedRef.current = options.onClosed || null
    const accepted = await withinUploadResolution(
      withinUploadLimit(
        (files || []).filter((f) => checkVideoType(f, handleAlert)),
        handleAlert,
      ),
      handleAlert,
    )
    if (accepted.length === 0) {
      runOnClosed()
      return
    }
    openMetadataDialog(accepted, options)
  }

  React.useImperativeHandle(ref, () => ({
    openFile(file, options) {
      intakeFiles(file ? [file] : [], options)
    },
    openFiles(files, options) {
      intakeFiles(files, options)
    },
  }))

  const clearPreviewUrl = React.useCallback(() => {
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current)
      previewUrlRef.current = null
    }
    setPreviewUrl(null)
    setPreviewPlayable(false)
  }, [])

  const createPreviewUrl = React.useCallback(
    (file) => {
      clearPreviewUrl()
      const url = URL.createObjectURL(file)
      previewUrlRef.current = url
      setPreviewUrl(url)
      setPreviewPlayable(true)
    },
    [clearPreviewUrl],
  )

  React.useEffect(
    () => () => {
      if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current)
    },
    [],
  )

  // The file the thumbnail is being made for: one asked for earlier can finish later.
  const thumbnailForRef = React.useRef(null)

  const extractThumbnail = (file) => {
    thumbnailForRef.current = file
    setThumbnail(null)
    setThumbnailReady(false)
    const url = URL.createObjectURL(file)
    const video = document.createElement('video')
    video.preload = 'auto'
    video.muted = true
    video.src = url
    video.addEventListener('loadeddata', () => {
      video.currentTime = Math.min(video.duration * 0.1, 5)
    })
    video.addEventListener('seeked', () => {
      requestAnimationFrame(() => {
        const canvas = document.createElement('canvas')
        canvas.width = video.videoWidth
        canvas.height = video.videoHeight
        canvas.getContext('2d').drawImage(video, 0, 0)
        const dataUrl = canvas.toDataURL('image/jpeg', 0.85)
        URL.revokeObjectURL(url)
        if (thumbnailForRef.current !== file) return
        setThumbnail(dataUrl)
        setThumbnailReady(true)
      })
    })
    video.addEventListener('error', () => {
      URL.revokeObjectURL(url)
      if (thumbnailForRef.current === file) setThumbnailReady(true)
    })
    video.load()
  }

  const openMetadataDialog = (files, { collection: presetCollection = null } = {}) => {
    setPendingFiles(files)
    setPendingTitles(files.map((f) => f.name.replace(/\.[^/.]+$/, '')))
    details.reset()
    setSelectedGame(null)
    setSelectedTags([])
    setTagInput('')
    setGameInput('')
    setGameOptions([])
    setUploadToGameFolder(false)
    setTitleInput('')
    setEditingTitle(false)
    setTitleDraft('')

    createPreviewUrl(files[0])
    extractThumbnail(files[0])
    const foldersFetch = authenticated
      ? VideoService.getUploadFolders()
      : uiConfig?.allow_public_folder_selection
        ? VideoService.getPublicUploadFolders()
        : Promise.resolve({ data: { folders: [], default_folder: '' } })
    Promise.all([GameService.getGames(), TagService.getTags(), foldersFetch])
      .then(([gRes, tRes, fRes]) => {
        const games = gRes.data || []
        setAllGames(games)
        setGameOptions(games.map((g) => ({ ...g, _source: 'db' })))
        setAllTags(tRes.data || [])
        const folders = fRes.data?.folders || []
        const defaultFolder = fRes.data?.default_folder || ''
        const folderSet = new Set(folders)
        if (defaultFolder && !folderSet.has(defaultFolder)) folderSet.add(defaultFolder)
        const finalFolders = [...folderSet]
        setAvailableFolders(finalFolders)
        setSelectedFolder(finalFolders.includes(defaultFolder) ? defaultFolder : finalFolders[0] || '')
      })
      .catch(() => {
        setAllGames([])
        setGameOptions([])
        setAllTags([])
        setAvailableFolders([])
        setSelectedFolder('')
      })
    // Only the signed-in upload routes take a collection.
    setSelectedCollection(presetCollection ? { uuid: presetCollection } : null)
    if (authenticated) {
      CollectionService.getManageableCollections()
        .then((res) => {
          const collections = Array.isArray(res.data) ? res.data : []
          setAllCollections(collections)
          setSelectedCollection((picked) =>
            picked ? collections.find((c) => c.uuid === picked.uuid) || null : null,
          )
        })
        .catch(() => {
          setAllCollections([])
          setSelectedCollection(null)
        })
    } else {
      setAllCollections([])
    }
    setDialogOpen(true)
  }

  const handleDialogConfirm = async () => {
    // One form after the other, and a shared one once: two files can bring the same new tag.
    const metadataOf = new Map()
    for (const form of details.forms) {
      if (metadataOf.has(form)) continue
      metadataOf.set(form, {
        tag_ids: await resolveUploadTags(form.tags, '', allTags),
        game_id: form.game ? form.game.id : null,
        folder: (form.toGameFolder && form.game ? form.game.name : form.folder) || null,
        collection: (authenticated && selectedCollection?.title && selectedCollection.uuid) || null,
      })
    }
    setTagInput('')
    const isBatch = pendingFiles.length > 1
    const items = pendingFiles.map((file, idx) => ({
      id: `${Date.now()}-${idx}-${file.name}`,
      file,
      // Single file uses the big inline title; batches use the per-file title inputs
      metadata: {
        ...metadataOf.get(details.forms[idx]),
        title: (isBatch ? pendingTitles[idx]?.trim() : titleInput.trim()) || null,
      },
      progress: 0,
      rate: null,
      status: 'queued',
    }))
    setDialogOpen(false)
    setPendingFiles([])
    setUploadQueue((prev) => [...prev, ...items])
    if (isBatch) clearPreviewUrl()
    runOnClosed()
  }

  const handleDialogCancel = () => {
    setDialogOpen(false)
    setPendingFiles([])
    setSelectedGame(null)
    setSelectedTags([])
    setSelectedCollection(null)
    setTagInput('')
    setGameOptions([])
    setGameInput('')
    setUploadToGameFolder(false)
    setTitleInput('')
    setEditingTitle(false)
    setThumbnail(null)
    setThumbnailReady(false)
    clearPreviewUrl()
    runOnClosed()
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
      const existingSgdbIds = new Set(allGames.map((g) => g.steamgriddb_id).filter(Boolean))
      const newFromSgdb = sgdbResults.filter((r) => !existingSgdbIds.has(r.id)).map((r) => ({ ...r, _source: 'sgdb' }))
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
    // New game from SteamGridDB — create it in the DB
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

  const changeHandler = (event) => {
    intakeFiles(Array.from(event.target.files || []))
    // Allow re-selecting the same file(s) later
    event.target.value = ''
  }

  const updateQueueItem = (id, patch) => {
    setUploadQueue((prev) => prev.map((item) => (item.id === id ? { ...item, ...patch } : item)))
  }

  // Function to handle the drop event
  const dropHandler = (event) => {
    event.preventDefault()
    intakeFiles(Array.from(event.dataTransfer.files || []))
  }

  // Prevent default behavior for drag events to enable dropping files
  const dragOverHandler = (event) => {
    event.preventDefault()
  }

  const runUpload = async (item) => {
    const { file, metadata } = item
    const chunkSize = 90 * 1024 * 1024 // 90MB chunk size
    // Parts of a large file in flight at once, after the first. One connection's
    // upload speed is often far below the line's, especially from far away: from
    // Firefox on Windows 50 ms from the server, one part at a time ran at about
    // 8 MB/s and four at once at 19 MB/s. Over HTTP/2 the parts share a single
    // connection, which gains nothing but costs nothing either.
    const chunksAtOnce = 4
    const { tag_ids, game_id, folder, title, collection } = metadata

    // Per-item throttled progress reporting
    let lastUpdate = 0
    const reportProgress = (progress, rate) => {
      if (progress < 0 || progress > 1) return
      uploadRemaining(item.id, file.size * (1 - progress))
      const now = Date.now()
      if (progress === 1 || now - lastUpdate >= 1000) {
        lastUpdate = now
        updateQueueItem(item.id, {
          progress,
          rate: rate ? { ...rate } : null,
          status: progress >= 1 ? 'processing' : 'uploading',
        })
      }
    }

    const appendMetadata = (formData) => {
      if (tag_ids) formData.append('tag_ids', tag_ids)
      if (game_id) formData.append('game_id', game_id)
      if (folder) formData.append('folder', folder)
      if (title) formData.append('title', title)
      if (collection) formData.append('collection', collection)
    }

    try {
      // The room is only told to accounts that may upload; the public form just tries.
      if (authenticated) {
        await waitForUploadRoom(item.id, file.size, () => updateQueueItem(item.id, { status: 'waiting' }))
        updateQueueItem(item.id, { status: 'uploading' })
      }
      if (file.size > chunkSize) {
        const totalChunks = Math.ceil(file.size / chunkSize)

        const fileInfo = `${file.name}-${file.size}-${file.lastModified}`
        let checksum
        if (crypto.subtle) {
          checksum = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(fileInfo)).then((buf) =>
            Array.from(new Uint8Array(buf))
              .map((b) => b.toString(16).padStart(2, '0'))
              .join(''),
          )
        } else {
          // Fallback for non-secure contexts (plain HTTP over network IP).
          // A simple hash is sufficient here — it only correlates upload chunks.
          let h = 0
          for (let i = 0; i < fileInfo.length; i++) {
            h = (Math.imul(31, h) + fileInfo.charCodeAt(i)) | 0
          }
          checksum = (h >>> 0).toString(16).padStart(8, '0')
        }

        // Bytes sent of each part, for one progress figure across the parts in flight.
        const sent = new Array(totalChunks).fill(0)
        const reportSent = () => {
          const loaded = sent.reduce((sum, bytes) => sum + bytes, 0)
          reportProgress(loaded / file.size, { loaded: loaded / Math.pow(10, 6), total: file.size / Math.pow(10, 6) })
        }

        const sendChunk = (chunkIndex) => {
          const start = chunkIndex * chunkSize
          const end = Math.min(start + chunkSize, file.size)
          const chunk = file.slice(start, end)

          const formData = new FormData()
          formData.append('blob', chunk, file.name)
          formData.append('chunkPart', chunkIndex + 1)
          formData.append('totalChunks', totalChunks)
          formData.append('checkSum', checksum)
          formData.append('fileName', file.name)
          formData.append('fileSize', file.size.toString())
          appendLastModified(formData, file)
          formData.append('fileType', file.type)
          appendMetadata(formData)

          const onProgress = (share) => {
            sent[chunkIndex] = Math.min(share, 1) * (end - start)
            reportSent()
          }
          return authenticated
            ? VideoService.uploadChunked(formData, onProgress)
            : VideoService.publicUploadChunked(formData, onProgress)
        }

        // The first part goes alone: the server checks the file's size and the
        // storage limit on it, so an upload it refuses fails before more is sent.
        await sendChunk(0)

        // Then the rest, several at once. The server joins the file when the last
        // part arrives, in whatever order they finish. After a failure no new
        // part starts; the error reaches the catch below.
        let nextChunk = 1
        let failed = false
        const sendRemaining = async () => {
          while (!failed && nextChunk < totalChunks) {
            const chunkIndex = nextChunk++
            try {
              await sendChunk(chunkIndex)
            } catch (err) {
              failed = true
              throw err
            }
          }
        }
        const senders = Math.min(chunksAtOnce, totalChunks - 1)
        await Promise.all(Array.from({ length: senders }, sendRemaining))
      } else {
        const formData = new FormData()
        formData.append('file', file)
        appendLastModified(formData, file)
        appendMetadata(formData)
        if (authenticated) {
          await VideoService.upload(formData, reportProgress)
        } else {
          await VideoService.publicUpload(formData, reportProgress)
        }
      }
      updateQueueItem(item.id, { status: 'done', progress: 1 })
      if (onUploadComplete) onUploadComplete()
    } catch (err) {
      // The server hashes every upload and answers 409 when that content is
      // already in the library. It has removed its copy; nothing more to do.
      const duplicate = err?.response?.status === 409 ? err.response.data : null
      if (duplicate?.error === 'duplicate') {
        updateQueueItem(item.id, { status: 'duplicate', progress: 1, duplicate })
        if (duplicate.added_to_collection && onUploadComplete) onUploadComplete()
        return
      }
      // Someone deleted this same file and it is still in the trash. Asked about once
      // the rest of the batch is through.
      if (duplicate?.error === 'in_trash') {
        updateQueueItem(item.id, { status: 'in_trash', progress: 1, inTrash: duplicate })
        return
      }
      updateQueueItem(item.id, { status: 'error' })
      const reason = uploadErrorReason(err)
      handleAlert({
        type: 'error',
        message: reason
          ? `Failed to upload ${file.name}: ${reason}`
          : `An error occurred while uploading ${file.name}.`,
        open: true,
      })
    } finally {
      releaseUploadRoom(item.id)
    }
  }

  const MAX_CONCURRENT_UPLOADS = 3

  React.useEffect(() => {
    if (uploadQueue.length === 0) return

    // Start queued uploads up to the concurrency limit
    const active = uploadQueue.filter((i) => ['waiting', 'uploading', 'processing'].includes(i.status)).length
    let slots = MAX_CONCURRENT_UPLOADS - active
    for (const item of uploadQueue) {
      if (slots <= 0) break
      if (item.status !== 'queued' || startedUploadsRef.current.has(item.id)) continue
      startedUploadsRef.current.add(item.id)
      slots--
      updateQueueItem(item.id, { status: 'uploading' })
      runUpload(item)
    }

    // Once every upload has finished, show a single summary alert and reset the card
    if (uploadQueue.every(isFinished)) {
      const succeeded = uploadQueue.filter((i) => i.status === 'done').length
      const duplicates = uploadQueue.filter((i) => i.status === 'duplicate')
      const inTrash = uploadQueue.filter((i) => i.status === 'in_trash')
      const failed = uploadQueue.length - succeeded - duplicates.length - inTrash.length
      if (inTrash.length > 0) foundInTrash(inTrash.map((i) => i.inTrash), succeeded)
      if (succeeded > 0 || duplicates.length > 0) {
        handleAlert({
          type: failed > 0 ? 'warning' : succeeded > 0 ? 'success' : 'info',
          message: (
            <>
              {summarizeBatch(succeeded, duplicates, failed, uploadQueue.length - inTrash.length)}
              {duplicates.some((i) => i.duplicate?.added_to_collection) && (
                <> The existing copy was added to the collection.</>
              )}
              {duplicates.length > 0 && <> {renderDuplicateLinks(duplicates)}</>}
            </>
          ),
          // A message with a link in it needs to stay up long enough to click.
          autoHideDuration: duplicates.length > 0 ? 10000 : 3500,
          open: true,
        })
      }
      startedUploadsRef.current.clear()
      setUploadQueue([])
      setThumbnail(null)
      setThumbnailReady(false)
      clearPreviewUrl()
    }
    // eslint-disable-next-line
  }, [uploadQueue])

  const collectionField = authenticated && allCollections.length > 0 && (
    <Box>
      <Typography sx={labelSx}>Collection</Typography>
      <Autocomplete
        options={allCollections}
        value={selectedCollection?.title ? selectedCollection : null}
        onChange={(_, value) => setSelectedCollection(value)}
        getOptionLabel={(o) => o.title || ''}
        isOptionEqualToValue={(o, v) => o.uuid === v.uuid}
        renderOption={(props, option) => (
          <li {...props} key={option.uuid}>
            <Box sx={{ minWidth: 0 }}>
              <Typography noWrap sx={{ fontSize: 14 }}>
                {option.title}
              </Typography>
              <Typography sx={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))' }}>
                {option.video_count ?? 0} video{option.video_count === 1 ? '' : 's'}
              </Typography>
            </Box>
          </li>
        )}
        renderInput={(params) => <TextField {...params} size="small" placeholder="None" sx={inputSx} />}
      />
      {selectedCollection?.title && selectedCollection.access !== 'public' && (
        <Typography sx={{ ...helperTextSx, mt: 0.5 }}>
          This collection isn’t public, so {pendingFiles.length > 1 ? 'these uploads' : 'the upload'} will be
          private too.
        </Typography>
      )}
    </Box>
  )

  const isBatchPending = pendingFiles.length > 1
  const filenameStem = pendingFiles[0] ? pendingFiles[0].name.replace(/\.[^/.]+$/, '') : ''
  const displayTitle = titleInput || filenameStem || 'Untitled'

  // Derived upload state across the whole queue
  const isUploading = uploadQueue.length > 0
  const totalQueueBytes = uploadQueue.reduce((sum, i) => sum + i.file.size, 0)
  const loadedQueueBytes = uploadQueue.reduce(
    // Anything past the uploading stage (processing, done, or failed) counts as fully transferred
    (sum, i) => sum + (NOT_SENT_STATUSES.has(i.status) ? i.progress * i.file.size : i.file.size),
    0,
  )
  const aggregateProgress = totalQueueBytes > 0 ? Math.min(loadedQueueBytes / totalQueueBytes, 1) : 0
  const finishedCount = uploadQueue.filter(isFinished).length
  const allSent = isUploading && uploadQueue.every((i) => !NOT_SENT_STATUSES.has(i.status))
  // Nothing is moving: what is left waits for room on the server's disk.
  const allWaiting =
    uploadQueue.some((i) => i.status === 'waiting') &&
    uploadQueue.every((i) => i.status === 'waiting' || i.status === 'queued' || isFinished(i))
  const singleUpload = uploadQueue.length === 1 ? uploadQueue[0] : null
  const overallProgress = singleUpload ? singleUpload.progress : aggregateProgress

  // The progress card opens below the Upload buttons, which can be under the fold
  // of the sidebar's scrolling middle: bring it into view when an upload starts.
  const progressRef = React.useRef(null)
  React.useEffect(() => {
    if (isUploading) progressRef.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [isUploading])
  const percentText = `${(100 * overallProgress).toFixed(0)}%`
  const stateText = allWaiting ? 'Waiting for space' : allSent ? 'Processing...' : `Uploading ${percentText}`

  const showPreviewOf = (index) => {
    createPreviewUrl(pendingFiles[index])
    extractThumbnail(pendingFiles[index])
  }

  // With each video on its own, the preview and the fields are the picked one's.
  const selectPending = (index) => {
    // A game being added goes to the video it was picked for.
    if (!details.separate || index === details.active || gameCreating) return
    details.select(index)
    showPreviewOf(index)
  }

  const changeSeparate = (on) => {
    details.changeSeparate(on)
    if (!on && details.active !== 0) showPreviewOf(0)
  }

  const inlineTitleEl = isBatchPending ? (
    <Box sx={{ mb: 2 }}>
      <Typography
        sx={{
          fontWeight: 800,
          fontSize: 22,
          lineHeight: 1.3,
          color: 'rgb(var(--fs-text))',
          fontFamily: '"Montserrat",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif',
        }}
      >
        {pendingFiles.length} videos
      </Typography>
      <Typography sx={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))', mt: 0.25 }}>
        {details.separate
          ? `Game, folder and tags are for “${pendingTitles[details.active]?.trim() || pendingFiles[details.active]?.name}”. Pick another video from the list to set its own.`
          : `Game, folder and tags below will be applied to all ${pendingFiles.length} videos.`}
      </Typography>
      <DetailsScopeToggle
        noun="video"
        separate={details.separate}
        onChange={changeSeparate}
        disabled={gameCreating}
      />
    </Box>
  ) : (
    <Box sx={{ mb: 2 }}>
      {editingTitle ? (
        <input
          autoFocus
          value={titleDraft}
          onChange={(e) => setTitleDraft(e.target.value)}
          onBlur={() => {
            setTitleInput(titleDraft.trim())
            setEditingTitle(false)
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter') e.target.blur()
            if (e.key === 'Escape') {
              setTitleDraft(titleInput)
              setEditingTitle(false)
            }
          }}
          maxLength={200}
          style={{
            width: '100%',
            background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.122)',
            border: 'none',
            borderRadius: '6px',
            outline: 'none',
            color: 'rgb(var(--fs-text))',
            fontWeight: 800,
            fontSize: 22,
            lineHeight: 1.3,
            padding: '2px 6px',
            boxSizing: 'border-box',
            fontFamily: '"Montserrat",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif',
          }}
        />
      ) : (
        <Box
          onClick={() => {
            setTitleDraft(titleInput)
            setEditingTitle(true)
          }}
          sx={{
            display: 'flex',
            alignItems: 'center',
            cursor: 'text',
            borderRadius: '6px',
            px: '6px',
            mx: '-6px',
            transition: 'background 0.15s',
            '&:hover': { background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.122)' },
          }}
        >
          <Typography
            sx={{
              fontWeight: 800,
              fontSize: 22,
              lineHeight: 1.3,
              color: titleInput || filenameStem ? 'rgb(var(--fs-text))' : 'rgb(var(--fs-text) / max(0.333, var(--fs-least, 0)))',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
              fontFamily: '"Montserrat",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif',
            }}
          >
            {displayTitle}
          </Typography>
        </Box>
      )}
    </Box>
  )

  const updatePendingTitle = (idx, value) => {
    setPendingTitles((prev) => {
      const next = [...prev]
      next[idx] = value
      return next
    })
  }

  const pendingFilesCaption = isBatchPending ? (
    <Box sx={{ mt: 1.25 }}>
      <Typography sx={{ ...labelSx, mb: 0.75 }}>Titles</Typography>
      <Box
        sx={{
          maxHeight: details.separate ? 220 : 150,
          overflowY: 'auto',
          pr: 0.5,
          display: 'flex',
          flexDirection: 'column',
          gap: 0.75,
        }}
      >
        {pendingFiles.map((f, idx) => {
          const picked = details.separate && idx === details.active
          const { game, tags } = details.forms[idx]
          const summary = [game?.name, tags.map((t) => t.name).join(', ')].filter(Boolean).join(' · ')
          return (
            <Box
              key={`${f.name}-${idx}`}
              onClick={() => selectPending(idx)}
              sx={{
                borderRadius: '6px',
                border: '1px solid',
                borderColor: picked ? 'rgb(var(--fs-accent-strong))' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
                background: picked ? 'rgb(var(--fs-accent-strong) / 0.122)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
                cursor: details.separate ? 'pointer' : 'default',
                transition: 'border-color 0.15s, background 0.15s',
                '&:focus-within': { borderColor: picked ? 'rgb(var(--fs-accent-strong))' : 'rgb(var(--fs-accent-strong) / 0.502)' },
              }}
            >
              <Box sx={{ display: 'flex', alignItems: 'center' }}>
                <Box
                  component="input"
                  value={pendingTitles[idx] ?? ''}
                  placeholder={f.name.replace(/\.[^/.]+$/, '')}
                  onChange={(e) => updatePendingTitle(idx, e.target.value)}
                  onFocus={() => selectPending(idx)}
                  maxLength={200}
                  title={f.name}
                  aria-label={`Title of ${f.name}`}
                  sx={{
                    flex: 1,
                    minWidth: 0,
                    boxSizing: 'border-box',
                    background: 'none',
                    border: 'none',
                    outline: 'none',
                    color: 'rgb(var(--fs-text))',
                    fontSize: 12.5,
                    lineHeight: 1.4,
                    padding: '5px 8px',
                    fontFamily: 'inherit',
                    '&::placeholder': { color: 'rgb(var(--fs-text) / max(0.302, var(--fs-least, 0)))' },
                  }}
                />
                <Typography component="span" sx={{ flexShrink: 0, pr: 1, fontSize: 11, color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' }}>
                  {f.name.match(/\.[^/.]+$/)?.[0].toLowerCase()}
                </Typography>
              </Box>
              {details.separate && (
                <Typography noWrap sx={{ px: 1, pb: 0.5, fontSize: 11, color: summary ? 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))' : 'rgb(var(--fs-text) / 0.302)' }}>
                  {summary || 'No game or tags'}
                </Typography>
              )}
            </Box>
          )
        })}
      </Box>
    </Box>
  ) : (
    <Typography
      sx={{
        mt: 1,
        fontSize: 11,
        color: 'rgb(var(--fs-text) / max(0.302, var(--fs-least, 0)))',
        textAlign: 'center',
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
      }}
    >
      {pendingFiles[0]?.name}
    </Typography>
  )

  const renderLocalVideoPreview = (sx = {}) =>
    previewUrl && previewPlayable ? (
      <Box
        component="video"
        src={previewUrl}
        poster={thumbnail || undefined}
        muted
        autoPlay
        loop
        playsInline
        disablePictureInPicture
        controlsList="nofullscreen nodownload noremoteplayback"
        onCanPlay={(event) => {
          const playPromise = event.currentTarget.play()
          if (playPromise?.catch) playPromise.catch(() => {})
        }}
        onContextMenu={(e) => e.preventDefault()}
        onError={() => setPreviewPlayable(false)}
        sx={{
          width: '100%',
          height: '100%',
          objectFit: 'cover',
          display: 'block',
          ...sx,
        }}
      />
    ) : null

  if (!uploadsAllowed(authenticated, uiConfig)) return null

  if (dropOnly) {
    return (
      <Dialog open={dialogOpen} onClose={handleDialogCancel} maxWidth="md" fullWidth {...mobileFullScreen}>
        <DialogTitle sx={{ px: 3, pt: 2.5, pb: 0 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
            <CloudUploadIcon sx={{ color: 'rgb(var(--fs-accent-strong))', fontSize: 24, flexShrink: 0 }} />
            <Typography sx={{ ...dialogTitleSx, fontSize: 16 }}>{isBatchPending ? `Upload ${pendingFiles.length} Videos` : 'Upload Video'}</Typography>
          </Box>
        </DialogTitle>
        <DialogContent sx={{ pt: '16px !important', px: 3 }}>
          {inlineTitleEl}
          {/* Side by side on desktop; stacked on a phone, where the dialog is fullscreen
              and a half-width column would squeeze the fields for no reason. */}
          <Box
            sx={{
              display: 'flex',
              flexDirection: { xs: 'column', sm: 'row' },
              gap: 3,
              alignItems: { xs: 'stretch', sm: 'flex-start' },
            }}
          >
            {/* Thumbnail — left column */}
            <Box sx={{ flex: { xs: 'none', sm: 1 }, width: '100%' }}>
              <Box
                sx={{
                  width: '100%',
                  aspectRatio: '16/9',
                  borderRadius: '8px',
                  overflow: 'hidden',
                  bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
                  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
                  position: 'relative',
                }}
              >
                {thumbnailReady && thumbnail && (
                  <Box
                    component="img"
                    src={thumbnail}
                    alt="thumbnail"
                    sx={{
                      width: '100%',
                      height: '100%',
                      objectFit: 'cover',
                      display: 'block',
                      animation: `${fadeIn} 0.6s ease`,
                    }}
                  />
                )}
                {renderLocalVideoPreview({
                  position: 'absolute',
                  inset: 0,
                  animation: `${fadeIn} 0.3s ease`,
                })}
                {!thumbnailReady && (!previewUrl || !previewPlayable) && (
                  <Box
                    sx={{
                      position: 'absolute',
                      inset: 0,
                      background: 'linear-gradient(90deg, rgb(var(--fs-tint, var(--fs-text)) / 0.031) 25%, rgb(var(--fs-tint, var(--fs-text)) / 0.094) 50%, rgb(var(--fs-tint, var(--fs-text)) / 0.031) 75%)',
                      backgroundSize: '800px 100%',
                      animation: `${shimmer} 1.4s ease-in-out infinite`,
                    }}
                  />
                )}
                {thumbnailReady && !thumbnail && (!previewUrl || !previewPlayable) && (
                  <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%' }}>
                    <CloudUploadIcon sx={{ color: 'rgb(var(--fs-text) / max(0.2, var(--fs-least, 0)))', fontSize: 32 }} />
                  </Box>
                )}
              </Box>
              {pendingFilesCaption}
            </Box>

            {/* Form fields — right column */}
            <Box
              sx={{
                flex: { xs: 'none', sm: 1 },
                width: '100%',
                minWidth: 0,
                display: 'flex',
                flexDirection: 'column',
                gap: 2,
              }}
            >
              {/* Game selector */}
              <Box>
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
                  disabled={gameCreating}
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
                      {option._source === 'sgdb' &&
                        option.release_date &&
                        ` (${new Date(option.release_date * 1000).getFullYear()})`}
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
                        sx={checkboxSx}
                      />
                    }
                    label={<Typography sx={helperTextSx}>Auto-sort into game folder</Typography>}
                    sx={{ mt: 0.5, ml: 0 }}
                  />
                )}
              </Box>
              <Box sx={{ opacity: uploadToGameFolder && selectedGame ? 0.5 : 1 }}>
                <Typography sx={labelSx}>Upload Folder</Typography>
                <Autocomplete
                  options={availableFolders}
                  value={uploadToGameFolder && selectedGame ? selectedGame.name : selectedFolder || null}
                  onChange={(_, value) => setSelectedFolder(value || '')}
                  disableClearable={uploadToGameFolder ? true : !!selectedFolder}
                  disabled={uploadToGameFolder && !!selectedGame}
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
              />
              {collectionField}
            </Box>
          </Box>
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2.5, pt: 1 }}>
          <UploadLimitNote video />
          <Button
            onClick={handleDialogCancel}
            sx={{ color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))', '&:hover': { color: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.059)' } }}
          >
            Cancel
          </Button>
          <Button
            onClick={handleDialogConfirm}
            variant="contained"
            disabled={gameCreating}
            startIcon={gameCreating ? <CircularProgress size={16} color="inherit" /> : null}
            sx={uploadButtonSx}
          >
            {gameCreating ? 'Adding game…' : 'Upload'}
          </Button>
        </DialogActions>
      </Dialog>
    )
  }

  return (
    <>
      <Input
        ref={inputRef}
        id="icon-button-file"
        accept={ACCEPTED_VIDEO_TYPES}
        type="file"
        name="file"
        multiple
        onChange={changeHandler}
      />
      <SidebarUploadButton
        icon={<VideoIcon size={18} />}
        label="Videos"
        mini={mini}
        onClick={() => inputRef.current?.click()}
        onDrop={dropHandler}
        onDragOver={dragOverHandler}
      />
      {isUploading && (
        <LightTooltip arrow title={mini ? stateText : ''} placement="right">
          {/* Below both buttons, across the row: the spinning gradient ring around it
              is the upload's border, the card itself sits 2px inside. */}
          <Box
            ref={progressRef}
            sx={{
              order: 2,
              gridColumn: '1 / -1',
              position: 'relative',
              p: '2px',
              borderRadius: mini ? '9px' : '10px',
              overflow: 'hidden',
              '&::before': {
                content: '""',
                position: 'absolute',
                inset: '-100%',
                background: 'conic-gradient(#BC00E6DF, #FF3729D9, rgb(var(--fs-accent-strong)), #BC00E6DF)',
                animation: `${borderSpin} 1s linear infinite`,
              },
            }}
          >
            <Box
              sx={{
                position: 'relative',
                display: 'flex',
                alignItems: 'center',
                justifyContent: mini ? 'center' : 'flex-start',
                height: mini ? 36 : 'auto',
                minHeight: mini ? 0 : 72,
                borderRadius: mini ? '7px' : '8px',
                background: 'rgb(var(--fs-panel))',
                overflow: 'hidden',
              }}
            >
              {mini ? (
                <Typography sx={{ fontWeight: 700, fontSize: 11, color: 'rgb(var(--fs-text))' }}>
                  {aggregateProgress < 1 ? `${(100 * aggregateProgress).toFixed(0)}%` : '100%'}
                </Typography>
              ) : (
                <>
                  {previewUrl && previewPlayable && (
                    <>
                      {renderLocalVideoPreview({
                        position: 'absolute',
                        inset: 0,
                        opacity: 0.72,
                        pointerEvents: 'none',
                      })}
                      <Box
                        sx={{
                          position: 'absolute',
                          inset: 0,
                          background: 'linear-gradient(90deg, rgb(var(--fs-panel) / 0.92), rgb(var(--fs-panel) / 0.58))',
                          pointerEvents: 'none',
                        }}
                      />
                    </>
                  )}
                  <Box sx={{ position: 'relative', width: '100%', minWidth: 0, p: '12px' }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                      <LogoProgress progress={overallProgress} size={40} />
                      <Box sx={{ minWidth: 0 }}>
                        <Typography
                          sx={{ fontWeight: 700, fontSize: 14, color: 'rgb(var(--fs-text))', lineHeight: 1.3, whiteSpace: 'nowrap' }}
                        >
                          {stateText}
                        </Typography>
                        {singleUpload && (
                          <Typography
                            sx={{
                              fontSize: 11,
                              color: 'rgb(var(--fs-muted))',
                              lineHeight: 1.3,
                              whiteSpace: 'nowrap',
                              overflow: 'hidden',
                              textOverflow: 'ellipsis',
                            }}
                          >
                            {singleUpload.file.name}
                          </Typography>
                        )}
                        <Typography sx={{ fontSize: 11, color: 'rgb(var(--fs-muted))', lineHeight: 1.3, whiteSpace: 'nowrap' }}>
                          {allWaiting
                            ? 'Starts by itself soon'
                            : allSent
                              ? 'Please wait...'
                              : singleUpload
                                ? singleUpload.rate
                                  ? `${numberFormat.format(singleUpload.rate.loaded.toFixed(0))} / ${numberFormat.format(singleUpload.rate.total.toFixed(0))} MB`
                                  : 'Starting...'
                                : `${finishedCount} of ${uploadQueue.length} complete`}
                        </Typography>
                      </Box>
                    </Box>
                    {uploadQueue.length > 1 && (
                      <Box sx={{ mt: '10px', maxHeight: 132, overflowY: 'auto', pr: 0.5 }}>
                        {uploadQueue.map((item) => (
                          <Box key={item.id} sx={{ mb: 1 }}>
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                              <Typography
                                sx={{
                                  flex: 1,
                                  minWidth: 0,
                                  fontSize: 11,
                                  color: 'rgb(var(--fs-muted))',
                                  textAlign: 'left',
                                  overflow: 'hidden',
                                  textOverflow: 'ellipsis',
                                  whiteSpace: 'nowrap',
                                  lineHeight: 1.4,
                                }}
                              >
                                {item.file.name}
                              </Typography>
                              <Typography
                                sx={{
                                  fontSize: 11,
                                  fontWeight: 700,
                                  lineHeight: 1.4,
                                  flexShrink: 0,
                                  color: QUEUE_STATUS_COLOR[item.status] || 'rgb(var(--fs-bright))',
                                }}
                              >
                                {item.status === 'queued'
                                  ? 'Queued'
                                  : item.status === 'waiting'
                                    ? 'Waiting for space'
                                    : item.status === 'processing'
                                      ? 'Processing'
                                      : item.status === 'done'
                                        ? 'Done'
                                        : item.status === 'error'
                                          ? 'Failed'
                                          : item.status === 'duplicate'
                                            ? 'Already exists'
                                            : item.status === 'in_trash'
                                              ? 'In the trash'
                                              : `${(100 * item.progress).toFixed(0)}%`}
                              </Typography>
                            </Box>
                            <Box
                              sx={{
                                mt: 0.5,
                                height: '3px',
                                borderRadius: '2px',
                                bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.102)',
                                overflow: 'hidden',
                              }}
                            >
                              <Box
                                sx={{
                                  height: '100%',
                                  width: `${(100 * (item.status === 'done' || item.status === 'processing' ? 1 : item.progress)).toFixed(1)}%`,
                                  borderRadius: '2px',
                                  background:
                                    QUEUE_STATUS_COLOR[item.status] ||
                                    'linear-gradient(90deg, #BC00E6, #FF2E80, var(--fs-warn, #FF6B00))',
                                  transition: 'width 0.6s cubic-bezier(0.25, 0.1, 0.25, 1)',
                                }}
                              />
                            </Box>
                          </Box>
                        ))}
                      </Box>
                    )}
                  </Box>
                </>
              )}
            </Box>
          </Box>
        </LightTooltip>
      )}

      {/* Pre-upload metadata dialog */}
      <Dialog open={dialogOpen} onClose={handleDialogCancel} maxWidth="md" fullWidth {...mobileFullScreen}>
        <DialogTitle sx={{ px: 3, pt: 2.5, pb: 0 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
            <CloudUploadIcon sx={{ color: 'rgb(var(--fs-text))', fontSize: 24, flexShrink: 0 }} />
            <Typography sx={{ ...dialogTitleSx, fontSize: 16 }}>{isBatchPending ? `Upload ${pendingFiles.length} Videos` : 'Upload Video'}</Typography>
          </Box>
        </DialogTitle>
        <DialogContent sx={{ pt: '16px !important', px: 3 }}>
          {inlineTitleEl}
          {/* Side by side on desktop; stacked on a phone, where the dialog is fullscreen
              and a half-width column would squeeze the fields for no reason. */}
          <Box
            sx={{
              display: 'flex',
              flexDirection: { xs: 'column', sm: 'row' },
              gap: 3,
              alignItems: { xs: 'stretch', sm: 'flex-start' },
            }}
          >
            {/* Thumbnail — left column */}
            <Box sx={{ flex: { xs: 'none', sm: 1 }, width: '100%' }}>
              <Box
                sx={{
                  width: '100%',
                  aspectRatio: '16/9',
                  borderRadius: '8px',
                  overflow: 'hidden',
                  bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
                  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
                  position: 'relative',
                }}
              >
                {thumbnailReady && thumbnail && (
                  <Box
                    component="img"
                    src={thumbnail}
                    alt="thumbnail"
                    sx={{
                      width: '100%',
                      height: '100%',
                      objectFit: 'cover',
                      display: 'block',
                      animation: `${fadeIn} 0.6s ease`,
                    }}
                  />
                )}
                {renderLocalVideoPreview({
                  position: 'absolute',
                  inset: 0,
                  animation: `${fadeIn} 0.3s ease`,
                })}
                {!thumbnailReady && (!previewUrl || !previewPlayable) && (
                  <Box
                    sx={{
                      position: 'absolute',
                      inset: 0,
                      background: 'linear-gradient(90deg, rgb(var(--fs-tint, var(--fs-text)) / 0.031) 25%, rgb(var(--fs-tint, var(--fs-text)) / 0.094) 50%, rgb(var(--fs-tint, var(--fs-text)) / 0.031) 75%)',
                      backgroundSize: '800px 100%',
                      animation: `${shimmer} 1.4s ease-in-out infinite`,
                    }}
                  />
                )}
                {thumbnailReady && !thumbnail && (!previewUrl || !previewPlayable) && (
                  <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%' }}>
                    <CloudUploadIcon sx={{ color: 'rgb(var(--fs-text) / max(0.2, var(--fs-least, 0)))', fontSize: 32 }} />
                  </Box>
                )}
              </Box>
              {pendingFilesCaption}
            </Box>

            {/* Form fields — right column */}
            <Box
              sx={{
                flex: { xs: 'none', sm: 1 },
                width: '100%',
                minWidth: 0,
                display: 'flex',
                flexDirection: 'column',
                gap: 2,
              }}
            >
              {/* Game selector */}
              <Box>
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
                  disabled={gameCreating}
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
                      {option._source === 'sgdb' &&
                        option.release_date &&
                        ` (${new Date(option.release_date * 1000).getFullYear()})`}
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
                        sx={checkboxSx}
                      />
                    }
                    label={<Typography sx={helperTextSx}>Auto-sort into game folder</Typography>}
                    sx={{ mt: 0.5, ml: 0 }}
                  />
                )}
              </Box>

              {/* Folder selector */}
              <Box sx={{ opacity: uploadToGameFolder && selectedGame ? 0.5 : 1 }}>
                <Typography sx={labelSx}>Upload Folder</Typography>
                <Autocomplete
                  options={availableFolders}
                  value={uploadToGameFolder && selectedGame ? selectedGame.name : selectedFolder || null}
                  onChange={(_, value) => setSelectedFolder(value || '')}
                  disableClearable={uploadToGameFolder ? true : !!selectedFolder}
                  disabled={uploadToGameFolder && !!selectedGame}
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
              />
              {collectionField}
            </Box>
          </Box>
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2.5, pt: 1 }}>
          <UploadLimitNote video />
          <Button
            onClick={handleDialogCancel}
            sx={{ color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))', '&:hover': { color: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.059)' } }}
          >
            Cancel
          </Button>
          <Button
            onClick={handleDialogConfirm}
            variant="contained"
            disabled={gameCreating}
            startIcon={gameCreating ? <CircularProgress size={16} color="inherit" /> : null}
            sx={uploadButtonSx}
          >
            {gameCreating ? 'Adding game…' : 'Upload'}
          </Button>
        </DialogActions>
      </Dialog>
    </>
  )
})

export default UploadCard
