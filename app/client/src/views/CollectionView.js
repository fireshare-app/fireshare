import React from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Helmet } from 'react-helmet'
import Box from '@mui/material/Box'
import Menu from '@mui/material/Menu'
import MenuItem from '@mui/material/MenuItem'
import LinkIcon from '@mui/icons-material/Link'
import OpenInNewIcon from '@mui/icons-material/OpenInNew'
import RemoveCircleOutlineIcon from '@mui/icons-material/RemoveCircleOutline'
import CollectionsBookmarkIcon from '@mui/icons-material/CollectionsBookmark'
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline'
import RadioButtonUncheckedIcon from '@mui/icons-material/RadioButtonUnchecked'
import TaskAltIcon from '@mui/icons-material/TaskAlt'
import { CollectionService } from '../services'
import { copyToClipboard, getPublicWatchUrl } from '../common/utils'
import { loadUiConfig } from '../common/uiConfig'
import { useRestoredTick } from '../common/trash'
import { getCollectionPlace, getWatchState, saveCollectionPlace, setWatched } from '../common/videoProgress'
import NotFound from './NotFound'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import EmptyState, { NoResults } from '../components/ui/EmptyState'
import SnackbarAlert from '../components/alert/SnackbarAlert'
import { RegisterUploadCardContext } from '../components/utils/GlobalDragDropOverlay'
import { menuItemSx, menuPaperSx } from '../components/settings/SettingsUI'
import CollectionVideoRow, { videoDate } from '../components/collections/CollectionVideoRow'
import CollectionLockScreen from '../components/collections/CollectionLockScreen'
import CollectionDialog from '../components/collections/CollectionDialog'
import CollectionOverview from '../components/collections/CollectionOverview'
import { progressKey } from '../components/collections/CollectionPlayer'
import CollectionWatch from '../components/collections/CollectionWatch'
import AddVideosDialog from '../components/collections/AddVideosDialog'
import ListControls from '../components/collections/ListControls'
import { pageContainer } from '../components/collections/pageWidth'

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
  // How many comments a video has here, by its id, as its player last found: null where the
  // server has no comments at all.
  const [commentCounts, setCommentCounts] = React.useState({})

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
  // What is typed shows at once; a long list follows when there is time for it.
  const needle = React.useDeferredValue(filter).trim().toLowerCase()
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

  // Remember where the collection was left.
  const currentVideoId = current?.id
  React.useEffect(() => {
    if (!currentVideoId) return
    saveCollectionPlace(uuid, currentVideoId)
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
  const onCount = React.useCallback((id, count) => setCommentCounts((c) => ({ ...c, [id]: count })), [])
  const onUnlocked = React.useCallback((id) => setUnlockedIds((s) => new Set(s).add(id)), [])
  const onMenu = React.useCallback((anchor, video) => setMenu({ anchor, video }), [])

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

  // The collection's link, or the one to a video in it.
  const copyLink = (id) => {
    copyToClipboard(`${window.location.origin}/collections/${uuid}${id ? `?v=${encodeURIComponent(id)}` : ''}`)
    setAlert({ open: true, type: 'info', message: 'Link copied to clipboard' })
  }

  if (notFound) return <NotFound {...notFound} />
  if (lock) return <CollectionLockScreen reason={lock.reason} collection={lock.collection} onUnlocked={load} />
  if (!data) return <LoadingSpinner />

  // A withheld video (made private after it was added) can be added again, which
  // shows it to visitors once more. Only videos the server named by their own id
  // can be matched against the library: it tells only accounts that could find
  // them there anyway (see collection._reveals_video_id).
  const existingIds = new Set(videos.filter((v) => !v.withheld && v.video_id).map((v) => v.video_id))
  // The list can come up empty two ways once the collection has videos: the
  // filter matched nothing, or Hide watched hid everything already seen.
  const emptyList = () =>
    needle ? (
      <NoResults query={filter} variant="inline" />
    ) : (
      <EmptyState
        icon={TaskAltIcon}
        variant="inline"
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
      slotProps={{ paper: { sx: menuPaperSx } }}
    >
      {menu.video.available !== false && (
        <MenuItem
          sx={menuItemSx()}
          onClick={() => {
            const video = menu.video
            setMenu(null)
            markWatched(video, !isWatched(video))
          }}
        >
          {isWatched(menu.video) ? <RadioButtonUncheckedIcon /> : <CheckCircleOutlineIcon />}
          {isWatched(menu.video) ? 'Mark as unwatched' : 'Mark as watched'}
        </MenuItem>
      )}
      {/* The video's own page and link are only for those the server tells its own id:
        accounts that could find it in the library anyway. Everyone else has the
        collection's link, which is what they were given. */}
      {menu.video.video_id && (
        <MenuItem
          sx={menuItemSx()}
          onClick={() => {
            setMenu(null)
            navigate(`/watch/${menu.video.video_id}`)
          }}
        >
          <OpenInNewIcon />
          Open video page
        </MenuItem>
      )}
      {menu.video.video_id && (
        <MenuItem
          sx={menuItemSx()}
          onClick={() => {
            copyToClipboard(`${PURL}${menu.video.video_id}`)
            setAlert({ open: true, type: 'info', message: 'Video link copied to clipboard' })
            setMenu(null)
          }}
        >
          <LinkIcon />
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
          sx={menuItemSx(true)}
        >
          <RemoveCircleOutlineIcon />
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
          setCommentCounts({})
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

  const places = new Map(ordered.map((v, i) => [v.id, i]))
  const list =
    visible.length === 0 ? (
      emptyList()
    ) : (
      <div className="cl-list" ref={listRef}>
        {visible.map((video, i) => (
          <CollectionVideoRow
            key={video.id}
            uuid={uuid}
            video={video}
            index={order === 'default' && !needle ? places.get(video.id) : i}
            comments={commentCounts[video.id] ?? video.comment_count}
            nowPlaying={video.id === currentId}
            watched={progressById[video.id].watched}
            fraction={progressById[video.id].fraction}
            access={collection.access}
            onMenu={onMenu}
          />
        ))}
      </div>
    )
  const controls = (more) => (
    <ListControls
      filter={filter}
      onFilter={setFilter}
      order={order}
      onOrder={setOrder}
      hideWatched={hideWatched}
      onHideWatched={setHideWatched}
    >
      {more}
    </ListControls>
  )

  if (current) {
    const unlocked =
      authenticated || !current.info?.has_password || current.info?.session_unlocked || unlockedIds.has(current.id)
    return (
      <>
        {shared}
        <Box sx={pageContainer}>
          <CollectionWatch
            collection={collection}
            video={current}
            prev={prev}
            next={next}
            position={currentIndex >= 0 ? currentIndex + 1 : null}
            playable={playable}
            watchedCount={watchedCount}
            uiConfig={uiConfig}
            unlocked={unlocked}
            authenticated={authenticated}
            serverWatch={serverWatchOf(current)}
            onUnlocked={onUnlocked}
            onEnded={handleEnded}
            onPlay={play}
            onCopyLink={() => copyLink(current.id)}
            autoplay={autoplay}
            onAutoplay={setAutoplay}
            comments={current.id in commentCounts ? commentCounts[current.id] : current.comment_count}
            onCount={onCount}
            controls={controls}
            list={list}
          />
        </Box>
      </>
    )
  }

  const canUploadHere = canUpload && uploadCardRef
  return (
    <>
      {shared}
      <Box sx={pageContainer}>
        <CollectionOverview
          collection={collection}
          videos={videos}
          playable={playable}
          watchedCount={watchedCount}
          resume={resumeVideo && { video: resumeVideo, fraction: progressById[resumeVideo.id].fraction }}
          onPlay={play}
          onCopyLink={() => copyLink()}
          manage={{
            add: canManage ? () => setAddOpen(true) : null,
            upload: canUploadHere ? () => fileInputRef.current?.click() : null,
            edit: canManage ? () => setEditOpen(true) : null,
            arrange: canManage && videos.length > 1 ? startArranging : null,
          }}
          controls={controls}
          list={list}
          arranging={
            arranging && {
              ids: arrangeIds,
              saving: savingOrder,
              onChange: setArrangeIds,
              onSave: saveArrangement,
              onCancel: () => setArranging(false),
              onReset: resetToDateOrder,
            }
          }
        />
      </Box>
    </>
  )
}

export default CollectionView
