import React, { useState, useEffect, useCallback, useMemo } from 'react'
import {
  Box,
  Button,
  Checkbox,
  Chip,
  CircularProgress,
  IconButton,
  InputAdornment,
  Modal,
  Popover,
  Stack,
  TextField,
  Tooltip,
  Typography,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  useMediaQuery,
  useTheme,
} from '@mui/material'
import DeleteIcon from '@mui/icons-material/Delete'
import DriveFileMoveIcon from '@mui/icons-material/DriveFileMove'
import CreateNewFolderIcon from '@mui/icons-material/CreateNewFolder'
import SearchIcon from '@mui/icons-material/Search'
import FolderIcon from '@mui/icons-material/Folder'
import OpenInNewIcon from '@mui/icons-material/OpenInNew'
import LockIcon from '@mui/icons-material/Lock'
import PersonIcon from '@mui/icons-material/Person'
import LockOpenIcon from '@mui/icons-material/LockOpen'
import ContentCutIcon from '@mui/icons-material/ContentCut'
import VideoSettingsIcon from '@mui/icons-material/VideoSettings'
import RefreshIcon from '@mui/icons-material/Refresh'
import KeyboardArrowDownIcon from '@mui/icons-material/KeyboardArrowDown'
import KeyboardArrowRightIcon from '@mui/icons-material/KeyboardArrowRight'
import DriveFileRenameOutlineIcon from '@mui/icons-material/DriveFileRenameOutline'
import TuneIcon from '@mui/icons-material/Tune'
import DeleteSweepIcon from '@mui/icons-material/DeleteSweep'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import Select from 'react-select'
import { folderSelectTheme as selectFolderTheme } from '../../common/reactSelectThemes'
import MarqueeSingleValue, { MarqueeOption } from '../ui/MarqueeSingleValue'
import OutlinedIconButton from '../ui/OutlinedIconButton'
import FolderPrivacyToggle from './FolderPrivacyToggle'
import { ChatOnlyFilter, ChatOnlyMark, PutInLibrary } from './ChatOnly'
import FolderLinkActions from './FolderLinkActions'
import { dialogPaperSx, inputSx, labelSx } from '../../common/modalStyles'
import Api from '../../services/Api'
import { deleteMedia, goneFromDesktop, trashDays, useRestoredTick } from '../../common/trash'
import {
  formatSize,
  formatTableDate,
  formatDuration,
  formatResolution,
  uploaderLabel,
  uploaderOptionLabel,
  uploaderSortKey,
} from '../../common/utils'
import UploaderMention from '../user/UploaderMention'
import VideoLibraryIcon from '@mui/icons-material/VideoLibrary'
import EmptyState, { NoResults } from '../ui/EmptyState'
import { bodyCellSx, countOf, folderRowSx, headCellSx, sortFiles } from './fileManagerUtils'
import {
  BulkRenameDialog,
  ConfirmDialog,
  CreateFolderDialog,
  MoveDialog,
  SetUploaderDialog,
} from './FileManagerDialogs'

// Columns that can be toggled visible/hidden
const TOGGLEABLE_COLUMNS = [
  'Duration',
  'Resolution',
  'Transcodes',
  'Cropped',
  'Privacy',
  'Password',
  'Uploader',
  'Date',
  'Total Size',
]

const VideoFileRow = React.memo(function VideoFileRow({ file, isSelected, onToggle, hiddenColumns }) {
  const displayName = file.title || file.filename
  // The SDR copy of an HDR source is a derived rendition like the resolution transcodes.
  const sdrState = file.has_sdr ? 'ready' : file.sdr_error ? 'failed' : file.is_hdr && file.tonemap ? 'pending' : null
  const hasTranscodes = file.has_480p || file.has_720p || file.has_1080p || !!sdrState
  return (
    <TableRow
      hover
      selected={isSelected}
      onClick={() => onToggle(file.video_id)}
      sx={{
        cursor: 'pointer',
        bgcolor: isSelected ? 'rgb(var(--fs-accent) / 0.078)' : 'transparent',
        '&:hover': { bgcolor: isSelected ? 'rgb(var(--fs-accent) / 0.118)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.031)' },
        '&.Mui-selected': { bgcolor: 'rgb(var(--fs-accent) / 0.078)' },
        '&.Mui-selected:hover': { bgcolor: 'rgb(var(--fs-accent) / 0.118)' },
      }}
    >
      {/* Checkbox */}
      <TableCell
        padding="checkbox"
        sx={{ borderBottom: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.051)' }}
        onClick={(e) => {
          e.stopPropagation()
          onToggle(file.video_id)
        }}
      >
        <Checkbox
          size="small"
          checked={isSelected}
          onChange={() => {}}
          sx={{ color: 'rgb(var(--fs-text) / max(0.267, var(--fs-least, 0)))', '&.Mui-checked': { color: 'rgb(var(--fs-accent))' } }}
        />
      </TableCell>

      {/* Privacy spacer */}
      <TableCell padding="checkbox" sx={{ ...bodyCellSx }} />

      {/* Name */}
      <TableCell sx={{ ...bodyCellSx, maxWidth: 300, overflow: 'hidden' }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, overflow: 'hidden' }}>
          <Tooltip title={displayName} placement="top" enterDelay={600}>
            <Typography
              sx={{
                fontSize: 13,
                color: 'rgb(var(--fs-text) / 0.8)',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
                flex: 1,
              }}
            >
              {displayName}
            </Typography>
          </Tooltip>
          <Tooltip title="Open in new tab">
            <IconButton
              size="small"
              onClick={(e) => {
                e.stopPropagation()
                window.open(`/w/${file.video_id}`, '_blank')
              }}
              sx={{ color: 'rgb(var(--fs-text) / max(0.2, var(--fs-least, 0)))', p: 0.25, flexShrink: 0, '&:hover': { color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))' } }}
            >
              <OpenInNewIcon sx={{ fontSize: 13 }} />
            </IconButton>
          </Tooltip>
        </Box>
      </TableCell>

      {/* Size */}
      <TableCell sx={{ ...bodyCellSx }}>
        <Tooltip
          arrow
          placement="top"
          title={
            file.derived_size > 0 ? (
              <Box>
                <Typography sx={{ fontSize: 12 }}>Derived: {formatSize(file.derived_size)}</Typography>
                <Typography sx={{ fontSize: 12 }}>
                  Total: {formatSize((file.size || 0) + (file.derived_size || 0))}
                </Typography>
              </Box>
            ) : (
              ''
            )
          }
        >
          <Typography sx={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.467, var(--fs-least, 0)))' }}>{formatSize(file.size)}</Typography>
        </Tooltip>
      </TableCell>

      {/* Total Size */}
      {!hiddenColumns.has('Total Size') && (
        <TableCell sx={{ ...bodyCellSx }}>
          <Typography sx={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.467, var(--fs-least, 0)))' }}>
            {formatSize((file.size || 0) + (file.derived_size || 0))}
          </Typography>
        </TableCell>
      )}

      {/* Duration */}
      {!hiddenColumns.has('Duration') && (
        <TableCell sx={{ ...bodyCellSx }}>
          <Typography sx={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.467, var(--fs-least, 0)))' }}>{formatDuration(file.duration)}</Typography>
        </TableCell>
      )}

      {/* Resolution */}
      {!hiddenColumns.has('Resolution') && (
        <TableCell sx={{ ...bodyCellSx }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
            <Chip
              label={formatResolution(file.width, file.height)}
              size="small"
              sx={{
                height: 17,
                fontSize: 10,
                bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.071)',
                color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))',
                '& .MuiChip-label': { px: 0.75 },
              }}
            />
            {file.is_hdr && (
              <Chip
                label="HDR"
                title="HDR source"
                size="small"
                sx={{
                  height: 17,
                  fontSize: 10,
                  bgcolor: '#F0824A18',
                  color: '#F0824ABB',
                  border: '1px solid #F0824A33',
                  '& .MuiChip-label': { px: 0.75 },
                }}
              />
            )}
          </Box>
        </TableCell>
      )}

      {/* Transcodes */}
      {!hiddenColumns.has('Transcodes') && (
        <TableCell sx={{ ...bodyCellSx }}>
          {hasTranscodes ? (
            <Box sx={{ display: 'flex', gap: 0.4, flexWrap: 'wrap' }}>
              {sdrState && (
                <Chip
                  label="SDR"
                  title={
                    sdrState === 'ready'
                      ? `Tone mapped to SDR (${file.tonemap})`
                      : sdrState === 'failed'
                        ? `SDR conversion failed: ${file.sdr_error}`
                        : `Converting to SDR (${file.tonemap})`
                  }
                  size="small"
                  sx={{
                    height: 17,
                    fontSize: 10,
                    bgcolor: sdrState === 'ready' ? '#1DB95418' : sdrState === 'failed' ? '#F0824A18' : 'transparent',
                    color: sdrState === 'ready' ? 'var(--fs-good, #1DB954)' : sdrState === 'failed' ? 'var(--fs-warn, #F5A37C)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)',
                    border:
                      sdrState === 'ready'
                        ? '1px solid #1DB95433'
                        : sdrState === 'failed'
                          ? '1px solid #F0824A66'
                          : '1px dashed rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
                    '& .MuiChip-label': { px: 0.75 },
                  }}
                />
              )}
              {file.has_1080p && (
                <Chip
                  label="1080p"
                  size="small"
                  sx={{
                    height: 17,
                    fontSize: 10,
                    bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.071)',
                    color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))',
                    '& .MuiChip-label': { px: 0.75 },
                  }}
                />
              )}
              {file.has_720p && (
                <Chip
                  label="720p"
                  size="small"
                  sx={{
                    height: 17,
                    fontSize: 10,
                    bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.071)',
                    color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))',
                    '& .MuiChip-label': { px: 0.75 },
                  }}
                />
              )}
              {file.has_480p && (
                <Chip
                  label="480p"
                  size="small"
                  sx={{
                    height: 17,
                    fontSize: 10,
                    bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.071)',
                    color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))',
                    '& .MuiChip-label': { px: 0.75 },
                  }}
                />
              )}
            </Box>
          ) : (
            <Typography sx={{ fontSize: 11, color: 'rgb(var(--fs-text) / max(0.2, var(--fs-least, 0)))' }}>—</Typography>
          )}
        </TableCell>
      )}

      {/* Cropped */}
      {!hiddenColumns.has('Cropped') && (
        <TableCell sx={{ ...bodyCellSx }}>
          {file.has_crop ? (
            <Chip
              label="Cropped"
              size="small"
              sx={{
                height: 17,
                fontSize: 10,
                bgcolor: '#FF990018',
                color: '#FF9900BB',
                border: '1px solid #FF990033',
                '& .MuiChip-label': { px: 0.75 },
              }}
            />
          ) : (
            <Typography sx={{ fontSize: 11, color: 'rgb(var(--fs-text) / max(0.2, var(--fs-least, 0)))' }}>—</Typography>
          )}
        </TableCell>
      )}

      {/* Privacy */}
      {!hiddenColumns.has('Privacy') && (
        <TableCell sx={{ ...bodyCellSx }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
            <Chip
              label={file.private ? 'Private' : 'Public'}
              size="small"
              sx={{
                height: 17,
                fontSize: 10,
                bgcolor: file.private ? 'rgb(var(--fs-tint, var(--fs-text)) / 0.071)' : '#1DB95418',
                color: file.private ? 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' : 'var(--fs-good, #1DB954)',
                border: '1px solid',
                borderColor: file.private ? 'rgb(var(--fs-tint, var(--fs-text)) / 0.133)' : '#1DB95433',
                '& .MuiChip-label': { px: 0.75 },
              }}
            />
            {file.chat_only && <ChatOnlyMark />}
          </Box>
        </TableCell>
      )}

      {/* Password */}
      {!hiddenColumns.has('Password') && (
        <TableCell sx={{ ...bodyCellSx }}>
          <Box sx={{ display: 'flex', alignItems: 'center' }}>
            {file.has_password ? (
              <LockIcon sx={{ fontSize: 14, color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' }} />
            ) : (
              <Typography sx={{ fontSize: 11, color: 'rgb(var(--fs-text) / max(0.2, var(--fs-least, 0)))' }}>—</Typography>
            )}
          </Box>
        </TableCell>
      )}

      {/* Uploader */}
      {!hiddenColumns.has('Uploader') && (
        <TableCell sx={{ ...bodyCellSx, maxWidth: 170, overflow: 'hidden' }}>
          {file.uploader ? (
            <UploaderMention uploader={file.uploader} size={16} />
          ) : (
            <Typography sx={{ fontSize: 11, color: 'rgb(var(--fs-text) / max(0.2, var(--fs-least, 0)))' }}>Unattributed</Typography>
          )}
        </TableCell>
      )}

      {/* Date */}
      {!hiddenColumns.has('Date') && (
        <TableCell sx={{ ...bodyCellSx }}>
          <Tooltip title={file.recorded_at ? `Recorded: ${formatTableDate(file.recorded_at)}` : ''} placement="top">
            <Typography sx={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.333, var(--fs-least, 0)))' }}>{formatTableDate(file.created_at)}</Typography>
          </Tooltip>
        </TableCell>
      )}
    </TableRow>
  )
})

export default function VideoFileManager({ setAlert }) {
  const theme = useTheme()
  const isMobile = useMediaQuery(theme.breakpoints.down('sm'))
  // Helper function to check if a folder is protected from deletion
  const isProtectedFolder = (folderName) => {
    const protectedFolders = ['uploads', 'public uploads']
    return protectedFolders.includes((folderName || '').toLowerCase())
  }

  const [files, setFiles] = useState([])
  const [folders, setFolders] = useState([])
  const [loading, setLoading] = useState(true)

  const [search, setSearch] = useState('')
  const [folderFilter, setFolderFilter] = useState('__all__')
  const [gameFilter, setGameFilter] = useState('__all__')
  // '__all__', '__none__' for unattributed, or a username.
  const [uploaderFilter, setUploaderFilter] = useState('__all__')
  const [chatOnlyFilter, setChatOnlyFilter] = useState(false)
  const [sortColumn, setSortColumn] = useState('date')
  const [sortDir, setSortDir] = useState('desc')

  const [selected, setSelected] = useState(new Set())
  const [selectedFolders, setSelectedFolders] = useState(new Set())
  const [collapsedFolders, setCollapsedFolders] = useState(new Set())
  const [hiddenColumns, setHiddenColumns] = useState(new Set())

  const toggleFolderCollapse = (folder) => {
    setCollapsedFolders((prev) => {
      const next = new Set(prev)
      next.has(folder) ? next.delete(folder) : next.add(folder)
      return next
    })
  }

  // Dialog / modal open states
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false)
  const [moveModalOpen, setMoveModalOpen] = useState(false)
  const [createFolderDialogOpen, setCreateFolderDialogOpen] = useState(false)
  const [removeTranscodesDialogOpen, setRemoveTranscodesDialogOpen] = useState(false)
  const [removeCropDialogOpen, setRemoveCropDialogOpen] = useState(false)
  const [renameDialogOpen, setRenameDialogOpen] = useState(false)
  const [orphanDialogOpen, setOrphanDialogOpen] = useState(false)
  const [setPasswordDialogOpen, setSetPasswordDialogOpen] = useState(false)
  const [uploaderDialogOpen, setUploaderDialogOpen] = useState(false)
  const [uploaderChoice, setUploaderChoice] = useState(null)
  const [removePasswordDialogOpen, setRemovePasswordDialogOpen] = useState(false)
  const [bulkPasswordInput, setBulkPasswordInput] = useState('')
  const [colVisAnchor, setColVisAnchor] = useState(null)

  // Orphan state
  const [orphans, setOrphans] = useState([])
  const [orphanLoading, setOrphanLoading] = useState(false)

  // Rename form state

  // Form state
  const [moveTargetFolder, setMoveTargetFolder] = useState(null)
  const [newFolderName, setNewFolderName] = useState('')
  const [actionLoading, setActionLoading] = useState(false)

  const fetchFiles = useCallback(async () => {
    setLoading(true)
    try {
      const { data } = await Api().get('/api/admin/files')
      setFiles(data.files || [])
      setFolders(data.folders || [])
      setCollapsedFolders((prev) => {
        if (prev.size > 0) return prev
        const allFolderKeys = new Set((data.files || []).map((f) => f.folder || ''))
        ;(data.folders || []).forEach((f) => allFolderKeys.add(f))
        return allFolderKeys
      })
    } catch (err) {
      console.error(err)
      setAlert({ open: true, message: err.response?.data || 'Failed to load files', type: 'error' })
    } finally {
      setLoading(false)
    }
  }, [setAlert])

  const restoredTick = useRestoredTick()
  useEffect(() => {
    fetchFiles()
  }, [fetchFiles, restoredTick])

  const uniqueGames = useMemo(() => {
    const games = [...new Set(files.map((f) => f.game).filter(Boolean))].sort()
    return games
  }, [files])

  // Derived from the files themselves rather than /api/admin/uploaders: the
  // filter should only offer accounts that actually have videos here, and the
  // count then cannot disagree with what the table is showing.
  const uniqueUploaders = useMemo(() => {
    const byUsername = new Map()
    for (const f of files) {
      if (f.uploader?.username && !byUsername.has(f.uploader.username)) {
        byUsername.set(f.uploader.username, f.uploader)
      }
    }
    return [...byUsername.values()].sort((a, b) => uploaderSortKey(a).localeCompare(uploaderSortKey(b)))
  }, [files])

  const unattributedCount = useMemo(() => files.filter((f) => !f.uploader).length, [files])

  const uploaderFilterOptions = useMemo(
    () => [
      { value: '__all__', label: 'All Uploaders' },
      ...(unattributedCount > 0 ? [{ value: '__none__', label: 'Unattributed' }] : []),
      ...uniqueUploaders.map((u) => ({ value: u.username, label: uploaderOptionLabel(u) })),
    ],
    [uniqueUploaders, unattributedCount],
  )

  const uploaderFilterValue = useMemo(
    () => uploaderFilterOptions.find((o) => o.value === uploaderFilter) || uploaderFilterOptions[0],
    [uploaderFilterOptions, uploaderFilter],
  )

  // One-click route into the job this column exists for: how much of the library
  // still has no owner, and a jump straight to it.
  const unattributedActive = uploaderFilter === '__none__'
  const unattributedChip =
    unattributedCount > 0 ? (
      <Tooltip title={unattributedActive ? 'Show every uploader again' : 'Show only videos with no uploader'}>
        <Chip
          size="small"
          icon={<PersonIcon sx={{ fontSize: 14, color: 'inherit !important' }} />}
          label={`${unattributedCount} unattributed`}
          onClick={() => setUploaderFilter(unattributedActive ? '__all__' : '__none__')}
          sx={{
            height: 28,
            fontSize: 12,
            cursor: 'pointer',
            bgcolor: unattributedActive ? 'rgb(var(--fs-accent) / 0.133)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
            color: unattributedActive ? 'rgb(var(--fs-link))' : 'rgb(var(--fs-text) / max(0.533, var(--fs-least, 0)))',
            border: '1px solid',
            borderColor: unattributedActive ? 'rgb(var(--fs-accent) / 0.4)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.118)',
            '&:hover': { bgcolor: unattributedActive ? 'rgb(var(--fs-accent) / 0.188)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.086)' },
          }}
        />
      </Tooltip>
    ) : null

  const chatOnlyCount = useMemo(() => files.filter((f) => f.chat_only).length, [files])
  const chatOnlyChip = (
    <ChatOnlyFilter count={chatOnlyCount} active={chatOnlyFilter} onToggle={() => setChatOnlyFilter((on) => !on)} />
  )
  const chatOnlySelected = useMemo(
    () => files.filter((f) => f.chat_only && selected.has(f.video_id)).map((f) => f.video_id),
    [files, selected],
  )

  const filteredFiles = useMemo(() => {
    let result = files

    if (chatOnlyFilter) {
      result = result.filter((f) => f.chat_only)
    }

    if (folderFilter !== '__all__') {
      result = result.filter((f) => f.folder === folderFilter)
    }

    if (gameFilter !== '__all__') {
      result = result.filter((f) => f.game === gameFilter)
    }

    if (uploaderFilter === '__none__') {
      result = result.filter((f) => !f.uploader)
    } else if (uploaderFilter !== '__all__') {
      result = result.filter((f) => f.uploader?.username === uploaderFilter)
    }

    if (search.trim()) {
      const q = search.trim().toLowerCase()
      result = result.filter(
        (f) =>
          (f.title || '').toLowerCase().includes(q) ||
          (f.filename || '').toLowerCase().includes(q) ||
          uploaderLabel(f.uploader).toLowerCase().includes(q) ||
          (f.uploader?.username || '').toLowerCase().includes(q),
      )
    }

    return sortFiles(result, sortColumn, sortDir)
  }, [files, folderFilter, gameFilter, uploaderFilter, chatOnlyFilter, search, sortColumn, sortDir])

  // Group files by folder — always include every known folder, even empty ones
  const groupedFiles = useMemo(() => {
    const filesByFolder = new Map()
    for (const f of filteredFiles) {
      const key = f.folder || ''
      if (!filesByFolder.has(key)) filesByFolder.set(key, [])
      filesByFolder.get(key).push(f)
    }

    if (folderFilter !== '__all__') {
      return [[folderFilter, filesByFolder.get(folderFilter) || []]]
    }

    // Include empty folders only when no filters are active (search/game/uploader filters would hide them anyway)
    const includeEmpty =
      !search.trim() && gameFilter === '__all__' && uploaderFilter === '__all__' && !chatOnlyFilter
    const allFolders = includeEmpty ? [...new Set([...folders, ...filesByFolder.keys()])] : [...filesByFolder.keys()]

    // Build [folder, files] pairs then sort folder groups by the "best" file
    // in each group according to the active sort, so that folder order reflects
    // the same sort the user applied (empty folders always go last alphabetically)
    const pairs = allFolders.map((f) => [f, filesByFolder.get(f) || []])
    pairs.sort(([aFolder, aFiles], [bFolder, bFiles]) => {
      if (aFiles.length === 0 && bFiles.length === 0) return aFolder.localeCompare(bFolder)
      if (aFiles.length === 0) return 1
      if (bFiles.length === 0) return -1
      // Each folder's files are already sorted; [0] is the "best" per sort dir
      const a = aFiles[0]
      const b = bFiles[0]
      const mul = sortDir === 'asc' ? 1 : -1
      switch (sortColumn) {
        case 'name': {
          const an = (a.title || a.filename || '').toLowerCase()
          const bn = (b.title || b.filename || '').toLowerCase()
          return mul * an.localeCompare(bn)
        }
        case 'size':
          return mul * ((a.size || 0) - (b.size || 0))
        case 'total_size':
          return mul * ((a.size || 0) + (a.derived_size || 0) - ((b.size || 0) + (b.derived_size || 0)))
        case 'duration':
          return mul * ((a.duration || 0) - (b.duration || 0))
        case 'uploader':
          return mul * uploaderSortKey(a.uploader).localeCompare(uploaderSortKey(b.uploader))
        case 'date':
          return mul * (new Date(a.created_at || 0) - new Date(b.created_at || 0))
        default:
          return aFolder.localeCompare(bFolder)
      }
    })
    return pairs
  }, [filteredFiles, folders, folderFilter, sortColumn, sortDir, search, gameFilter, uploaderFilter, chatOnlyFilter])

  const filteredIds = useMemo(() => new Set(filteredFiles.map((f) => f.video_id)), [filteredFiles])

  const allFilteredSelected = filteredFiles.length > 0 && filteredFiles.every((f) => selected.has(f.video_id))

  const someFilteredSelected = filteredFiles.some((f) => selected.has(f.video_id)) && !allFilteredSelected

  const toggleSelectAll = () => {
    if (allFilteredSelected) {
      setSelected((prev) => {
        const next = new Set(prev)
        filteredIds.forEach((id) => next.delete(id))
        return next
      })
    } else {
      setSelected((prev) => {
        const next = new Set(prev)
        filteredIds.forEach((id) => next.add(id))
        return next
      })
    }
  }

  const toggleSelect = useCallback((id) => {
    setSelected((prev) => {
      const next = new Set(prev)
      next.has(id) ? next.delete(id) : next.add(id)
      return next
    })
  }, [])

  const toggleSelectFolder = useCallback((folderName) => {
    setSelectedFolders((prev) => {
      const next = new Set(prev)
      next.has(folderName) ? next.delete(folderName) : next.add(folderName)
      return next
    })
  }, [])

  const selectedCount = selected.size + selectedFolders.size

  const onlyEmptyFoldersSelected = useMemo(
    () =>
      selected.size === 0 &&
      selectedFolders.size > 0 &&
      [...selectedFolders].every((f) => {
        const pair = groupedFiles.find(([folder]) => folder === f)
        return !pair || pair[1].length === 0
      }),
    [selected, selectedFolders, groupedFiles],
  )

  const handleSort = (column) => {
    if (sortColumn === column) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortColumn(column)
      setSortDir('desc')
    }
  }

  const selectedFiles = useMemo(() => files.filter((f) => selected.has(f.video_id)), [files, selected])

  const uniqueCurrentFolders = useMemo(
    () => new Set(selectedFiles.map((f) => f.folder).filter(Boolean)),
    [selectedFiles],
  )

  const moveFolderOptions = useMemo(() => {
    let opts = folders
    if (uniqueCurrentFolders.size === 1) {
      const cur = [...uniqueCurrentFolders][0]
      opts = folders.filter((f) => f !== cur)
    }
    return opts.map((f) => ({ value: f, label: `/videos/${f}/` }))
  }, [folders, uniqueCurrentFolders])

  const runBulkAction = useCallback(
    async (endpoint, body, successMsg) => {
      setActionLoading(true)
      try {
        const { data } = await Api().post(endpoint, body)
        const updatedCount = data.updated_videos ?? (data.updated ?? data.moved ?? data.deleted ?? []).length
        const errorCount = (data.errors ?? []).length
        if (errorCount > 0) {
          setAlert({
            open: true,
            message: `${successMsg}: ${updatedCount} succeeded, ${errorCount} error${errorCount !== 1 ? 's' : ''}`,
            type: 'warning',
          })
        } else {
          setAlert({ open: true, message: `${successMsg} (${updatedCount})`, type: 'success' })
        }
        setSelected(new Set())
        await fetchFiles()
        return true
      } catch (err) {
        console.error(err)
        setAlert({ open: true, message: err.response?.data || 'Action failed', type: 'error' })
        return false
      } finally {
        setActionLoading(false)
      }
    },
    [fetchFiles, setAlert],
  )

  // Files go to the trash without a question, as Undo brings them back, unless they were
  // shared in Hearth. Empty folders
  // are deleted for good, so a selection with one in it asks.
  const selectedMedia = () =>
    files
      .filter((f) => selected.has(f.video_id))
      .map((f) => ({ type: 'video', id: f.video_id, title: f.title || f.filename, chatOnly: f.chat_only }))

  const handleDeleteClick = async () => {
    if (selectedFolders.size > 0) {
      setDeleteDialogOpen(true)
      return
    }
    const gone = await deleteMedia(selectedMedia())
    if (gone.length === 0) return
    setSelected(new Set())
    fetchFiles()
  }

  const handleDelete = async () => {
    setActionLoading(true)
    try {
      const errors = []
      let deletedFiles = 0
      let deletedFolders = 0

      if (selected.size > 0) {
        const { data } = await Api().post('/api/admin/files/bulk-delete', { video_ids: [...selected] })
        deletedFiles = (data.deleted ?? []).length
        errors.push(...(data.errors ?? []))
      }

      if (selectedFolders.size > 0) {
        const { data } = await Api().post('/api/admin/folders/delete', { folders: [...selectedFolders] })
        deletedFolders = (data.deleted ?? []).length
        errors.push(...(data.errors ?? []))
      }

      const parts = []
      const trashed = trashDays() !== 0
      if (deletedFiles > 0) parts.push(`${deletedFiles} file${deletedFiles !== 1 ? 's' : ''}`)
      if (deletedFolders > 0) parts.push(`${deletedFolders} folder${deletedFolders !== 1 ? 's' : ''}`)
      const successMsg = parts.length > 0 ? `Deleted ${parts.join(' and ')}${deletedFiles > 0 && trashed ? `. The ${deletedFiles === 1 ? 'file is' : 'files are'} in the trash.` : ''}` : ''

      if (errors.length > 0) {
        const errorMsgs = [...new Set(errors.map((e) => e.error || 'Unknown error'))]
        const errorDetail = errorMsgs.join('; ')
        const message = successMsg ? `${successMsg} — ${errorDetail}` : errorDetail
        setAlert({ open: true, message, type: 'warning' })
      } else {
        setAlert({ open: true, message: successMsg || 'Nothing deleted', type: 'success' })
      }

      setSelected(new Set())
      setSelectedFolders(new Set())
      setDeleteDialogOpen(false)
      await fetchFiles()
    } catch (err) {
      console.error(err)
      setAlert({ open: true, message: err.response?.data || 'Delete failed', type: 'error' })
    } finally {
      setActionLoading(false)
    }
  }

  const handleMove = async () => {
    if (!moveTargetFolder) return
    setActionLoading(true)
    try {
      const { data } = await Api().post('/api/admin/files/bulk-move', {
        video_ids: [...selected],
        folder: moveTargetFolder.value,
      })
      const movedCount = (data.moved ?? []).length
      const errorCount = (data.errors ?? []).length
      if (errorCount > 0) {
        setAlert({
          open: true,
          message: `Moved ${movedCount}, ${errorCount} error${errorCount !== 1 ? 's' : ''}`,
          type: 'warning',
        })
      } else {
        setAlert({
          open: true,
          message: `Moved ${movedCount} file${movedCount !== 1 ? 's' : ''} to "${moveTargetFolder.value}"`,
          type: 'success',
        })
      }
      setSelected(new Set())
      setMoveModalOpen(false)
      setMoveTargetFolder(null)
      await fetchFiles()
    } catch (err) {
      setAlert({ open: true, message: err.response?.data || 'Move failed', type: 'error' })
    } finally {
      setActionLoading(false)
    }
  }

  const handleRemoveTranscodes = async () => {
    const ok = await runBulkAction(
      '/api/admin/files/bulk-remove-transcodes',
      { video_ids: [...selected] },
      'Removed transcodes',
    )
    if (ok) setRemoveTranscodesDialogOpen(false)
  }

  const handleRemoveCrop = async () => {
    const ok = await runBulkAction('/api/admin/files/bulk-remove-crop', { video_ids: [...selected] }, 'Removed crop')
    if (ok) setRemoveCropDialogOpen(false)
  }

  const handleSetUploader = async () => {
    const ok = await runBulkAction(
      '/api/admin/files/bulk-set-uploader',
      { video_ids: [...selected], username: uploaderChoice },
      uploaderChoice ? `Attributed to ${uploaderChoice}` : 'Uploader cleared',
    )
    if (ok) setUploaderDialogOpen(false)
  }

  const handlePutInLibrary = async () => {
    const ok = await runBulkAction(
      '/api/admin/files/bulk-set-chat-only',
      { video_ids: chatOnlySelected, chat_only: false },
      'Added to the library',
    )
    if (ok) setChatOnlyFilter(false)
  }

  const handleSetPrivacy = async (isPrivate) => {
    await runBulkAction(
      '/api/admin/files/bulk-set-privacy',
      { video_ids: [...selected], private: isPrivate },
      isPrivate ? 'Set to private' : 'Set to public',
    )
  }

  const handleBulkSetPassword = async () => {
    const ok = await runBulkAction(
      '/api/admin/files/bulk-set-password',
      { video_ids: [...selected], password: bulkPasswordInput.trim() },
      'Password set',
    )
    if (ok) {
      setSetPasswordDialogOpen(false)
      setBulkPasswordInput('')
    }
  }

  const handleBulkRemovePassword = async () => {
    const ok = await runBulkAction(
      '/api/admin/files/bulk-remove-password',
      { video_ids: [...selected] },
      'Password removed',
    )
    if (ok) setRemovePasswordDialogOpen(false)
  }

  const handleCreateFolder = async () => {
    const name = newFolderName.trim()
    if (!name) return
    setActionLoading(true)
    try {
      await Api().post('/api/admin/folders/create', { name })
      setAlert({ open: true, message: `Folder "${name}" created`, type: 'success' })
      setNewFolderName('')
      setCreateFolderDialogOpen(false)
      await fetchFiles()
    } catch (err) {
      setAlert({ open: true, message: err.response?.data || 'Failed to create folder', type: 'error' })
    } finally {
      setActionLoading(false)
    }
  }

  const handleBulkRename = async (rename) => {
    const renames = selectedFiles.map((f) => ({ video_id: f.video_id, title: rename(f.title || f.filename || '') }))
    const ok = await runBulkAction('/api/admin/files/bulk-rename', { renames }, 'Renamed files')
    if (ok) setRenameDialogOpen(false)
  }

  const handleCheckOrphans = async () => {
    setOrphanLoading(true)
    try {
      const { data } = await Api().get('/api/admin/files/orphaned-derived')
      const found = data.orphans || []
      if (found.length === 0) {
        setAlert({ open: true, message: 'No orphaned derived folders found', type: 'info' })
      } else {
        setOrphans(found)
        setOrphanDialogOpen(true)
      }
    } catch (err) {
      setAlert({ open: true, message: err.response?.data || 'Failed to check orphans', type: 'error' })
    } finally {
      setOrphanLoading(false)
    }
  }

  const handleCleanupOrphans = async () => {
    setOrphanLoading(true)
    try {
      const { data } = await Api().post('/api/admin/files/cleanup-orphaned-derived')
      const deletedCount = (data.deleted || []).length
      const errorCount = (data.errors || []).length
      if (errorCount > 0) {
        setAlert({
          open: true,
          message: `Cleaned ${deletedCount} orphan${deletedCount !== 1 ? 's' : ''}, ${errorCount} error${errorCount !== 1 ? 's' : ''}`,
          type: 'warning',
        })
      } else {
        setAlert({
          open: true,
          message: `Cleaned up ${deletedCount} orphaned derived folder${deletedCount !== 1 ? 's' : ''}`,
          type: 'success',
        })
      }
      setOrphanDialogOpen(false)
      await fetchFiles()
    } catch (err) {
      setAlert({ open: true, message: err.response?.data || 'Cleanup failed', type: 'error' })
    } finally {
      setOrphanLoading(false)
    }
  }

  const toggleColumnVisibility = (colLabel) => {
    setHiddenColumns((prev) => {
      const next = new Set(prev)
      next.has(colLabel) ? next.delete(colLabel) : next.add(colLabel)
      return next
    })
  }

  if (loading && files.length === 0) {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', py: 8 }}>
        <CircularProgress size={36} />
      </Box>
    )
  }

  // Base columns: checkbox + privacy spacer + name + size, plus whichever toggleable columns are visible.
  // Derived from TOGGLEABLE_COLUMNS so a new column cannot leave the folder rows one cell short.
  const visibleDataCols = TOGGLEABLE_COLUMNS.filter((c) => !hiddenColumns.has(c))
  const COL_SPAN = 4 + visibleDataCols.length

  const orphanTotalSize = orphans.reduce((sum, o) => sum + (o.size || 0), 0)

  return (
    <Box>
      {/* ── Selected actions row (only when items are selected) ── */}
      {selectedCount > 0 && (
        <Box
          sx={{
            mb: 1,
            px: 2,
            py: 1.25,
            borderRadius: '8px',
            bgcolor: 'rgb(var(--fs-raised-hover))',
            border: '1px solid rgb(var(--fs-accent) / 0.2)',
          }}
        >
          {!onlyEmptyFoldersSelected && (
            <Typography variant="body2" sx={{ color: 'rgb(var(--fs-text) / 0.8)', whiteSpace: 'nowrap', mb: isMobile ? 1 : 0 }}>
              {selectedCount} selected
            </Typography>
          )}

          {isMobile ? (
            /* Mobile: icon-only buttons in a compact wrap row */
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
              <Tooltip title="Move to folder">
                <span>
                  <IconButton
                    size="small"
                    disabled={onlyEmptyFoldersSelected}
                    onClick={() => {
                      setMoveTargetFolder(null)
                      setMoveModalOpen(true)
                    }}
                    sx={{
                      border: '1px solid rgb(var(--fs-accent) / 0.267)',
                      borderRadius: 1,
                      color: 'rgb(var(--fs-sky))',
                      '&:hover': { bgcolor: 'rgb(var(--fs-accent) / 0.071)' },
                    }}
                  >
                    <DriveFileMoveIcon sx={{ fontSize: 20 }} />
                  </IconButton>
                </span>
              </Tooltip>
              <Tooltip title="Set uploader">
                <span>
                  <IconButton
                    size="small"
                    disabled={onlyEmptyFoldersSelected}
                    onClick={() => {
                      setUploaderChoice(null)
                      setUploaderDialogOpen(true)
                    }}
                    sx={{
                      border: '1px solid rgb(var(--fs-accent) / 0.267)',
                      borderRadius: 1,
                      color: 'rgb(var(--fs-sky))',
                      '&:hover': { bgcolor: 'rgb(var(--fs-accent) / 0.071)' },
                    }}
                  >
                    <PersonIcon sx={{ fontSize: 20 }} />
                  </IconButton>
                </span>
              </Tooltip>
              <Tooltip title="Rename">
                <span>
                  <IconButton
                    size="small"
                    disabled={onlyEmptyFoldersSelected}
                    onClick={() => setRenameDialogOpen(true)}
                    sx={{
                      border: '1px solid rgb(var(--fs-accent) / 0.267)',
                      borderRadius: 1,
                      color: 'rgb(var(--fs-sky))',
                      '&:hover': { bgcolor: 'rgb(var(--fs-accent) / 0.071)' },
                    }}
                  >
                    <DriveFileRenameOutlineIcon sx={{ fontSize: 20 }} />
                  </IconButton>
                </span>
              </Tooltip>
              <Tooltip title="Set password">
                <span>
                  <IconButton
                    size="small"
                    onClick={() => setSetPasswordDialogOpen(true)}
                    disabled={onlyEmptyFoldersSelected || actionLoading}
                    sx={{
                      border: '1px solid rgb(var(--fs-accent) / 0.267)',
                      borderRadius: 1,
                      color: 'rgb(var(--fs-sky))',
                      '&:hover': { bgcolor: 'rgb(var(--fs-accent) / 0.071)' },
                    }}
                  >
                    <LockIcon sx={{ fontSize: 20 }} />
                  </IconButton>
                </span>
              </Tooltip>
              <Tooltip title="Remove password">
                <span>
                  <IconButton
                    size="small"
                    onClick={() => setRemovePasswordDialogOpen(true)}
                    disabled={onlyEmptyFoldersSelected || actionLoading}
                    sx={{
                      border: '1px solid rgb(var(--fs-accent) / 0.267)',
                      borderRadius: 1,
                      color: 'rgb(var(--fs-sky))',
                      '&:hover': { bgcolor: 'rgb(var(--fs-accent) / 0.071)' },
                    }}
                  >
                    <LockOpenIcon sx={{ fontSize: 20 }} />
                  </IconButton>
                </span>
              </Tooltip>
              <Tooltip title="Remove transcodes">
                <span>
                  <IconButton
                    size="small"
                    disabled={onlyEmptyFoldersSelected}
                    onClick={() => setRemoveTranscodesDialogOpen(true)}
                    sx={{
                      border: '1px solid #FF990044',
                      borderRadius: 1,
                      color: 'var(--fs-warn, #FFBB66)',
                      '&:hover': { bgcolor: '#FF990012' },
                    }}
                  >
                    <VideoSettingsIcon sx={{ fontSize: 20 }} />
                  </IconButton>
                </span>
              </Tooltip>
              <Tooltip title="Remove crop">
                <span>
                  <IconButton
                    size="small"
                    disabled={onlyEmptyFoldersSelected}
                    onClick={() => setRemoveCropDialogOpen(true)}
                    sx={{
                      border: '1px solid #FF990044',
                      borderRadius: 1,
                      color: 'var(--fs-warn, #FFBB66)',
                      '&:hover': { bgcolor: '#FF990012' },
                    }}
                  >
                    <ContentCutIcon sx={{ fontSize: 20 }} />
                  </IconButton>
                </span>
              </Tooltip>
              <Tooltip title="Set public">
                <span>
                  <IconButton
                    size="small"
                    onClick={() => handleSetPrivacy(false)}
                    disabled={onlyEmptyFoldersSelected || actionLoading}
                    sx={{
                      border: '1px solid #1DB95444',
                      borderRadius: 1,
                      color: 'var(--fs-good, #1DB954)',
                      '&:hover': { bgcolor: '#1DB95412' },
                    }}
                  >
                    <LockOpenIcon sx={{ fontSize: 20 }} />
                  </IconButton>
                </span>
              </Tooltip>
              <Tooltip title="Set private">
                <span>
                  <IconButton
                    size="small"
                    onClick={() => handleSetPrivacy(true)}
                    disabled={onlyEmptyFoldersSelected || actionLoading}
                    sx={{
                      border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
                      borderRadius: 1,
                      color: 'rgb(var(--fs-text) / 0.8)',
                      '&:hover': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)' },
                    }}
                  >
                    <LockIcon sx={{ fontSize: 20 }} />
                  </IconButton>
                </span>
              </Tooltip>
              {chatOnlySelected.length > 0 && (
                <PutInLibrary small onClick={handlePutInLibrary} disabled={actionLoading} />
              )}
              <Tooltip title="Delete selected">
                <IconButton
                  size="small"
                  onClick={handleDeleteClick}
                  sx={{
                    border: '1px solid #f4433644',
                    borderRadius: 1,
                    color: '#f44336',
                    '&:hover': { bgcolor: '#f4433612' },
                  }}
                >
                  <DeleteIcon sx={{ fontSize: 20 }} />
                </IconButton>
              </Tooltip>
            </Box>
          ) : (
            /* Desktop: labelled buttons with dividers */
            <Box sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: '8px', mt: 0.5 }}>
              {/* Group 1: Organize */}
              <Box sx={{ display: 'flex', gap: '12px' }}>
                <Tooltip title="Move selected to another folder">
                  <span>
                    <Button
                      size="small"
                      variant="outlined"
                      disabled={onlyEmptyFoldersSelected}
                      startIcon={<DriveFileMoveIcon />}
                      onClick={() => {
                        setMoveTargetFolder(null)
                        setMoveModalOpen(true)
                      }}
                      sx={{
                        textTransform: 'none',
                        borderColor: 'rgb(var(--fs-accent) / 0.267)',
                        color: 'rgb(var(--fs-sky))',
                        '&:hover': { borderColor: 'rgb(var(--fs-accent) / 0.6)', bgcolor: 'rgb(var(--fs-accent) / 0.071)' },
                      }}
                    >
                      Move
                    </Button>
                  </span>
                </Tooltip>
                <Tooltip title="Attribute selected files to a user">
                  <span>
                    <Button
                      size="small"
                      variant="outlined"
                      disabled={onlyEmptyFoldersSelected}
                      startIcon={<PersonIcon />}
                      onClick={() => {
                        setUploaderChoice(null)
                        setUploaderDialogOpen(true)
                      }}
                      sx={{
                        textTransform: 'none',
                        borderColor: 'rgb(var(--fs-accent) / 0.267)',
                        color: 'rgb(var(--fs-sky))',
                        '&:hover': { borderColor: 'rgb(var(--fs-accent) / 0.6)', bgcolor: 'rgb(var(--fs-accent) / 0.071)' },
                      }}
                    >
                      Uploader
                    </Button>
                  </span>
                </Tooltip>
                <Tooltip title="Rename selected files">
                  <span>
                    <Button
                      size="small"
                      variant="outlined"
                      disabled={onlyEmptyFoldersSelected}
                      startIcon={<DriveFileRenameOutlineIcon />}
                      onClick={() => setRenameDialogOpen(true)}
                      sx={{
                        textTransform: 'none',
                        borderColor: 'rgb(var(--fs-accent) / 0.267)',
                        color: 'rgb(var(--fs-sky))',
                        '&:hover': { borderColor: 'rgb(var(--fs-accent) / 0.6)', bgcolor: 'rgb(var(--fs-accent) / 0.071)' },
                      }}
                    >
                      Rename
                    </Button>
                  </span>
                </Tooltip>
                <Tooltip title="Set password on selected files">
                  <span>
                    <IconButton
                      size="small"
                      onClick={() => setSetPasswordDialogOpen(true)}
                      disabled={onlyEmptyFoldersSelected || actionLoading}
                      sx={{
                        border: '1px solid rgb(var(--fs-accent) / 0.267)',
                        borderRadius: 1,
                        color: 'rgb(var(--fs-sky))',
                        '&:hover': { bgcolor: 'rgb(var(--fs-accent) / 0.071)' },
                      }}
                    >
                      <LockIcon sx={{ fontSize: 20 }} />
                    </IconButton>
                  </span>
                </Tooltip>
                <Tooltip title="Remove password from selected files">
                  <span>
                    <IconButton
                      size="small"
                      onClick={() => setRemovePasswordDialogOpen(true)}
                      disabled={onlyEmptyFoldersSelected || actionLoading}
                      sx={{
                        border: '1px solid rgb(var(--fs-accent) / 0.267)',
                        borderRadius: 1,
                        color: 'rgb(var(--fs-sky))',
                        '&:hover': { bgcolor: 'rgb(var(--fs-accent) / 0.071)' },
                      }}
                    >
                      <LockOpenIcon sx={{ fontSize: 20 }} />
                    </IconButton>
                  </span>
                </Tooltip>
              </Box>

              <Box sx={{ width: '1px', height: '24px', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.133)', flexShrink: 0 }} />

              {/* Group 2: Cleanup */}
              <Box sx={{ display: 'flex', gap: '12px' }}>
                <Tooltip title="Remove transcoded versions (480p / 720p / 1080p)">
                  <span>
                    <Button
                      size="small"
                      variant="outlined"
                      disabled={onlyEmptyFoldersSelected}
                      startIcon={<VideoSettingsIcon />}
                      onClick={() => setRemoveTranscodesDialogOpen(true)}
                      sx={{
                        textTransform: 'none',
                        borderColor: '#FF990044',
                        color: 'var(--fs-warn, #FFBB66)',
                        '&:hover': { borderColor: '#FF990099', bgcolor: '#FF990012' },
                      }}
                    >
                      Remove Transcodes
                    </Button>
                  </span>
                </Tooltip>
                <Tooltip title="Remove crop settings from selected files">
                  <span>
                    <Button
                      size="small"
                      variant="outlined"
                      disabled={onlyEmptyFoldersSelected}
                      startIcon={<ContentCutIcon />}
                      onClick={() => setRemoveCropDialogOpen(true)}
                      sx={{
                        textTransform: 'none',
                        borderColor: '#FF990044',
                        color: 'var(--fs-warn, #FFBB66)',
                        '&:hover': { borderColor: '#FF990099', bgcolor: '#FF990012' },
                      }}
                    >
                      Remove Crop
                    </Button>
                  </span>
                </Tooltip>
              </Box>

              <Box sx={{ width: '1px', height: '24px', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.133)', flexShrink: 0 }} />

              {/* Group 3: Privacy */}
              <Box sx={{ display: 'flex', gap: '12px' }}>
                <Tooltip title="Make selected files public">
                  <span>
                    <Button
                      size="small"
                      variant="outlined"
                      startIcon={<LockOpenIcon />}
                      onClick={() => handleSetPrivacy(false)}
                      disabled={onlyEmptyFoldersSelected || actionLoading}
                      sx={{
                        textTransform: 'none',
                        borderColor: '#1DB95444',
                        color: 'var(--fs-good, #1DB954)',
                        '&:hover': { borderColor: '#1DB954', bgcolor: '#1DB95412' },
                      }}
                    >
                      Set Public
                    </Button>
                  </span>
                </Tooltip>
                <Tooltip title="Make selected files private">
                  <span>
                    <Button
                      size="small"
                      variant="outlined"
                      startIcon={<LockIcon />}
                      onClick={() => handleSetPrivacy(true)}
                      disabled={onlyEmptyFoldersSelected || actionLoading}
                      sx={{
                        textTransform: 'none',
                        borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
                        color: 'rgb(var(--fs-text) / 0.8)',
                        '&:hover': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)' },
                      }}
                    >
                      Set Private
                    </Button>
                  </span>
                </Tooltip>
                {chatOnlySelected.length > 0 && (
                  <PutInLibrary onClick={handlePutInLibrary} disabled={actionLoading} />
                )}
              </Box>

              <Box sx={{ width: '1px', height: '24px', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.133)', flexShrink: 0 }} />

              {/* Group 4: Destructive */}
              <Tooltip title="Delete selected files">
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={<DeleteIcon />}
                  onClick={handleDeleteClick}
                  sx={{
                    textTransform: 'none',
                    borderColor: '#f4433644',
                    color: '#f44336',
                    '&:hover': { borderColor: '#f44336', bgcolor: '#f4433612' },
                  }}
                >
                  Delete
                </Button>
              </Tooltip>
            </Box>
          )}
        </Box>
      )}

      {/* ── Search / folder filter / game filter / utility buttons ── */}
      {isMobile ? (
        <Box sx={{ mb: 1.5, display: 'flex', flexDirection: 'column', gap: 1 }}>
          {/* Row 1: search full width */}
          <TextField
            size="small"
            placeholder="Search by name, title or uploader…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            fullWidth
            InputProps={{
              startAdornment: (
                <InputAdornment position="start">
                  <SearchIcon sx={{ color: 'rgb(var(--fs-text) / max(0.333, var(--fs-least, 0)))', fontSize: 18 }} />
                </InputAdornment>
              ),
            }}
            sx={{ ...inputSx, '& .MuiInputBase-input::placeholder': { color: 'rgb(var(--fs-text) / max(0.333, var(--fs-least, 0)))' } }}
          />
          {/* Row 2: filters */}
          <Box sx={{ display: 'flex', gap: 1 }}>
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Select
                options={[
                  { value: '__all__', label: 'All Folders' },
                  ...folders.sort((a, b) => a.localeCompare(b)).map((f) => ({ value: f, label: f })),
                ]}
                value={
                  folderFilter === '__all__'
                    ? { value: '__all__', label: 'All Folders' }
                    : { value: folderFilter, label: folderFilter }
                }
                onChange={(opt) => setFolderFilter(opt.value)}
                styles={selectFolderTheme}
                isSearchable={false}
                components={{ SingleValue: MarqueeSingleValue, Option: MarqueeOption }}
              />
            </Box>
            {uniqueGames.length > 0 && (
              <Box sx={{ flex: 1, minWidth: 0 }}>
                <Select
                  options={[
                    { value: '__all__', label: 'All Games' },
                    ...uniqueGames.map((g) => ({ value: g, label: g })),
                  ]}
                  value={
                    gameFilter === '__all__'
                      ? { value: '__all__', label: 'All Games' }
                      : { value: gameFilter, label: gameFilter }
                  }
                  onChange={(opt) => setGameFilter(opt.value)}
                  styles={selectFolderTheme}
                  isSearchable={false}
                />
              </Box>
            )}
            {uniqueUploaders.length > 0 && (
              <Box sx={{ flex: 1, minWidth: 0 }}>
                <Select
                  options={uploaderFilterOptions}
                  value={uploaderFilterValue}
                  onChange={(opt) => setUploaderFilter(opt.value)}
                  styles={selectFolderTheme}
                  isSearchable={false}
                  components={{ SingleValue: MarqueeSingleValue, Option: MarqueeOption }}
                />
              </Box>
            )}
          </Box>
          {(unattributedChip || chatOnlyCount > 0 || chatOnlyFilter) && (
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
              {unattributedChip}
              {chatOnlyChip}
            </Box>
          )}
          {/* Row 3: utility buttons */}
          <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', maxWidth: '100%' }}>
            <Tooltip title="Create a new empty folder in /videos">
              <OutlinedIconButton
                icon={<CreateNewFolderIcon sx={{ fontSize: 18 }} />}
                onClick={() => {
                  setNewFolderName('')
                  setCreateFolderDialogOpen(true)
                }}
              >
                Create Folder
              </OutlinedIconButton>
            </Tooltip>
            <Tooltip title="Toggle column visibility">
              <IconButton
                onClick={(e) => setColVisAnchor(e.currentTarget)}
                sx={{
                  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
                  borderRadius: 1,
                  color: 'rgb(var(--fs-text) / 0.8)',
                  '&:hover': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)' },
                }}
              >
                <TuneIcon sx={{ fontSize: 20 }} />
              </IconButton>
            </Tooltip>
            <Tooltip title="Clean up orphaned derived folders">
              <IconButton
                onClick={handleCheckOrphans}
                disabled={orphanLoading}
                sx={{
                  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
                  borderRadius: 1,
                  color: 'rgb(var(--fs-text) / 0.8)',
                  '&:hover': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)' },
                }}
              >
                {orphanLoading ? (
                  <CircularProgress size={20} color="inherit" />
                ) : (
                  <DeleteSweepIcon sx={{ fontSize: 20 }} />
                )}
              </IconButton>
            </Tooltip>
            <Tooltip title="Refresh file list">
              <IconButton
                onClick={fetchFiles}
                disabled={loading}
                sx={{
                  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
                  borderRadius: 1,
                  color: 'rgb(var(--fs-text) / 0.8)',
                  '&:hover': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)' },
                }}
              >
                <RefreshIcon sx={{ fontSize: 20 }} />
              </IconButton>
            </Tooltip>
          </Box>
        </Box>
      ) : (
        <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1.5, flexWrap: 'wrap', gap: 1 }}>
          <TextField
            size="small"
            placeholder="Search by name, title or uploader…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            InputProps={{
              startAdornment: (
                <InputAdornment position="start">
                  <SearchIcon sx={{ color: 'rgb(var(--fs-text) / max(0.333, var(--fs-least, 0)))', fontSize: 18 }} />
                </InputAdornment>
              ),
            }}
            sx={{
              ...inputSx,
              flex: 1,
              minWidth: 140,
              height: 38,
              '& .MuiInputBase-input::placeholder': { color: 'rgb(var(--fs-text) / max(0.333, var(--fs-least, 0)))' },
            }}
          />

          <Box sx={{ minWidth: 160 }}>
            <Select
              options={[
                { value: '__all__', label: 'All Folders' },
                ...folders.sort((a, b) => a.localeCompare(b)).map((f) => ({ value: f, label: f })),
              ]}
              value={
                folderFilter === '__all__'
                  ? { value: '__all__', label: 'All Folders' }
                  : { value: folderFilter, label: folderFilter }
              }
              onChange={(opt) => setFolderFilter(opt.value)}
              styles={selectFolderTheme}
              isSearchable={false}
              components={{ SingleValue: MarqueeSingleValue, Option: MarqueeOption }}
            />
          </Box>

          {uniqueGames.length > 0 && (
            <Box sx={{ minWidth: 160 }}>
              <Select
                options={[
                  { value: '__all__', label: 'All Games' },
                  ...uniqueGames.map((g) => ({ value: g, label: g })),
                ]}
                value={
                  gameFilter === '__all__'
                    ? { value: '__all__', label: 'All Games' }
                    : { value: gameFilter, label: gameFilter }
                }
                onChange={(opt) => setGameFilter(opt.value)}
                styles={selectFolderTheme}
                isSearchable={false}
              />
            </Box>
          )}

          {uniqueUploaders.length > 0 && (
            <Box sx={{ minWidth: 175 }}>
              <Select
                options={uploaderFilterOptions}
                value={uploaderFilterValue}
                onChange={(opt) => setUploaderFilter(opt.value)}
                styles={selectFolderTheme}
                isSearchable={false}
                components={{ SingleValue: MarqueeSingleValue, Option: MarqueeOption }}
              />
            </Box>
          )}

          {unattributedChip}
          {chatOnlyChip}

          <Tooltip title="Create a new empty folder in /videos">
            <OutlinedIconButton
              icon={<CreateNewFolderIcon sx={{ fontSize: 18 }} />}
              onClick={() => {
                setNewFolderName('')
                setCreateFolderDialogOpen(true)
              }}
            >
              Create Folder
            </OutlinedIconButton>
          </Tooltip>

          <Tooltip title="Toggle column visibility">
            <IconButton
              onClick={(e) => setColVisAnchor(e.currentTarget)}
              sx={{
                border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
                borderRadius: 1,
                color: 'rgb(var(--fs-text) / 0.8)',
                '&:hover': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)' },
              }}
            >
              <TuneIcon sx={{ fontSize: 20 }} />
            </IconButton>
          </Tooltip>

          <Tooltip title="Clean up orphaned derived folders">
            <IconButton
              onClick={handleCheckOrphans}
              disabled={orphanLoading}
              sx={{
                border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
                borderRadius: 1,
                color: 'rgb(var(--fs-text) / 0.8)',
                '&:hover': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)' },
              }}
            >
              {orphanLoading ? (
                <CircularProgress size={20} color="inherit" />
              ) : (
                <DeleteSweepIcon sx={{ fontSize: 20 }} />
              )}
            </IconButton>
          </Tooltip>

          <Tooltip title="Refresh file list">
            <IconButton
              onClick={fetchFiles}
              disabled={loading}
              sx={{
                border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
                borderRadius: 1,
                color: 'rgb(var(--fs-text) / 0.8)',
                '&:hover': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)' },
              }}
            >
              <RefreshIcon sx={{ fontSize: 20 }} />
            </IconButton>
          </Tooltip>
        </Stack>
      )}

      {/* ── Column visibility popover ── */}
      <Popover
        open={Boolean(colVisAnchor)}
        anchorEl={colVisAnchor}
        onClose={() => setColVisAnchor(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }}
        slotProps={{ paper: { sx: { bgcolor: 'rgb(var(--fs-inset))', border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.094)', p: 1.5, minWidth: 180 } } }}
      >
        <Typography
          sx={{
            fontSize: 11,
            fontWeight: 700,
            color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))',
            mb: 1,
            letterSpacing: '0.06em',
            textTransform: 'uppercase',
          }}
        >
          Columns
        </Typography>
        {TOGGLEABLE_COLUMNS.map((col) => (
          <Box
            key={col}
            sx={{ display: 'flex', alignItems: 'center', cursor: 'pointer', py: 0.25 }}
            onClick={() => toggleColumnVisibility(col)}
          >
            <Checkbox
              size="small"
              checked={!hiddenColumns.has(col)}
              sx={{ color: 'rgb(var(--fs-text) / max(0.267, var(--fs-least, 0)))', '&.Mui-checked': { color: 'rgb(var(--fs-accent))' }, p: 0.5 }}
            />
            <Typography sx={{ fontSize: 13, color: 'rgb(var(--fs-text) / 0.8)', ml: 0.5 }}>{col}</Typography>
          </Box>
        ))}
      </Popover>

      {/* ── File table ── */}
      <TableContainer
        sx={{
          borderRadius: '8px',
          border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
          bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.02)',
          maxHeight: isMobile ? 'calc(100vh - 340px)' : 'calc(100vh - 280px)',
          overflow: 'auto',
        }}
      >
        <Table size="small" stickyHeader>
          <TableHead>
            <TableRow>
              <TableCell padding="checkbox" sx={{ ...headCellSx, width: 40 }}>
                <Checkbox
                  size="small"
                  indeterminate={someFilteredSelected}
                  checked={allFilteredSelected}
                  onChange={toggleSelectAll}
                  sx={{ color: 'rgb(var(--fs-text) / max(0.267, var(--fs-least, 0)))', '&.Mui-checked, &.MuiCheckbox-indeterminate': { color: 'rgb(var(--fs-accent))' } }}
                />
              </TableCell>
              <TableCell padding="checkbox" sx={{ ...headCellSx, width: 32 }} />
              {[
                {
                  col: 'name',
                  label: 'Name',
                  sx: { maxWidth: 300, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' },
                },
                { col: 'size', label: 'Size', sx: { width: 110, minWidth: 110, whiteSpace: 'nowrap' } },
                !hiddenColumns.has('Total Size') && {
                  col: 'total_size',
                  label: 'Total Size',
                  sx: { width: 110, minWidth: 110, whiteSpace: 'nowrap' },
                },
                !hiddenColumns.has('Duration') && {
                  col: 'duration',
                  label: 'Duration',
                  sx: { width: 85, whiteSpace: 'nowrap' },
                },
                !hiddenColumns.has('Resolution') && {
                  col: null,
                  label: 'Resolution',
                  sx: { width: 110, whiteSpace: 'nowrap' },
                },
                !hiddenColumns.has('Transcodes') && {
                  col: null,
                  label: 'Transcodes',
                  sx: { width: 195, minWidth: 195, whiteSpace: 'nowrap' },
                },
                !hiddenColumns.has('Cropped') && {
                  col: null,
                  label: 'Cropped',
                  sx: { width: 80, whiteSpace: 'nowrap' },
                },
                !hiddenColumns.has('Privacy') && {
                  col: null,
                  label: 'Privacy',
                  sx: { width: 75, whiteSpace: 'nowrap' },
                },
                !hiddenColumns.has('Password') && {
                  col: null,
                  label: 'Password',
                  sx: { width: 75, whiteSpace: 'nowrap' },
                },
                !hiddenColumns.has('Uploader') && {
                  col: 'uploader',
                  label: 'Uploader',
                  sx: { width: 170, minWidth: 170, whiteSpace: 'nowrap' },
                },
                !hiddenColumns.has('Date') && {
                  col: 'date',
                  label: 'Date',
                  sx: { width: 110, minWidth: 110, whiteSpace: 'nowrap' },
                },
              ]
                .filter(Boolean)
                .map(({ col, label, sx }) => (
                  <TableCell
                    key={label}
                    onClick={col ? () => handleSort(col) : undefined}
                    sx={{
                      ...headCellSx,
                      ...sx,
                      ...(col && {
                        cursor: 'pointer',
                        userSelect: 'none',
                        '&:hover': { color: 'rgb(var(--fs-text) / 0.8)', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.063)' },
                      }),
                    }}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                      {label}
                      {col && (
                        <Box
                          component="span"
                          sx={{
                            fontSize: 12,
                            lineHeight: 1,
                            opacity: sortColumn === col ? 1 : 'max(0.25, var(--fs-least, 0))',
                            color: sortColumn === col ? 'rgb(var(--fs-accent))' : 'inherit',
                          }}
                        >
                          {sortColumn === col ? (sortDir === 'asc' ? '↑' : '↓') : '↕'}
                        </Box>
                      )}
                    </Box>
                  </TableCell>
                ))}
            </TableRow>
          </TableHead>

          <TableBody>
            {groupedFiles.length === 0 ? null : (
              groupedFiles.map(([folder, groupItems]) => {
                const isCollapsed = collapsedFolders.has(folder)
                const folderFileIds = groupItems.map((f) => f.video_id)
                const allFolderSelected = folderFileIds.length > 0 && folderFileIds.every((id) => selected.has(id))
                const someFolderSelected = folderFileIds.some((id) => selected.has(id)) && !allFolderSelected
                const folderTotalSize = groupItems.reduce((sum, f) => sum + (f.size || 0), 0)
                const toggleFolderSelect = () => {
                  setSelected((prev) => {
                    const next = new Set(prev)
                    if (allFolderSelected) {
                      folderFileIds.forEach((id) => next.delete(id))
                    } else {
                      folderFileIds.forEach((id) => next.add(id))
                    }
                    return next
                  })
                }
                return (
                  <React.Fragment key={folder || '__root__'}>
                    {/* Folder header row */}
                    <TableRow
                      sx={{ ...folderRowSx, cursor: 'pointer' }}
                      onClick={() => {
                        if (folderFileIds.length > 0) toggleFolderCollapse(folder)
                        else if (folder) toggleSelectFolder(folder)
                      }}
                    >
                      <TableCell
                        padding="checkbox"
                        sx={{ borderBottom: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)', bgcolor: 'transparent' }}
                        onClick={(e) => {
                          e.stopPropagation()
                          if (folderFileIds.length > 0) toggleFolderSelect()
                          else if (folder) toggleSelectFolder(folder)
                        }}
                      >
                        <Checkbox
                          size="small"
                          checked={folderFileIds.length === 0 ? selectedFolders.has(folder) : allFolderSelected}
                          indeterminate={folderFileIds.length > 0 && someFolderSelected}
                          disabled={folderFileIds.length === 0 && isProtectedFolder(folder)}
                          sx={{
                            color: 'rgb(var(--fs-text) / max(0.267, var(--fs-least, 0)))',
                            '&.Mui-checked, &.MuiCheckbox-indeterminate': { color: 'rgb(var(--fs-accent))' },
                          }}
                        />
                      </TableCell>
                      <TableCell
                        padding="checkbox"
                        sx={{
                          py: 0.75,
                          borderBottom: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
                          bgcolor: 'transparent',
                        }}
                        onClick={(e) => e.stopPropagation()}
                      >
                        {folder && groupItems.length > 0 && (
                          <Box sx={{ display: 'flex', alignItems: 'center' }}>
                            <FolderPrivacyToggle path={folder} mediaType="video" setAlert={setAlert} />
                            <FolderLinkActions path={folder} mediaType="video" setAlert={setAlert} />
                          </Box>
                        )}
                      </TableCell>
                      <TableCell
                        colSpan={COL_SPAN - 2}
                        sx={{
                          py: 0.75,
                          borderBottom: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
                          bgcolor: 'transparent',
                        }}
                      >
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                          {folderFileIds.length > 0 ? (
                            <Box sx={{ display: 'flex', alignItems: 'center', width: 16 }}>
                              {isCollapsed ? (
                                <KeyboardArrowRightIcon sx={{ fontSize: 16, color: 'rgb(var(--fs-text) / max(0.267, var(--fs-least, 0)))' }} />
                              ) : (
                                <KeyboardArrowDownIcon sx={{ fontSize: 16, color: 'rgb(var(--fs-text) / max(0.267, var(--fs-least, 0)))' }} />
                              )}
                            </Box>
                          ) : (
                            <Box sx={{ width: 16 }} />
                          )}
                          <FolderIcon sx={{ fontSize: 14, color: 'rgb(var(--fs-text) / max(0.333, var(--fs-least, 0)))' }} />
                          <Typography
                            sx={{ fontSize: 12, fontWeight: 700, color: 'rgb(var(--fs-text) / max(0.667, var(--fs-least, 0)))', letterSpacing: '0.04em' }}
                          >
                            {folder || '(root)'}
                            {isProtectedFolder(folder) && folderFileIds.length === 0 && (
                              <LockIcon
                                sx={{ fontSize: 12, color: 'var(--fs-warn, #FFAA33)', ml: 0.5 }}
                                title="This folder cannot be deleted"
                              />
                            )}
                          </Typography>
                          {groupItems.length > 0 && (
                            <Typography sx={{ fontSize: 11, fontWeight: 400, color: 'rgb(var(--fs-text) / max(0.267, var(--fs-least, 0)))', ml: 0.5 }}>
                              {formatSize(folderTotalSize)} · {groupItems.length} file
                              {groupItems.length !== 1 ? 's' : ''}
                            </Typography>
                          )}
                        </Box>
                      </TableCell>
                    </TableRow>

                    {/* File rows */}
                    {!isCollapsed &&
                      groupItems.map((file) => (
                        <VideoFileRow
                          key={file.video_id}
                          file={file}
                          isSelected={selected.has(file.video_id)}
                          onToggle={toggleSelect}
                          hiddenColumns={hiddenColumns}
                        />
                      ))}
                  </React.Fragment>
                )
              })
            )}
          </TableBody>
        </Table>
        {/* Outside the table so it centres in the visible width rather than across
            every column, and sticky so it stays put if the header is scrolled. */}
        {groupedFiles.length === 0 && (
          <Box sx={{ position: 'sticky', left: 0 }}>
            {search.trim() || gameFilter !== '__all__' || uploaderFilter !== '__all__' || chatOnlyFilter ? (
              <NoResults variant="inline" query={search} />
            ) : (
              <EmptyState
                variant="inline"
                icon={VideoLibraryIcon}
                title="No videos yet"
                description="Files and folders in your videos directory show up here after a library scan."
              />
            )}
          </Box>
        )}
      </TableContainer>

      {/* ── Move modal ── */}
      <MoveDialog
        open={moveModalOpen}
        onClose={() => setMoveModalOpen(false)}
        busy={actionLoading}
        count={selectedCount}
        noun="file"
        root="videos"
        currentFolders={uniqueCurrentFolders}
        options={moveFolderOptions}
        value={moveTargetFolder}
        onChange={setMoveTargetFolder}
        onConfirm={handleMove}
      />

      {/* ── Delete dialog ── */}
      <ConfirmDialog
        open={deleteDialogOpen}
        onClose={() => setDeleteDialogOpen(false)}
        busy={actionLoading}
        title={`Delete ${[
          selected.size > 0 && countOf(selected.size, 'file'),
          selectedFolders.size > 0 && countOf(selectedFolders.size, 'folder'),
        ]
          .filter(Boolean)
          .join(' and ')}?`}
        confirmLabel={`Delete ${countOf(selectedCount, 'item')}`}
        busyLabel="Deleting…"
        icon={<DeleteIcon />}
        onConfirm={handleDelete}
        danger
      >
        {selected.size > 0 &&
          (trashDays() !== 0
            ? `${countOf(selected.size, 'file')} will go to the trash. `
            : `This will permanently delete ${countOf(selected.size, 'file')} and all related data. `)}
        {deleteDialogOpen && `${goneFromDesktop(selectedMedia())} `}
        {selectedFolders.size > 0 &&
          `This will permanently delete ${countOf(selectedFolders.size, 'empty folder')}, which cannot be undone.`}
      </ConfirmDialog>

      {/* ── Remove Transcodes dialog ── */}
      <ConfirmDialog
        open={removeTranscodesDialogOpen}
        onClose={() => setRemoveTranscodesDialogOpen(false)}
        busy={actionLoading}
        title="Remove Transcodes?"
        confirmLabel="Remove Transcodes"
        busyLabel="Removing…"
        icon={<VideoSettingsIcon />}
        onConfirm={handleRemoveTranscodes}
      >
        This will delete the 480p, 720p, and 1080p transcoded files for {selectedCount} selected file
        {selectedCount !== 1 ? 's' : ''}.
      </ConfirmDialog>

      {/* ── Remove Crop dialog ── */}
      <ConfirmDialog
        open={removeCropDialogOpen}
        onClose={() => setRemoveCropDialogOpen(false)}
        busy={actionLoading}
        title="Remove Crop?"
        confirmLabel="Remove Crop"
        busyLabel="Removing…"
        icon={<ContentCutIcon />}
        onConfirm={handleRemoveCrop}
      >
        This will clear the crop settings and remove associated transcoded files for {selectedCount} selected file
        {selectedCount !== 1 ? 's' : ''}. This cannot be undone.
      </ConfirmDialog>

      {/* ── Create Folder dialog ── */}
      <CreateFolderDialog
        open={createFolderDialogOpen}
        onClose={() => setCreateFolderDialogOpen(false)}
        busy={actionLoading}
        root="videos"
        name={newFolderName}
        onNameChange={setNewFolderName}
        onConfirm={handleCreateFolder}
      />

      {/* ── Bulk Rename dialog ── */}
      <BulkRenameDialog
        open={renameDialogOpen}
        onClose={() => setRenameDialogOpen(false)}
        busy={actionLoading}
        count={selectedCount}
        noun="file"
        files={selectedFiles}
        fileKey={(f) => f.video_id}
        onApply={handleBulkRename}
      />

      {/* ── Set Uploader modal ── */}
      <SetUploaderDialog
        open={uploaderDialogOpen}
        onClose={() => setUploaderDialogOpen(false)}
        busy={actionLoading}
        count={selected.size}
        noun="item"
        value={uploaderChoice}
        onChange={setUploaderChoice}
        onConfirm={handleSetUploader}
      />

      {/* ── Set Password modal ── */}
      <Modal
        open={setPasswordDialogOpen}
        onClose={() => !actionLoading && (setSetPasswordDialogOpen(false), setBulkPasswordInput(''))}
      >
        <Box className="fs-window"
          sx={{
            position: 'absolute',
            top: '50%',
            left: '50%',
            transform: 'translate(-50%, -50%)',
            width: 500,
            maxWidth: 'calc(100vw - 32px)',
            maxHeight: 'calc(100svh - 32px)',
            overflowY: 'auto',
            p: 4,
            ...dialogPaperSx,
          }}
        >
          <Typography variant="h6" sx={{ fontWeight: 800, color: 'rgb(var(--fs-text))', mb: 3 }}>
            Set Password
          </Typography>

          <Stack spacing={2.5}>
            <Box>
              <Typography sx={{ fontSize: 13, color: 'rgb(var(--fs-text) / max(0.667, var(--fs-least, 0)))', mb: 2 }}>
                Set a password on {selected.size} selected file{selected.size !== 1 ? 's' : ''}. Users will need to
                enter this password to view the video{selected.size !== 1 ? 's' : ''}.
              </Typography>
            </Box>

            <Box>
              <Typography sx={labelSx}>Password</Typography>
              <TextField
                autoFocus
                value={bulkPasswordInput}
                onChange={(e) => setBulkPasswordInput(e.target.value)}
                onKeyDown={(e) =>
                  e.key === 'Enter' && bulkPasswordInput.trim() && !actionLoading && handleBulkSetPassword()
                }
                placeholder="Set a password..."
                size="small"
                fullWidth
                sx={inputSx}
                InputProps={{
                  endAdornment: (
                    <InputAdornment position="end" sx={{ gap: 0.25 }}>
                      {bulkPasswordInput ? (
                        <IconButton
                          size="small"
                          onClick={() => {
                            navigator.clipboard.writeText(bulkPasswordInput)
                            setAlert({ open: true, type: 'info', message: 'Copied to clipboard.' })
                          }}
                          sx={{ color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))', '&:hover': { color: 'rgb(var(--fs-pale))' }, p: 0.5 }}
                        >
                          <ContentCopyIcon sx={{ fontSize: 16 }} />
                        </IconButton>
                      ) : (
                        <IconButton
                          size="small"
                          onClick={() => {
                            const chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'
                            const arr = crypto.getRandomValues(new Uint8Array(12))
                            setBulkPasswordInput(Array.from(arr, (b) => chars[b % chars.length]).join(''))
                          }}
                          sx={{ color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))', '&:hover': { color: 'rgb(var(--fs-pale))' }, p: 0.5 }}
                        >
                          <RefreshIcon sx={{ fontSize: 16 }} />
                        </IconButton>
                      )}
                    </InputAdornment>
                  ),
                }}
              />
            </Box>
          </Stack>

          <Stack direction="row" spacing={1.5} sx={{ mt: 4 }}>
            <Button
              fullWidth
              variant="outlined"
              onClick={() => {
                setSetPasswordDialogOpen(false)
                setBulkPasswordInput('')
              }}
              disabled={actionLoading}
              sx={{ color: 'rgb(var(--fs-text))', borderColor: 'rgb(var(--fs-text))', '&:hover': { borderColor: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.071)' } }}
            >
              Cancel
            </Button>
            <Button
              fullWidth
              variant="contained"
              onClick={handleBulkSetPassword}
              disabled={actionLoading || !bulkPasswordInput.trim()}
              sx={{
                bgcolor: 'rgb(var(--fs-accent))',
                '&:hover': { bgcolor: 'rgb(var(--fs-button-hover))' },
                '&.Mui-disabled': { bgcolor: 'rgb(var(--fs-accent) / 0.267)', color: 'rgb(var(--fs-text) / max(0.267, var(--fs-least, 0)))' },
              }}
            >
              {actionLoading ? 'Setting…' : 'Set Password'}
            </Button>
          </Stack>
        </Box>
      </Modal>

      {/* ── Remove Password dialog ── */}
      <ConfirmDialog
        open={removePasswordDialogOpen}
        onClose={() => setRemovePasswordDialogOpen(false)}
        busy={actionLoading}
        title="Remove Password?"
        confirmLabel="Remove Password"
        busyLabel="Removing…"
        icon={<LockOpenIcon />}
        onConfirm={handleBulkRemovePassword}
      >
        This will remove the password from {selected.size} selected file{selected.size !== 1 ? 's' : ''}. Anyone
        with the link will be able to view the video{selected.size !== 1 ? 's' : ''} without a password.
      </ConfirmDialog>

      {/* ── Orphan cleanup confirmation dialog ── */}
      <ConfirmDialog
        open={orphanDialogOpen}
        onClose={() => setOrphanDialogOpen(false)}
        busy={orphanLoading}
        title="Clean Up Orphaned Derived Folders?"
        confirmLabel={`Delete ${countOf(orphans.length, 'folder')}`}
        busyLabel="Cleaning…"
        icon={<DeleteSweepIcon />}
        onConfirm={handleCleanupOrphans}
        danger
      >
        Found {orphans.length} orphaned derived folder{orphans.length !== 1 ? 's' : ''} totalling{' '}
        {formatSize(orphanTotalSize)}. These folders have no matching video in the database and can be safely
        deleted.
      </ConfirmDialog>
    </Box>
  )
}
