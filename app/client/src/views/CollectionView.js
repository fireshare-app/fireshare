import React from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Helmet } from 'react-helmet'
import { Reorder, useDragControls } from 'framer-motion'
import {
  Box,
  Button,
  CircularProgress,
  FormControlLabel,
  IconButton,
  InputAdornment,
  ListItemIcon,
  Menu,
  MenuItem,
  Switch,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from '@mui/material'
import PlayArrowRoundedIcon from '@mui/icons-material/PlayArrowRounded'
import ReplayIcon from '@mui/icons-material/Replay'
import AddIcon from '@mui/icons-material/Add'
import FileUploadIcon from '@mui/icons-material/FileUpload'
import EditIcon from '@mui/icons-material/Edit'
import SwapVertIcon from '@mui/icons-material/SwapVert'
import SearchIcon from '@mui/icons-material/Search'
import LinkIcon from '@mui/icons-material/Link'
import OpenInNewIcon from '@mui/icons-material/OpenInNew'
import RemoveCircleOutlineIcon from '@mui/icons-material/RemoveCircleOutline'
import DragIndicatorIcon from '@mui/icons-material/DragIndicator'
import SkipNextIcon from '@mui/icons-material/SkipNext'
import SkipPreviousIcon from '@mui/icons-material/SkipPrevious'
import ArrowBackIcon from '@mui/icons-material/ArrowBack'
import LockIcon from '@mui/icons-material/Lock'
import CollectionsBookmarkIcon from '@mui/icons-material/CollectionsBookmark'
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline'
import RadioButtonUncheckedIcon from '@mui/icons-material/RadioButtonUnchecked'
import DoneAllIcon from '@mui/icons-material/DoneAll'
import TaskAltIcon from '@mui/icons-material/TaskAlt'
import { CollectionService } from '../services'
import {
  collectionVideoUrls,
  copyToClipboard,
  getCollectionPosterUrl,
  getPublicWatchUrl,
  getVideoSources,
} from '../common/utils'
import { loadUiConfig } from '../common/uiConfig'
import { useRestoredTick } from '../common/trash'
import {
  getCollectionPlace,
  getResumePosition,
  getWatchState,
  markFinished,
  saveCollectionPlace,
  saveProgress,
  setWatched,
} from '../common/videoProgress'
import { useWatchReporter } from '../common/watchSync'
import { inputSx } from '../common/modalStyles'
import NotFound from './NotFound'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import EmptyState, { NoResults } from '../components/ui/EmptyState'
import SnackbarAlert from '../components/alert/SnackbarAlert'
import VideoJSPlayer from '../components/player/VideoJSPlayer'
import UploaderMention from '../components/user/UploaderMention'
import { RegisterUploadCardContext } from '../components/utils/GlobalDragDropOverlay'
import CollectionVideoRow, { formatVideoDate, videoDate } from '../components/collections/CollectionVideoRow'
import CollectionLockScreen from '../components/collections/CollectionLockScreen'
import CollectionDialog from '../components/collections/CollectionDialog'
import AddVideosDialog from '../components/collections/AddVideosDialog'
import { pageContainer, PAGE_MD, PAGE_SM, PAGE_WIDE } from '../components/collections/pageWidth'
import {
  accessLabel,
  accessMode,
  collectionThumbnailUrl,
  placeholderGradient,
  pluralVideos,
} from '../components/collections/collectionAccess'

const PURL = getPublicWatchUrl()
const AUTOPLAY_KEY = 'fireshare_collection_autoplay'
const HIDE_WATCHED_KEY = 'fireshare_collection_hide_watched'
const ORDER_KEY_PREFIX = 'fireshare_collection_order_'
const ORDERS = ['default', 'newest', 'oldest']

const readOrder = (uuid) => {
  try {
    const saved = localStorage.getItem(ORDER_KEY_PREFIX + uuid)
    return ORDERS.includes(saved) ? saved : 'default'
  } catch {
    return 'default'
  }
}

const sortVideos = (videos, order) => {
  if (order === 'default') return videos
  const time = (v) => new Date(videoDate(v) || 0).getTime()
  const sorted = [...videos].sort((a, b) => time(a) - time(b))
  return order === 'newest' ? sorted.reverse() : sorted
}

const matches = (video, needle) =>
  !needle ||
  (video.info?.title || '').toLowerCase().includes(needle) ||
  (video.info?.description || '').toLowerCase().includes(needle)

const formatTotal = (seconds) => {
  if (!seconds) return null
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${Math.max(1, minutes)} min`
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return rest ? `${hours} hr ${rest} min` : `${hours} hr`
}

// One height and corner for everything in the row of list controls.
const CONTROL_HEIGHT = 34
const CONTROL_RADIUS = '10px'

const toggleSx = {
  bgcolor: '#FFFFFF08',
  borderRadius: CONTROL_RADIUS,
  '& .MuiToggleButton-root': {
    color: '#FFFFFFB3',
    borderColor: '#FFFFFF1F',
    textTransform: 'none',
    height: CONTROL_HEIGHT,
    px: 1.1,
    py: 0,
    [PAGE_SM]: { px: 1.5 },
    fontSize: 13,
    '&.Mui-selected': { color: 'white', bgcolor: '#3399FF33', '&:hover': { bgcolor: '#3399FF44' } },
  },
}

const narrowToggleSx = { px: 1, fontSize: 12 }

const actionButtonSx = {
  ml: 0,
  borderRadius: '8px',
  textTransform: 'none',
  color: 'white',
  borderColor: '#FFFFFF33',
  '&:hover': { borderColor: '#FFFFFF80', bgcolor: '#FFFFFF0F' },
}

// The filter box, the Default / Newest / Oldest switch and Hide watched, over the
// list on the collection page and under the player.
// `inPlayer`: over the list beside the player, where the buttons have to share one narrow row.
const ListControls = ({ filter, onFilter, order, onOrder, hideWatched, onHideWatched, disabled, inPlayer }) => (
  <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
    <TextField
      size="small"
      value={filter}
      onChange={(e) => onFilter(e.target.value)}
      placeholder="Filter videos"
      disabled={disabled}
      sx={{
        ...inputSx,
        flex: 1,
        minWidth: 200,
        maxWidth: 360,
        ...(inPlayer && { [PAGE_WIDE]: { flex: '1 1 100%', maxWidth: 'none' } }),
        '& .MuiOutlinedInput-root': {
          ...inputSx['& .MuiOutlinedInput-root'],
          height: CONTROL_HEIGHT,
          borderRadius: CONTROL_RADIUS,
        },
        '& .MuiOutlinedInput-input': { py: 0 },
      }}
      InputProps={{
        startAdornment: (
          <InputAdornment position="start">
            <SearchIcon fontSize="small" sx={{ color: '#FFFFFF66' }} />
          </InputAdornment>
        ),
      }}
    />
    <ToggleButtonGroup
      exclusive
      size="small"
      value={order}
      onChange={(_, v) => v && onOrder(v)}
      disabled={disabled}
      sx={inPlayer ? [toggleSx, { [PAGE_WIDE]: { '& .MuiToggleButton-root': narrowToggleSx } }] : toggleSx}
    >
      <ToggleButton value="default">Default</ToggleButton>
      <ToggleButton value="newest">Newest</ToggleButton>
      <ToggleButton value="oldest">Oldest</ToggleButton>
    </ToggleButtonGroup>
    {onHideWatched && (
      <ToggleButton
        value="hide-watched"
        size="small"
        selected={hideWatched}
        onChange={() => onHideWatched(!hideWatched)}
        disabled={disabled}
        aria-label="Hide watched videos"
        sx={{
          ...toggleSx['& .MuiToggleButton-root'],
          borderRadius: CONTROL_RADIUS,
          bgcolor: '#FFFFFF08',
          gap: 0.5,
          whiteSpace: 'nowrap',
          ...(inPlayer && { [PAGE_WIDE]: narrowToggleSx }),
        }}
      >
        <DoneAllIcon sx={{ fontSize: 16 }} /> Hide watched
      </ToggleButton>
    )}
  </Box>
)

// A row picked up by its handle, so a finger on the rest of it still scrolls.
const ArrangeRow = ({ uuid, video, index, access }) => {
  const controls = useDragControls()
  return (
    <Reorder.Item
      value={video.id}
      as="div"
      dragListener={false}
      dragControls={controls}
      whileDrag={{ scale: 1.01, boxShadow: '0 12px 28px rgba(0, 0, 0, 0.55)', zIndex: 2 }}
      style={{ position: 'relative', borderRadius: 12, background: '#041223' }}
    >
      <CollectionVideoRow
        uuid={uuid}
        video={video}
        index={index}
        access={access}
        dragHandle={
          <Box
            role="button"
            aria-label={`Drag to reorder ${video.info?.title || 'video'}`}
            onPointerDown={(e) => controls.start(e)}
            sx={{
              display: 'flex',
              p: 0.5,
              cursor: 'grab',
              touchAction: 'none',
              color: '#FFFFFF66',
              '&:hover': { color: 'white' },
              '&:active': { cursor: 'grabbing' },
            }}
          >
            <DragIndicatorIcon />
          </Box>
        }
      />
    </Reorder.Item>
  )
}

// Where this browser keeps a video's place (videoProgress): by the video's own id
// when the page is told it, so the place is the same one its own page keeps, and
// otherwise by its id in the collection.
const progressKey = (video) => video.video_id || video.id

/**
 * The player for the video picked from the collection. Remounted for every video
 * (keyed by id), so the start position and the view count are per video.
 *
 * Everything goes by the video's `id` in the collection (`uuid`), never by its own
 * id: its files, live streams, poster, view, watch record and password.
 *
 * Progress is kept in this browser for everyone and, for a signed-in account,
 * on the server too (`serverWatch` is the account's record when it opened).
 */
const CollectionPlayer = ({ uuid, video, uiConfig, unlocked, authenticated, serverWatch, onUnlocked, onEnded }) => {
  const id = video.id
  const key = progressKey(video)
  const duration = video.info?.duration
  const playerRef = React.useRef(null)
  const lastSavedRef = React.useRef(0)
  const viewAddedRef = React.useRef(false)
  const onEndedRef = React.useRef(onEnded)
  onEndedRef.current = onEnded
  const [startTime] = React.useState(() => getResumePosition(key, duration, serverWatch))
  const reporter = useWatchReporter(id, duration, authenticated && unlocked, CollectionService.watchPath(uuid, id))
  const posterUrl = getCollectionPosterUrl(uuid, id)
  const [password, setPassword] = React.useState('')
  const [passwordError, setPasswordError] = React.useState(null)
  const [busy, setBusy] = React.useState(false)

  const sources = React.useMemo(
    () =>
      uiConfig
        ? getVideoSources(id, video.info, video.extension || '.mp4', {
            defaultQuality: uiConfig.default_quality,
            live: uiConfig.live_transcode,
            urls: collectionVideoUrls(uuid, id),
          })
        : null,
    [uuid, id, video.info, video.extension, uiConfig],
  )

  // Views count as on the watch page: after ten seconds, or at once for a clip
  // shorter than that.
  React.useEffect(() => {
    if (unlocked && !viewAddedRef.current && (!duration || duration < 10)) {
      viewAddedRef.current = true
      CollectionService.addView(uuid, id).catch(() => {})
    }
  }, [unlocked, uuid, id, duration])

  const savePosition = React.useCallback(() => {
    const t = playerRef.current?.currentTime?.()
    // 0 is what a torn-down element reports, not a real position.
    if (t && t > 0) saveProgress(key, t, duration)
  }, [key, duration])

  const handlePause = React.useCallback(() => {
    savePosition()
    reporter.onPause()
  }, [savePosition, reporter])

  React.useEffect(() => {
    const onHide = () => savePosition()
    window.addEventListener('pagehide', onHide)
    document.addEventListener('visibilitychange', onHide)
    return () => {
      savePosition()
      window.removeEventListener('pagehide', onHide)
      document.removeEventListener('visibilitychange', onHide)
    }
  }, [savePosition])

  const handleReady = (player) => {
    playerRef.current = player
    const el = player.el?.()
    if (!el) return
    el.addEventListener('pause', handlePause)
    el.addEventListener('ended', () => {
      const total = el.duration || duration
      markFinished(key, total)
      reporter.onEnded(total)
      onEndedRef.current?.()
    })
  }

  const handleTimeUpdate = (e) => {
    if (!viewAddedRef.current && e.playedSeconds >= 10) {
      viewAddedRef.current = true
      CollectionService.addView(uuid, id).catch(() => {})
    }
    const now = Date.now()
    if (now - lastSavedRef.current > 5000 && e.playedSeconds > 0) {
      lastSavedRef.current = now
      saveProgress(key, e.playedSeconds, duration)
    }
    reporter.onTime(e.playedSeconds)
  }

  const unlock = async () => {
    if (!password || busy) return
    setBusy(true)
    setPasswordError(null)
    try {
      await CollectionService.unlockVideo(uuid, id, password)
      onUnlocked(id)
    } catch (err) {
      const status = err.response?.status
      const messages = { 403: 'Incorrect password.', 429: 'Too many attempts. Try again later.' }
      setPasswordError(messages[status] || 'An error occurred.')
      setBusy(false)
    }
  }

  return (
    <Box
      sx={{
        position: 'relative',
        width: '100%',
        aspectRatio: '16 / 9',
        // On a wide screen the frame stays full width and the picture is letterboxed
        // in it, so the title under it is still on screen.
        maxHeight: 'max(240px, calc(100vh - 130px))',
        bgcolor: '#000',
        borderRadius: 0,
        [PAGE_SM]: { borderRadius: '12px' },
        overflow: 'hidden',
        boxShadow: '0 12px 40px #00000099',
        '& > div': { borderRadius: 0 },
      }}
    >
      {unlocked ? (
        sources && (
          <VideoJSPlayer
            sources={sources}
            hardwareFallback={uiConfig?.hardware_decode_fallback !== false}
            poster={posterUrl}
            autoplay
            controls
            onTimeUpdate={handleTimeUpdate}
            onReady={handleReady}
            startTime={startTime}
            style={{ position: 'absolute', top: 0, left: 0, width: '100%', height: '100%' }}
            fluid={false}
            fill
            // Keeps an iPhone playing it here, above the list, not fullscreen.
            playsinline
          />
        )
      ) : (
        <Box
          sx={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            backgroundImage: `url(${posterUrl})`,
            backgroundSize: 'cover',
            backgroundPosition: 'center',
          }}
        >
          <Box sx={{ position: 'absolute', inset: 0, bgcolor: 'rgba(0,0,0,0.72)', backdropFilter: 'blur(6px)' }} />
          <Box
            sx={{
              position: 'relative',
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              gap: 1.5,
              width: '100%',
              maxWidth: 320,
              px: 3,
            }}
          >
            <LockIcon sx={{ fontSize: 40, color: 'white' }} />
            <Typography sx={{ color: 'white', fontWeight: 700 }}>This video has its own password</Typography>
            <TextField
              fullWidth
              size="small"
              type="password"
              placeholder="Password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && unlock()}
              error={Boolean(passwordError)}
              helperText={passwordError || ''}
              sx={{ ...inputSx, '& .MuiFormHelperText-root': { color: '#EF5350' } }}
            />
            <Button
              fullWidth
              variant="contained"
              onClick={unlock}
              disabled={busy || !password}
              sx={{ bgcolor: '#1565C0', '&:hover': { bgcolor: '#0D47A1' } }}
            >
              {busy ? <CircularProgress size={20} sx={{ color: 'white' }} /> : 'Unlock'}
            </Button>
          </Box>
        </Box>
      )}
    </Box>
  )
}

const CollectionView = ({ authenticated, can = () => false, currentUser, uploadTick }) => {
  const { uuid } = useParams()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const currentId = searchParams.get('v')

  const [data, setData] = React.useState(null)
  const [lock, setLock] = React.useState(null)
  const [notFound, setNotFound] = React.useState(null)
  const [uiConfig, setUiConfig] = React.useState(null)
  const [filter, setFilter] = React.useState('')
  const [order, setOrderState] = React.useState(() => readOrder(uuid))
  const [autoplay, setAutoplayState] = React.useState(() => localStorage.getItem(AUTOPLAY_KEY) !== 'false')
  const [unlockedIds, setUnlockedIds] = React.useState(() => new Set())
  const [arranging, setArranging] = React.useState(false)
  const [arrangeIds, setArrangeIds] = React.useState([])
  const [savingOrder, setSavingOrder] = React.useState(false)
  const [editOpen, setEditOpen] = React.useState(false)
  const [addOpen, setAddOpen] = React.useState(false)
  const [menu, setMenu] = React.useState(null)
  const [alert, setAlert] = React.useState({ open: false })
  const [hideWatched, setHideWatchedState] = React.useState(() => localStorage.getItem(HIDE_WATCHED_KEY) === 'true')
  // Bumped whenever playback moves, so the progress bars re-read what was saved.
  const [progressTick, setProgressTick] = React.useState(0)
  // The account's watch records as the server returned them after a change made
  // here (marking watched or unwatched), over the ones the page loaded with.
  const [watchOverrides, setWatchOverrides] = React.useState({})

  const uploadCardRef = React.useContext(RegisterUploadCardContext)
  const fileInputRef = React.useRef(null)

  const canManage = authenticated && can('manage_collections')
  // The upload card renders nothing when uploads are switched off for accounts.
  const canUpload = canManage && can('upload') && !!uiConfig?.show_admin_upload

  const load = React.useCallback(() => {
    return CollectionService.getCollection(uuid)
      .then((res) => {
        setData(res.data)
        setLock(null)
        setNotFound(null)
      })
      .catch((err) => {
        const status = err.response?.status
        if ((status === 401 || status === 403) && err.response?.data?.locked) {
          setLock({ reason: err.response.data.locked, collection: err.response.data.collection })
          setData(null)
        } else if (status === 404) {
          setNotFound({
            icon: CollectionsBookmarkIcon,
            title: 'Collection not found',
            body: 'It may have been deleted, or the link is incorrect.',
            backTo: '/collections',
            backLabel: 'Back to collections',
          })
        } else {
          setNotFound({ error: true })
        }
      })
  }, [uuid])

  React.useEffect(() => {
    setData(null)
    setLock(null)
    setNotFound(null)
    setOrderState(readOrder(uuid))
    load()
  }, [uuid, load])

  const restoredTick = useRestoredTick()
  React.useEffect(() => {
    if (restoredTick > 0) load()
  }, [restoredTick, load])

  React.useEffect(() => {
    let cancelled = false
    loadUiConfig()
      .catch(() => ({}))
      .then((config) => !cancelled && setUiConfig(config || {}))
    return () => {
      cancelled = true
    }
  }, [])

  // An upload into this collection is scanned in the background after it
  // finishes, so look again once it has had time to land.
  const firstTick = React.useRef(uploadTick)
  React.useEffect(() => {
    if (uploadTick === firstTick.current) return
    load()
    const timers = [setTimeout(load, 4000), setTimeout(load, 10000)]
    return () => timers.forEach(clearTimeout)
  }, [uploadTick, load])

  const setOrder = (value) => {
    setOrderState(value)
    try {
      localStorage.setItem(ORDER_KEY_PREFIX + uuid, value)
    } catch {}
  }

  const setAutoplay = (value) => {
    setAutoplayState(value)
    try {
      localStorage.setItem(AUTOPLAY_KEY, String(value))
    } catch {}
  }

  const setHideWatched = (value) => {
    setHideWatchedState(value)
    try {
      localStorage.setItem(HIDE_WATCHED_KEY, String(value))
    } catch {}
  }

  const collection = data?.collection
  const videos = React.useMemo(() => data?.videos || [], [data])
  const serverWatchOf = React.useCallback(
    (v) => (v.id in watchOverrides ? watchOverrides[v.id] : v.watch),
    [watchOverrides],
  )
  // { watched, fraction, position } per video for this viewer. Re-read from
  // storage when playback moves on (progressTick) or the player hands back to
  // the list (currentId).
  const progressById = React.useMemo(() => {
    const result = {}
    videos.forEach((v) => {
      result[v.id] = getWatchState(progressKey(v), v.info?.duration, serverWatchOf(v))
    })
    return result
  }, [videos, serverWatchOf, progressTick, currentId]) // eslint-disable-line react-hooks/exhaustive-deps
  const isWatched = React.useCallback((v) => Boolean(progressById[v.id]?.watched), [progressById])
  const ordered = React.useMemo(() => sortVideos(videos, order), [videos, order])
  const needle = filter.trim().toLowerCase()
  const visible = React.useMemo(
    () => ordered.filter((v) => matches(v, needle) && !(hideWatched && isWatched(v) && v.id !== currentId)),
    [ordered, needle, hideWatched, isWatched, currentId],
  )
  // Playback follows the chosen order but ignores the filter, which is only for
  // finding something in the list.
  const playable = React.useMemo(() => ordered.filter((v) => v.available !== false), [ordered])
  const watchedCount = playable.filter(isWatched).length
  const allWatched = playable.length > 0 && watchedCount === playable.length
  const current = currentId ? videos.find((v) => v.id === currentId) : null
  const currentIndex = current ? playable.findIndex((v) => v.id === current.id) : -1
  const prev = currentIndex > 0 ? playable[currentIndex - 1] : null
  const next = currentIndex >= 0 && currentIndex < playable.length - 1 ? playable[currentIndex + 1] : null
  // Where to pick up: the video last left in this browser if it isn't finished,
  // otherwise the next one not yet watched. Watch records follow the account, so
  // on another device this still lands on the first episode not seen.
  const resumeVideo = React.useMemo(() => {
    if (!data || allWatched) return null
    const savedId = getCollectionPlace(uuid)
    const at = savedId ? playable.findIndex((v) => v.id === savedId) : -1
    if (at >= 0 && !isWatched(playable[at])) return playable[at]
    const started = playable.some((v) => progressById[v.id]?.fraction > 0)
    if (!started && at < 0) return null
    const after = at >= 0 ? playable.slice(at + 1).find((v) => !isWatched(v)) : null
    return after || playable.find((v) => !isWatched(v)) || null
  }, [data, uuid, playable, isWatched, progressById, allWatched])

  const play = React.useCallback(
    (videoId, { replace = false } = {}) => {
      setSearchParams({ v: videoId }, { replace })
    },
    [setSearchParams],
  )

  // Remember where the collection was left, and bring the player back into view:
  // a video picked from the list under it starts with the list scrolled away.
  const currentVideoId = current?.id
  React.useEffect(() => {
    if (!currentVideoId) return
    saveCollectionPlace(uuid, currentVideoId)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }, [uuid, currentVideoId])

  // Beside the player the list scrolls on its own: keep the playing video in sight there.
  // Set on the list itself, as scrollIntoView would move the page as well. Under the
  // player the list is as tall as its videos and this does nothing.
  const listRef = React.useRef(null)
  React.useEffect(() => {
    const list = listRef.current
    const row = list?.querySelector(`[data-collection-video="${CSS.escape(String(currentVideoId))}"]`)
    if (!row) return
    const offset = row.getBoundingClientRect().top - list.getBoundingClientRect().top
    list.scrollTop += offset - (list.clientHeight - row.offsetHeight) / 3
  }, [currentVideoId])

  // A link to a video that is no longer in the collection falls back to the list.
  React.useEffect(() => {
    if (data && currentId && !current) setSearchParams({}, { replace: true })
  }, [data, currentId, current, setSearchParams])

  const markWatched = async (video, watched) => {
    setWatched(progressKey(video), watched, video.info?.duration)
    setProgressTick((t) => t + 1)
    if (!authenticated) return
    try {
      const res = await CollectionService.recordWatch(uuid, video.id, { watched, duration: video.info?.duration })
      setWatchOverrides((o) => ({ ...o, [video.id]: res.data }))
    } catch {
      setAlert({ open: true, type: 'error', message: 'Could not save that to your account' })
    }
  }

  const handleEnded = React.useCallback(() => {
    setProgressTick((t) => t + 1)
    if (autoplay && next) play(next.id)
  }, [autoplay, next, play])

  const startArranging = () => {
    setFilter('')
    setOrder('default')
    setArrangeIds(videos.map((v) => v.id))
    setArranging(true)
  }

  const saveArrangement = async () => {
    setSavingOrder(true)
    try {
      const res = await CollectionService.setOrder(uuid, arrangeIds)
      setData(res.data)
      setArranging(false)
      setAlert({ open: true, type: 'success', message: 'Order saved' })
    } catch {
      setAlert({ open: true, type: 'error', message: 'Could not save the order' })
    } finally {
      setSavingOrder(false)
    }
  }

  const resetToDateOrder = async () => {
    setSavingOrder(true)
    try {
      const res = await CollectionService.resetOrder(uuid)
      setData(res.data)
      setArranging(false)
      setAlert({ open: true, type: 'info', message: 'Back to date order' })
    } catch {
      setAlert({ open: true, type: 'error', message: 'Could not reset the order' })
    } finally {
      setSavingOrder(false)
    }
  }

  const removeVideo = async (video) => {
    try {
      await CollectionService.removeVideo(uuid, video.id)
      setData((d) => ({
        collection: { ...d.collection, video_count: Math.max(0, (d.collection.video_count || 1) - 1) },
        videos: d.videos.filter((v) => v.id !== video.id),
      }))
      if (currentId === video.id) setSearchParams({}, { replace: true })
      setAlert({ open: true, type: 'info', message: `Removed “${video.info?.title || 'video'}” from the collection` })
      // The thumbnail may have been standing in from that video.
      load()
    } catch {
      setAlert({ open: true, type: 'error', message: 'Could not remove the video' })
    }
  }

  const handleUploadPick = (e) => {
    const files = Array.from(e.target.files || [])
    e.target.value = ''
    if (files.length && uploadCardRef?.current) {
      uploadCardRef.current.openFiles(files, { collection: uuid })
    }
  }

  const copyCollectionLink = () => {
    copyToClipboard(`${window.location.origin}/collections/${uuid}`)
    setAlert({ open: true, type: 'info', message: 'Collection link copied to clipboard' })
  }

  if (notFound) return <NotFound {...notFound} />
  if (lock) return <CollectionLockScreen reason={lock.reason} collection={lock.collection} onUnlocked={load} />
  if (!data) return <LoadingSpinner />

  const thumb = collectionThumbnailUrl(collection)
  const { Icon: AccessIcon } = accessMode(collection.access)
  const totalDuration = formatTotal(videos.reduce((sum, v) => sum + (v.info?.duration || 0), 0))
  // A withheld video (made private after it was added) can be added again, which
  // shows it to visitors once more. Only videos the server named by their own id
  // can be matched against the library: it tells only accounts that could find
  // them there anyway (see collection._reveals_video_id).
  const existingIds = new Set(videos.filter((v) => !v.withheld && v.video_id).map((v) => v.video_id))
  // The list can come up empty two ways once the collection has videos: the
  // filter matched nothing, or Hide watched hid everything already seen.
  const emptyList = (variant) =>
    needle ? (
      <NoResults query={filter} variant={variant} />
    ) : (
      <EmptyState
        icon={TaskAltIcon}
        variant={variant}
        title="You’re all caught up"
        description="You’ve watched every video here. Turn off Hide watched to see them again."
      />
    )

  const rowMenu = menu && (
    <Menu
      anchorEl={menu.anchor}
      open
      onClose={() => setMenu(null)}
      transformOrigin={{ horizontal: 'right', vertical: 'top' }}
      anchorOrigin={{ horizontal: 'right', vertical: 'bottom' }}
      slotProps={{ paper: { sx: { bgcolor: '#0b132b', border: '1px solid #FFFFFF14', borderRadius: '10px' } } }}
    >
      {menu.video.available !== false && (
        <MenuItem
          onClick={() => {
            const video = menu.video
            setMenu(null)
            markWatched(video, !isWatched(video))
          }}
        >
          <ListItemIcon>
            {isWatched(menu.video) ? (
              <RadioButtonUncheckedIcon fontSize="small" sx={{ color: 'white' }} />
            ) : (
              <CheckCircleOutlineIcon fontSize="small" sx={{ color: 'white' }} />
            )}
          </ListItemIcon>
          {isWatched(menu.video) ? 'Mark as unwatched' : 'Mark as watched'}
        </MenuItem>
      )}
      {/* The video's own page and link are only for those the server tells its own id:
        accounts that could find it in the library anyway. Everyone else has the
        collection's link, which is what they were given. */}
      {menu.video.video_id && (
        <MenuItem
          onClick={() => {
            setMenu(null)
            navigate(`/watch/${menu.video.video_id}`)
          }}
        >
          <ListItemIcon>
            <OpenInNewIcon fontSize="small" sx={{ color: 'white' }} />
          </ListItemIcon>
          Open video page
        </MenuItem>
      )}
      {menu.video.video_id && (
        <MenuItem
          onClick={() => {
            copyToClipboard(`${PURL}${menu.video.video_id}`)
            setAlert({ open: true, type: 'info', message: 'Video link copied to clipboard' })
            setMenu(null)
          }}
        >
          <ListItemIcon>
            <LinkIcon fontSize="small" sx={{ color: 'white' }} />
          </ListItemIcon>
          Copy video link
        </MenuItem>
      )}
      {canManage && (
        <MenuItem
          onClick={() => {
            const video = menu.video
            setMenu(null)
            removeVideo(video)
          }}
          sx={{ color: '#EF5350' }}
        >
          <ListItemIcon>
            <RemoveCircleOutlineIcon fontSize="small" sx={{ color: '#EF5350' }} />
          </ListItemIcon>
          Remove from collection
        </MenuItem>
      )}
    </Menu>
  )

  const managerDialogs = canManage && (
    <>
      <CollectionDialog
        open={editOpen}
        collection={collection}
        onClose={() => setEditOpen(false)}
        onSaved={(saved) => {
          setEditOpen(false)
          setData(saved)
        }}
        onDeleted={() => navigate('/collections')}
      />
      <AddVideosDialog
        open={addOpen}
        collection={collection}
        existingIds={existingIds}
        currentUser={currentUser}
        can={can}
        onClose={() => setAddOpen(false)}
        onAdded={(res) => {
          setAddOpen(false)
          setData({ collection: res.collection, videos: res.videos })
          const added = res.added?.length || 0
          const refused = res.refused?.length || 0
          setAlert({
            open: true,
            type: refused ? 'warning' : 'success',
            message:
              `Added ${added} video${added === 1 ? '' : 's'}` +
              (refused ? `; ${refused} private video${refused === 1 ? ' was' : 's were'} not yours to add` : ''),
          })
        }}
      />
      <input ref={fileInputRef} type="file" accept="video/*" multiple hidden onChange={handleUploadPick} />
    </>
  )

  const shared = (
    <>
      <Helmet>
        <title>{current ? `${current.info?.title || 'Untitled'} · ${collection.title}` : collection.title}</title>
      </Helmet>
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert({ ...alert, open })}>
        {alert.message}
      </SnackbarAlert>
      {rowMenu}
      {managerDialogs}
    </>
  )

  // ---- Player: the video, with the collection beside it on a wide page and
  // underneath on any other ------
  if (current) {
    const position = currentIndex >= 0 ? currentIndex + 1 : null
    const unlocked =
      authenticated ||
      !current.info?.has_password ||
      current.info?.session_unlocked ||
      unlockedIds.has(current.id)
    return (
      <>
        {shared}
        <Box sx={pageContainer}>
          <Box
            sx={{
              p: 0,
              [PAGE_SM]: { p: 2 },
              [PAGE_MD]: { p: 3 },
              [PAGE_WIDE]: {
                display: 'grid',
                gridTemplateColumns: 'minmax(0, 1fr) clamp(360px, 27cqw, 460px)',
                columnGap: 3,
                alignItems: 'start',
              },
            }}
          >
            <Box sx={{ minWidth: 0 }}>
            <CollectionPlayer
              key={current.id}
              uuid={uuid}
              video={current}
              uiConfig={uiConfig}
              unlocked={unlocked}
              authenticated={authenticated}
              serverWatch={serverWatchOf(current)}
              onUnlocked={(id) => setUnlockedIds((s) => new Set(s).add(id))}
              onEnded={handleEnded}
            />
            <Box sx={{ px: 2, pt: 2, [PAGE_SM]: { px: 0 } }}>
              <Typography
                sx={{
                  fontWeight: 900,
                  fontSize: 18,
                  [PAGE_SM]: { fontSize: 22 },
                  color: 'white',
                  lineHeight: 1.3,
                  letterSpacing: '-0.02em',
                  wordBreak: 'break-word',
                }}
              >
                {current.info?.title || 'Untitled'}
              </Typography>
              <Box
                sx={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 2,
                  mt: 1,
                  flexWrap: 'wrap',
                }}
              >
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25, flexWrap: 'wrap', color: '#FFFFFF73' }}>
                  <Typography sx={{ fontSize: 14, color: 'inherit' }}>
                    {(current.view_count ?? 0).toLocaleString()} {current.view_count === 1 ? 'view' : 'views'}
                  </Typography>
                  {formatVideoDate(current) && (
                    <>
                      <Typography sx={{ fontSize: 14, color: 'inherit' }}>·</Typography>
                      <Typography sx={{ fontSize: 14, color: 'inherit' }}>{formatVideoDate(current)}</Typography>
                    </>
                  )}
                  {current.uploader && (
                    <>
                      <Typography sx={{ fontSize: 14, color: 'inherit' }}>·</Typography>
                      <UploaderMention uploader={current.uploader} size={20} />
                    </>
                  )}
                </Box>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                  <Tooltip title={prev ? `Previous: ${prev.info?.title || 'Untitled'}` : ''}>
                    <span>
                      <Button
                        variant="outlined"
                        size="small"
                        startIcon={<SkipPreviousIcon />}
                        disabled={!prev}
                        onClick={() => prev && play(prev.id)}
                        sx={actionButtonSx}
                      >
                        Previous
                      </Button>
                    </span>
                  </Tooltip>
                  <Tooltip title={next ? `Next: ${next.info?.title || 'Untitled'}` : ''}>
                    <span>
                      <Button
                        variant="outlined"
                        size="small"
                        endIcon={<SkipNextIcon />}
                        disabled={!next}
                        onClick={() => next && play(next.id)}
                        sx={actionButtonSx}
                      >
                        Next
                      </Button>
                    </span>
                  </Tooltip>
                  {/* A link to this video in the collection, which opens for whoever can
                    open the collection: never the video's own link, which would open it
                    for anyone. */}
                  <Tooltip title="Copy link to this video">
                    <IconButton
                      size="small"
                      onClick={() => {
                        copyToClipboard(
                          `${window.location.origin}/collections/${uuid}?v=${encodeURIComponent(current.id)}`,
                        )
                        setAlert({ open: true, type: 'info', message: 'Link copied to clipboard' })
                      }}
                      sx={{ color: '#FFFFFFB3', border: '1px solid #FFFFFF33', borderRadius: '8px' }}
                    >
                      <LinkIcon fontSize="small" />
                    </IconButton>
                  </Tooltip>
                </Box>
              </Box>
              {current.info?.description && (
                <Box sx={{ mt: 2, p: 2, borderRadius: '12px', bgcolor: '#FFFFFF0A', border: '1px solid #FFFFFF12' }}>
                  <Typography sx={{ fontSize: 14, color: '#FFFFFFCC', lineHeight: 1.6, whiteSpace: 'pre-line' }}>
                    {current.info.description}
                  </Typography>
                </Box>
              )}
            </Box>
            </Box>

            <Box
              sx={{
                mt: 3,
                pt: 2,
                borderTop: '1px solid #FFFFFF14',
                px: 1,
                [PAGE_SM]: { px: 0 },
                [PAGE_MD]: { mt: 4 },
                [PAGE_WIDE]: {
                  mt: 0,
                  px: 0.5,
                  pt: 1.5,
                  position: 'sticky',
                  top: 24,
                  display: 'flex',
                  flexDirection: 'column',
                  maxHeight: 'max(360px, calc(100vh - 48px))',
                  border: '1px solid #FFFFFF14',
                  borderRadius: '12px',
                  bgcolor: '#FFFFFF08',
                  overflow: 'hidden',
                },
              }}
            >
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 1 }}>
                <Tooltip title="Back to the collection">
                  <IconButton size="small" onClick={() => setSearchParams({})} sx={{ color: '#FFFFFFB3', ml: -0.5 }}>
                    <ArrowBackIcon fontSize="small" />
                  </IconButton>
                </Tooltip>
                <Box sx={{ flex: 1, minWidth: 0 }}>
                  <Typography
                    noWrap
                    onClick={() => setSearchParams({})}
                    sx={{
                      fontWeight: 800,
                      fontSize: 16,
                      [PAGE_SM]: { fontSize: 18 },
                      color: 'white',
                      cursor: 'pointer',
                      '&:hover': { textDecoration: 'underline' },
                    }}
                  >
                    {collection.title}
                  </Typography>
                  <Typography sx={{ fontSize: 13, color: '#FFFFFF80' }}>
                    {position ? `${position} / ${playable.length}` : pluralVideos(playable.length)}
                    {watchedCount > 0 && ` · ${watchedCount} watched`}
                  </Typography>
                </Box>
                <FormControlLabel
                  control={<Switch size="small" checked={autoplay} onChange={(e) => setAutoplay(e.target.checked)} />}
                  label={<Typography sx={{ fontSize: 13, color: '#FFFFFFB3', ml: 1 }}>Autoplay</Typography>}
                  sx={{ mr: 0 }}
                />
              </Box>
              <Box sx={{ px: 1, py: 1.5 }}>
                <ListControls
                  filter={filter}
                  onFilter={setFilter}
                  order={order}
                  onOrder={setOrder}
                  hideWatched={hideWatched}
                  onHideWatched={setHideWatched}
                  inPlayer
                />
              </Box>
              {visible.length === 0 ? (
                emptyList('inline')
              ) : (
                <Box
                  ref={listRef}
                  sx={{
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 0.5,
                    [PAGE_WIDE]: { flex: 1, minHeight: 0, overflowY: 'auto', px: 0.5, pb: 1 },
                  }}
                >
                  {visible.map((video, i) => (
                    <CollectionVideoRow
                      key={video.id}
                      uuid={uuid}
                      video={video}
                      index={order === 'default' && !needle ? ordered.indexOf(video) : i}
                      inPlayer
                      nowPlaying={video.id === current.id}
                      progress={progressById[video.id]}
                      access={collection.access}
                      onClick={video.available === false ? undefined : () => play(video.id)}
                      onMenu={(anchor) => setMenu({ anchor, video })}
                    />
                  ))}
                </Box>
              )}
            </Box>
          </Box>
        </Box>
      </>
    )
  }

  // ---- The collection page: header, controls, and one column of videos -----
  const firstVisible = visible.find((v) => v.available !== false) || playable[0]
  return (
    <>
      {shared}
      <Box sx={pageContainer}>
        <Box sx={{ position: 'relative', overflow: 'hidden' }}>
          {/* The picture, blurred, fading out into the page so no edge shows
            whatever the theme's background is. */}
          <Box
            sx={{
              position: 'absolute',
              inset: 0,
              maskImage: 'linear-gradient(180deg, #000 0%, #0008 55%, transparent 100%)',
              WebkitMaskImage: 'linear-gradient(180deg, #000 0%, #0008 55%, transparent 100%)',
            }}
          >
            <Box
              sx={{
                position: 'absolute',
                inset: 0,
                background: thumb ? `url(${thumb}) center / cover` : placeholderGradient(collection.uuid),
                filter: 'blur(40px) saturate(1.2)',
                transform: 'scale(1.2)',
                opacity: 0.3,
              }}
            />
          </Box>
          <Box
            sx={{
              position: 'relative',
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'flex-start',
              gap: 2,
              px: 2,
              pt: 3,
              pb: 3,
              maxWidth: 1200,
              mx: 'auto',
              [PAGE_SM]: { flexDirection: 'row', alignItems: 'center', gap: 3, px: 3 },
              [PAGE_MD]: { px: 4, pt: 5 },
            }}
          >
            <Box
              sx={{
                width: 160,
                [PAGE_SM]: { width: 220 },
                [PAGE_MD]: { width: 260 },
                flexShrink: 0,
                aspectRatio: '4 / 3',
                borderRadius: '14px',
                overflow: 'hidden',
                border: '1px solid #FFFFFF26',
                boxShadow: '0 16px 48px #000000AA',
                background: thumb ? `url(${thumb}) center / cover` : placeholderGradient(collection.uuid),
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              {!thumb && <CollectionsBookmarkIcon sx={{ fontSize: 56, color: '#FFFFFF40' }} />}
            </Box>
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Typography
                sx={{
                  fontSize: 12,
                  fontWeight: 700,
                  letterSpacing: '0.12em',
                  textTransform: 'uppercase',
                  color: '#FFFFFF99',
                }}
              >
                Collection
              </Typography>
              <Typography
                sx={{
                  fontWeight: 900,
                  fontSize: 26,
                  [PAGE_SM]: { fontSize: 34 },
                  [PAGE_MD]: { fontSize: 40 },
                  lineHeight: 1.1,
                  letterSpacing: '-0.03em',
                  color: 'white',
                  mt: 0.5,
                  wordBreak: 'break-word',
                }}
              >
                {collection.title}
              </Typography>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 1, flexWrap: 'wrap', color: '#FFFFFFB3' }}>
                <Box sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5 }}>
                  <AccessIcon sx={{ fontSize: 16 }} />
                  <Typography sx={{ fontSize: 14, color: 'inherit' }}>{accessLabel(collection)}</Typography>
                </Box>
                <Typography sx={{ fontSize: 14, color: 'inherit' }}>·</Typography>
                <Typography sx={{ fontSize: 14, color: 'inherit' }}>{pluralVideos(playable.length)}</Typography>
                {watchedCount > 0 && (
                  <>
                    <Typography sx={{ fontSize: 14, color: 'inherit' }}>·</Typography>
                    <Box
                      sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5, color: 'white', fontSize: 14 }}
                      title={`${watchedCount} of ${playable.length} watched`}
                    >
                      <CheckCircleOutlineIcon sx={{ fontSize: 16 }} />
                      {allWatched ? 'All watched' : `${watchedCount} of ${playable.length} watched`}
                    </Box>
                  </>
                )}
                {totalDuration && (
                  <>
                    <Typography sx={{ fontSize: 14, color: 'inherit' }}>·</Typography>
                    <Typography sx={{ fontSize: 14, color: 'inherit' }}>{totalDuration}</Typography>
                  </>
                )}
                {collection.creator && (
                  <>
                    <Typography sx={{ fontSize: 14, color: 'inherit' }}>·</Typography>
                    <UploaderMention uploader={collection.creator} size={20} />
                  </>
                )}
              </Box>
              {collection.description && (
                <Typography
                  sx={{
                    fontSize: 14,
                    color: '#FFFFFFCC',
                    lineHeight: 1.6,
                    mt: 1.5,
                    whiteSpace: 'pre-line',
                    maxWidth: 760,
                  }}
                >
                  {collection.description}
                </Typography>
              )}
              <Box sx={{ display: 'flex', gap: 1, mt: 2.5, flexWrap: 'wrap' }}>
                {resumeVideo ? (
                  <>
                    <Button
                      variant="contained"
                      startIcon={<PlayArrowRoundedIcon />}
                      onClick={() => play(resumeVideo.id)}
                      sx={{
                        borderRadius: '8px',
                        textTransform: 'none',
                        fontWeight: 700,
                        bgcolor: 'white',
                        color: '#041223',
                        '&:hover': { bgcolor: '#FFFFFFDD' },
                        maxWidth: 360,
                      }}
                    >
                      <Box component="span" sx={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {progressById[resumeVideo.id]?.fraction > 0 ? 'Continue' : 'Next up'}:{' '}
                        {resumeVideo.info?.title || 'Untitled'}
                      </Box>
                    </Button>
                    {playable[0] && playable[0].id !== resumeVideo.id && (
                      <Button
                        variant="outlined"
                        startIcon={<ReplayIcon />}
                        onClick={() => play(playable[0].id)}
                        sx={actionButtonSx}
                      >
                        Start from the beginning
                      </Button>
                    )}
                  </>
                ) : (
                  <Button
                    variant="contained"
                    startIcon={allWatched ? <ReplayIcon /> : <PlayArrowRoundedIcon />}
                    disabled={!firstVisible}
                    onClick={() => firstVisible && play(allWatched ? playable[0].id : firstVisible.id)}
                    sx={{
                      borderRadius: '8px',
                      textTransform: 'none',
                      fontWeight: 700,
                      bgcolor: 'white',
                      color: '#041223',
                      '&:hover': { bgcolor: '#FFFFFFDD' },
                    }}
                  >
                    {allWatched ? 'Watch again' : 'Play'}
                  </Button>
                )}
                <Tooltip title="Copy collection link">
                  <IconButton
                    onClick={copyCollectionLink}
                    sx={{ color: 'white', border: '1px solid #FFFFFF33', borderRadius: '8px' }}
                  >
                    <LinkIcon fontSize="small" />
                  </IconButton>
                </Tooltip>
                {canManage && (
                  <>
                    <Button
                      variant="outlined"
                      startIcon={<AddIcon />}
                      onClick={() => setAddOpen(true)}
                      sx={actionButtonSx}
                    >
                      Add videos
                    </Button>
                    {canUpload && uploadCardRef && (
                      <Button
                        variant="outlined"
                        startIcon={<FileUploadIcon />}
                        onClick={() => fileInputRef.current?.click()}
                        sx={actionButtonSx}
                      >
                        Upload
                      </Button>
                    )}
                    <Button
                      variant="outlined"
                      startIcon={<EditIcon />}
                      onClick={() => setEditOpen(true)}
                      sx={actionButtonSx}
                    >
                      Edit
                    </Button>
                  </>
                )}
              </Box>
            </Box>
          </Box>
        </Box>

        <Box sx={{ maxWidth: 1200, mx: 'auto', px: 1, py: 2, [PAGE_SM]: { px: 2 }, [PAGE_MD]: { px: 3 } }}>
          {arranging ? (
            <Box
              sx={{
                display: 'flex',
                alignItems: 'center',
                gap: 1,
                flexWrap: 'wrap',
                px: 1,
                py: 1.5,
                mb: 1,
                borderRadius: '10px',
                bgcolor: '#3399FF14',
                border: '1px solid #3399FF44',
              }}
            >
              <Typography sx={{ flex: 1, minWidth: 200, fontSize: 14, color: 'white' }}>
                Drag videos by their handle into the order you want.
              </Typography>
              {collection.manual_order && (
                <Button
                  size="small"
                  onClick={resetToDateOrder}
                  disabled={savingOrder}
                  sx={{ ...actionButtonSx, border: 'none' }}
                >
                  Reset to date order
                </Button>
              )}
              <Button
                size="small"
                onClick={() => setArranging(false)}
                disabled={savingOrder}
                sx={{ ...actionButtonSx, border: 'none' }}
              >
                Cancel
              </Button>
              <Button
                size="small"
                variant="contained"
                onClick={saveArrangement}
                disabled={savingOrder}
                sx={{
                  borderRadius: '8px',
                  textTransform: 'none',
                  bgcolor: '#3399FF',
                  '&:hover': { bgcolor: '#1976D2' },
                }}
              >
                {savingOrder ? 'Saving…' : 'Save order'}
              </Button>
            </Box>
          ) : (
            videos.length > 0 && (
              <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', px: 1, py: 1 }}>
                <Box sx={{ flex: 1, minWidth: 260 }}>
                  <ListControls
                    filter={filter}
                    onFilter={setFilter}
                    order={order}
                    onOrder={setOrder}
                    hideWatched={hideWatched}
                    onHideWatched={setHideWatched}
                  />
                </Box>
                {canManage && videos.length > 1 && (
                  <Button
                    variant="outlined"
                    size="small"
                    startIcon={<SwapVertIcon />}
                    onClick={startArranging}
                    sx={{ ...actionButtonSx, height: CONTROL_HEIGHT, borderRadius: CONTROL_RADIUS }}
                  >
                    Arrange
                  </Button>
                )}
              </Box>
            )
          )}

          {videos.length === 0 ? (
            <EmptyState
              icon={CollectionsBookmarkIcon}
              title="This collection is empty"
              description={
                canManage
                  ? `Add videos from your library${canUpload ? ' or upload new ones straight into it' : ''}.`
                  : 'Videos added to this collection show up here.'
              }
              primaryAction={canManage && { label: 'Add videos', icon: AddIcon, onClick: () => setAddOpen(true) }}
              secondaryAction={
                canManage &&
                canUpload &&
                uploadCardRef && { label: 'Upload', icon: FileUploadIcon, onClick: () => fileInputRef.current?.click() }
              }
            />
          ) : arranging ? (
            <Reorder.Group
              axis="y"
              values={arrangeIds}
              onReorder={setArrangeIds}
              as="div"
              style={{ display: 'flex', flexDirection: 'column', gap: 4 }}
            >
              {arrangeIds.map((id, i) => {
                const video = videos.find((v) => v.id === id)
                return video ? (
                  <ArrangeRow key={id} uuid={uuid} video={video} index={i} access={collection.access} />
                ) : null
              })}
            </Reorder.Group>
          ) : visible.length === 0 ? (
            emptyList('page')
          ) : (
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.5 }}>
              {visible.map((video, i) => (
                <CollectionVideoRow
                  key={video.id}
                  uuid={uuid}
                  video={video}
                  index={order === 'default' && !needle ? ordered.indexOf(video) : i}
                  progress={progressById[video.id]}
                  access={collection.access}
                  onClick={video.available === false ? undefined : () => play(video.id)}
                  onMenu={(anchor) => setMenu({ anchor, video })}
                />
              ))}
            </Box>
          )}
        </Box>
      </Box>
    </>
  )
}

export default CollectionView
