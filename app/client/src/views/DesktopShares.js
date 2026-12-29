import React from 'react'
import ReactDOM from 'react-dom'
import { Box } from '@mui/material'
import ForumOutlinedIcon from '@mui/icons-material/ForumOutlined'
import MediaGrid from '../components/cards/MediaGrid'
import ShareTile from '../components/cards/ShareTile'
import MediaSelectionToolbar from '../components/selection/MediaSelectionToolbar'
import { mediaId, useMediaSelection } from '../components/selection/useSelection'
import EmptyState, { NoResults } from '../components/ui/EmptyState'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import { Segmented, SETTINGS_COLORS as C, parseUtc } from '../components/settings/SettingsUI'
import { countItems, deleteMedia, showToast, useRestoredTick } from '../common/trash'
import { loadUiConfig } from '../common/uiConfig'
import { getSetting, mediaTitle, uploadErrorReason } from '../common/utils'
import { LibraryService } from '../services'
import NotFound from './NotFound'

const say = ({ type, message }) => showToast({ severity: type, message })

const dayOf = (date, now) => {
  const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate())
  const ago = Math.round((midnight(now) - midnight(date)) / 86400000)
  if (ago === 0) return 'Today'
  if (ago === 1) return 'Yesterday'
  return date.toLocaleDateString(undefined, {
    weekday: ago < 7 ? 'long' : undefined,
    month: 'long',
    day: 'numeric',
    year: date.getFullYear() === now.getFullYear() ? undefined : 'numeric',
  })
}

/** [[day, media]] for media in the order they were shared. */
const byDay = (media) => {
  const now = new Date()
  const days = new Map()
  for (const m of media) {
    const day = m.shared ? dayOf(m.shared, now) : 'Earlier'
    if (!days.has(day)) days.set(day, [])
    days.get(day).push(m)
  }
  return [...days]
}

/** What was shared in the desktop app's chats only, which the other pages leave out, for an
    administrator to look through, add to the library or delete. */
function Shares({ can, searchText }) {
  const [videos, setVideos] = React.useState(null)
  const [images, setImages] = React.useState([])
  const [error, setError] = React.useState(null)
  const [kind, setKind] = React.useState('all')
  const [toolbar, setToolbar] = React.useState(null)
  const restoredTick = useRestoredTick()

  const load = React.useCallback(async () => {
    try {
      const { data } = await LibraryService.desktopShares()
      setVideos(data.videos)
      setImages(data.images)
      setError(null)
    } catch (err) {
      setError(uploadErrorReason(err) || 'They could not be loaded.')
    }
  }, [])
  React.useEffect(() => {
    load()
  }, [load, restoredTick])
  React.useEffect(() => setToolbar(document.getElementById('navbar-toolbar-extra')), [])

  const query = (searchText || '').trim().toLowerCase()
  const media = React.useMemo(() => {
    const of = (type, items) => (kind === 'all' || kind === type ? items : []).map((item) => ({ type, item, shared: parseUtc(item.created_at) }))
    return [...of('video', videos || []), ...of('image', images)]
      .filter(({ item }) => !query || [mediaTitle(item), item.uploader?.name, item.uploader?.username].some((t) => t?.toLowerCase().includes(query)))
      .sort((a, b) => (b.shared || 0) - (a.shared || 0))
  }, [videos, images, kind, query])
  const selection = useMediaSelection(media)

  const drop = (ids) => {
    setVideos((prev) => prev.filter((v) => !ids.has(v.video_id)))
    setImages((prev) => prev.filter((i) => !ids.has(i.image_id)))
  }

  const showInLibrary = async (items) => {
    let added
    try {
      added = new Set(await LibraryService.showInLibrary(items))
    } catch (err) {
      showToast({ severity: 'error', message: uploadErrorReason(err) || 'Nothing was added to the library. Try again.' })
      // One kind may have been added before the other failed.
      load()
      return false
    }
    drop(added)
    const there = items.filter((i) => added.has(i.id))
    if (there.length < items.length) {
      showToast({ severity: 'error', message: `Couldn’t add ${countItems(items.filter((i) => !added.has(i.id)))} to the library.` })
      return false
    }
    showToast({
      message: `${there.length === 1 ? `“${there[0].title}” is` : `${countItems(there)} are`} in the library now.`,
      action: { label: 'View', to: there.some((i) => i.type === 'video') ? '/videos' : '/images' },
    })
    return true
  }

  const remove = async (item) => {
    const gone = await deleteMedia([item])
    if (gone.length > 0) drop(new Set(gone.map((i) => i.id)))
  }

  if (error)
    return (
      <EmptyState
        framed={false}
        icon={ForumOutlinedIcon}
        title="Couldn’t open Desktop Shares"
        description={error}
        primaryAction={{ label: 'Try again', onClick: load }}
      />
    )
  if (!videos) return <LoadingSpinner />

  const total = videos.length + images.length
  return (
    <Box sx={{ px: { xs: 2, sm: 0 }, color: '#fff' }}>
      {toolbar &&
        total > 0 &&
        ReactDOM.createPortal(
          <MediaSelectionToolbar
            selection={selection}
            videos={videos}
            images={images}
            can={can}
            alertHandler={say}
            onChanged={load}
            onShowInLibrary={showInLibrary}
          />,
          toolbar,
        )}
      <Box sx={{ display: 'flex', alignItems: { xs: 'flex-start', md: 'center' }, flexDirection: { xs: 'column', md: 'row' }, gap: '14px', mb: '22px' }}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Box component="h1" sx={{ m: 0, fontSize: 22, fontWeight: 800, letterSpacing: '-0.02em', lineHeight: 1.25 }}>
            Desktop Shares
          </Box>
          <Box sx={{ fontSize: 13.5, color: C.faint, mt: '3px', lineHeight: 1.5 }}>
            Posted in the desktop app’s chats, and kept out of Home, Videos and Images.
          </Box>
        </Box>
        {total > 0 && (
          <Segmented
            label="Show"
            value={kind}
            onChange={(next) => {
              selection.stop()
              setKind(next)
            }}
            options={[
              { value: 'all', label: 'All', count: total },
              { value: 'video', label: 'Videos', count: videos.length },
              { value: 'image', label: 'Images', count: images.length },
            ]}
          />
        )}
      </Box>
      {media.length > 0 ? (
        <MediaGrid media={media} authenticated setVideos={setVideos} setImages={setImages} alertHandler={say}>
          {(shown, { openVideo, openImage }) =>
            byDay(shown).map(([day, group]) => (
              <Box component="section" key={day} aria-label={day} sx={{ mb: '28px' }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: '12px', mb: '12px' }}>
                  <Box component="h2" sx={{ m: 0, fontSize: 12.5, fontWeight: 700, color: C.muted, whiteSpace: 'nowrap' }}>
                    {day}
                  </Box>
                  <Box sx={{ flex: 1, height: '1px', bgcolor: C.rowBorder }} />
                </Box>
                <Box
                  sx={{
                    display: 'grid',
                    gridTemplateColumns: { xs: 'repeat(2, minmax(0, 1fr))', sm: 'repeat(auto-fill, minmax(190px, 1fr))' },
                    gap: { xs: '16px 10px', sm: '20px 14px' },
                  }}
                >
                  {group.map((m) => {
                    const id = mediaId(m)
                    const video = m.type === 'video'
                    const one = { type: m.type, id, title: mediaTitle(m.item), chatOnly: true }
                    return (
                      <ShareTile
                        key={`${m.type}:${id}`}
                        media={m}
                        onOpen={() => (video ? openVideo(id) : openImage(m.item))}
                        onShowInLibrary={() => showInLibrary([one])}
                        onDelete={() => remove(one)}
                        onSelect={(shiftKey) => (video ? selection.toggleVideo : selection.toggleImage)(id, shiftKey)}
                        selecting={selection.active}
                        selected={(video ? selection.videoIds : selection.imageIds).has(id)}
                        alertHandler={say}
                      />
                    )
                  })}
                </Box>
              </Box>
            ))
          }
        </MediaGrid>
      ) : query && total > 0 ? (
        <NoResults query={searchText} />
      ) : (
        <Box sx={{ py: { xs: 6, sm: 10 } }}>
          <EmptyState
            framed={false}
            icon={ForumOutlinedIcon}
            title={total === 0 ? 'Nothing shared yet' : `No ${kind}s here`}
            description="What people post in the desktop app’s chats shows up here, unless they chose to put it on the website too."
          />
        </Box>
      )}
    </Box>
  )
}

/** For administrators, on a server with the desktop app's rooms on. To anyone else, and
    without rooms, there is no such page. */
export default function DesktopShares({ authenticated, isAdmin, ...props }) {
  const [rooms, setRooms] = React.useState(null)
  React.useEffect(() => {
    let active = true
    loadUiConfig()
      .catch(() => getSetting('ui_config'))
      .then((config) => active && setRooms(config?.rooms_enabled === true))
    return () => {
      active = false
    }
  }, [])
  if (!authenticated || !isAdmin || rooms === false) return <NotFound />
  return rooms ? <Shares {...props} /> : <LoadingSpinner />
}
