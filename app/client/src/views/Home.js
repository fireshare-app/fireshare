import React from 'react'
import ReactDOM from 'react-dom'
import { Box, ToggleButton, ToggleButtonGroup, Typography, useMediaQuery, useTheme } from '@mui/material'
import Select from 'react-select'
import sortOptionLabel from '../components/ui/SortLabel'
import CompactVideoCard from '../components/cards/CompactVideoCard'
import MasonryImageCard from '../components/cards/MasonryImageCard'
import Waterfall from '../components/cards/Waterfall'
import VideoModal from '../components/modal/VideoModal'
import ImageModal from '../components/modal/ImageModal'
import { applyImageUpdate, applyVideoModalUpdate } from '../common/utils'
import { useRestoredTick } from '../common/trash'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import LibraryEmptyState from '../components/ui/LibraryEmptyState'
import { NoResults } from '../components/ui/EmptyState'
import SnackbarAlert from '../components/alert/SnackbarAlert'
import ToolbarFilterMenu from '../components/nav/ToolbarFilterMenu'
import { VideoService, ImageService } from '../services'
import { folderSelectTheme } from '../common/reactSelectThemes'
import {
  SORT_OPTIONS,
  PRIVACY_OPTIONS,
  SORT_SELECT_WIDTH,
  PRIVACY_SELECT_WIDTH,
  TAG_SELECT_WIDTH,
} from '../common/constants'
import { mediaSearch } from '../common/mediaSearch'
import TagFilter, { hasAllTags, useTagFilter } from '../components/nav/TagFilter'

const TYPE_OPTIONS = [
  { value: 'all', label: 'All' },
  { value: 'video', label: 'Videos' },
  { value: 'image', label: 'Photos' },
]

// The moment a piece of media is "from": when a clip was recorded when the
// filename says so, otherwise when it appeared; an image's created_at already
// prefers the capture date from its metadata.
const dateOf = (item) => {
  const raw = item.type === 'video' ? item.item.recorded_at || item.item.created_at : item.item.created_at
  return raw ? new Date(raw) : null
}

const dayKey = (date) =>
  date ? `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}` : 'undated'

function dayLabel(date) {
  if (!date) return 'No date'
  const now = new Date()
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const startOfDay = new Date(date.getFullYear(), date.getMonth(), date.getDate())
  const daysAgo = Math.round((startOfToday - startOfDay) / 86400000)
  if (daysAgo === 0) return 'Today'
  if (daysAgo === 1) return 'Yesterday'
  if (daysAgo > 1 && daysAgo < 7) {
    return date.toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' })
  }
  if (date.getFullYear() === now.getFullYear()) {
    return date.toLocaleDateString('en-US', { month: 'long', day: 'numeric' })
  }
  return date.toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric' })
}

const countLabel = (items) => {
  const videos = items.filter((i) => i.type === 'video').length
  const photos = items.length - videos
  return [
    videos > 0 && `${videos} ${videos === 1 ? 'video' : 'videos'}`,
    photos > 0 && `${photos} ${photos === 1 ? 'photo' : 'photos'}`,
  ]
    .filter(Boolean)
    .join(' · ')
}

const Home = ({ authenticated, can, searchText, cardSize, uploadTick }) => {
  const [videos, setVideos] = React.useState([])
  const [images, setImages] = React.useState([])
  const [ownUploadsOnly, setOwnUploadsOnly] = React.useState(false)
  const [loading, setLoading] = React.useState(true)
  const [alert, setAlert] = React.useState({ open: false })
  const [typeFilter, setTypeFilter] = React.useState(TYPE_OPTIONS[0])
  const [sortOrder, setSortOrder] = React.useState(SORT_OPTIONS[0])
  const [privacyFilter, setPrivacyFilter] = React.useState(PRIVACY_OPTIONS[0])
  const [toolbarTarget, setToolbarTarget] = React.useState(null)
  const [videoModal, setVideoModal] = React.useState({ open: false, id: null })
  const [modalImage, setModalImage] = React.useState(null)
  const [modalImageEdit, setModalImageEdit] = React.useState(false)
  const countRef = React.useRef(0)
  const theme = useTheme()
  const isMobile = useMediaQuery(theme.breakpoints.down('sm'))

  React.useEffect(() => {
    setToolbarTarget(document.getElementById('navbar-toolbar-extra'))
  }, [])

  const restoredTick = useRestoredTick()
  const fetchAll = React.useCallback(async () => {
    const videoReq = authenticated ? VideoService.getHomeVideos() : VideoService.getPublicVideos()
    const imageReq = authenticated ? ImageService.getHomeImages() : ImageService.getPublicImages()
    const [videoRes, imageRes] = await Promise.allSettled([videoReq, imageReq])
    if (videoRes.status === 'rejected' && imageRes.status === 'rejected') {
      const err = videoRes.reason
      throw new Error(typeof err?.response?.data === 'string' ? err.response.data : 'Unknown Error')
    }
    const fulfilled = [videoRes, imageRes].filter((res) => res.status === 'fulfilled')
    return {
      videos: videoRes.status === 'fulfilled' ? videoRes.value.data.videos || [] : [],
      images: imageRes.status === 'fulfilled' ? imageRes.value.data.images || [] : [],
      ownUploadsOnly: fulfilled.some((res) => res.value.data.own_uploads_only),
    }
  }, [authenticated])

  React.useEffect(() => {
    let cancelled = false
    setLoading(true)
    fetchAll()
      .then(({ videos: v, images: i, ownUploadsOnly: own }) => {
        if (cancelled) return
        setVideos(v)
        setImages(i)
        setOwnUploadsOnly(own)
        setLoading(false)
      })
      .catch((err) => {
        if (cancelled) return
        setLoading(false)
        setAlert({ open: true, type: 'error', message: err.message })
      })
    return () => {
      cancelled = true
    }
  }, [fetchAll, restoredTick])

  // An upload is indexed by a background process, so the new file is not in
  // the database when the upload response arrives. Poll until the count grows.
  React.useEffect(() => {
    if (!uploadTick) return
    countRef.current = videos.length + images.length
    let attempts = 0
    const interval = setInterval(() => {
      attempts++
      fetchAll()
        .then(({ videos: v, images: i, ownUploadsOnly: own }) => {
          if (v.length + i.length > countRef.current || attempts >= 8) {
            clearInterval(interval)
            setVideos(v)
            setImages(i)
            setOwnUploadsOnly(own)
          }
        })
        .catch(() => {
          if (attempts >= 8) clearInterval(interval)
        })
    }, 2000)
    return () => clearInterval(interval)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [uploadTick])

  const items = React.useMemo(
    () => [
      ...videos.map((v) => ({ type: 'video', item: v })),
      ...images.map((i) => ({ type: 'image', item: i })),
    ],
    [videos, images],
  )

  const allMedia = React.useMemo(() => items.map((item) => item.item), [items])
  const { options: tagOptions, selected: tagFilter, setSelected: handleTagChange } = useTagFilter(allMedia)

  const displayItems = React.useMemo(() => {
    const matches = mediaSearch(searchText)

    const filtered = items.filter((item) => {
      if (typeFilter.value !== 'all' && item.type !== typeFilter.value) return false
      if (privacyFilter.value !== 'all' && item.item.info?.private !== (privacyFilter.value === 'private')) return false
      return hasAllTags(item.item, tagFilter) && matches(item.item)
    })

    return filtered.sort((a, b) => {
      switch (sortOrder.value) {
        case 'most_views':
          return (b.item.view_count || 0) - (a.item.view_count || 0)
        case 'least_views':
          return (a.item.view_count || 0) - (b.item.view_count || 0)
        case 'name_asc':
        case 'name_desc': {
          const cmp = (a.item.info?.title || '').toLowerCase().localeCompare((b.item.info?.title || '').toLowerCase())
          return sortOrder.value === 'name_asc' ? cmp : -cmp
        }
        default: {
          const dateA = dateOf(a) || new Date(0)
          const dateB = dateOf(b) || new Date(0)
          return sortOrder.value === 'newest' ? dateB - dateA : dateA - dateB
        }
      }
    })
  }, [items, searchText, typeFilter, privacyFilter, sortOrder, tagFilter])

  // Day headers only make sense on a chronological sort. Sorted by views or
  // name the feed is one continuous waterfall.
  const groups = React.useMemo(() => {
    if (sortOrder.value !== 'newest' && sortOrder.value !== 'oldest') {
      return displayItems.length ? [{ key: 'all', label: null, items: displayItems }] : []
    }
    const out = []
    let current = null
    displayItems.forEach((item) => {
      const date = dateOf(item)
      const key = dayKey(date)
      if (!current || current.key !== key) {
        current = { key, label: dayLabel(date), items: [] }
        out.push(current)
      }
      current.items.push(item)
    })
    return out
  }, [displayItems, sortOrder])

  const videoList = React.useMemo(() => displayItems.filter((i) => i.type === 'video').map((i) => i.item), [displayItems])
  const imageList = React.useMemo(() => displayItems.filter((i) => i.type === 'image').map((i) => i.item), [displayItems])

  const handleAlert = React.useCallback((a) => setAlert(a), [])
  const openVideo = React.useCallback((id) => setVideoModal({ open: true, id }), [])
  const openImage = React.useCallback((image, options) => {
    setModalImage(image)
    setModalImageEdit(Boolean(options?.edit))
  }, [])
  const removeVideo = React.useCallback((id) => setVideos((prev) => prev.filter((v) => v.video_id !== id)), [])
  const removeImage = React.useCallback((id) => setImages((prev) => prev.filter((i) => i.image_id !== id)), [])

  const handleVideoUpdate = (update) => {
    setVideos((prev) => prev.map((v) => applyVideoModalUpdate(v, update)))
  }

  const stepVideo = (direction) => {
    const index = videoList.findIndex((v) => v.video_id === videoModal.id)
    const next = videoList[index + direction]
    if (next) setVideoModal({ open: true, id: next.video_id })
  }

  const stepImage = (direction) => {
    setModalImage((current) => {
      if (!current) return current
      const index = imageList.findIndex((i) => i.image_id === current.image_id)
      return imageList[index + direction] || current
    })
  }

  const handleImageModalClose = (update) => {
    if (update && modalImage) {
      setImages((prev) =>
        prev.map((img) =>
          img.image_id !== modalImage.image_id
            ? img
            : applyImageUpdate(img, update),
        ),
      )
    }
    setModalImage(null)
  }

  const renderItem = (item) =>
    item.type === 'video' ? (
      <CompactVideoCard
        video={item.item}
        openVideoHandler={openVideo}
        alertHandler={handleAlert}
        authenticated={authenticated}
        onRemoveFromView={removeVideo}
        onUpdate={handleVideoUpdate}
      />
    ) : (
      <MasonryImageCard
        image={item.item}
        openImageHandler={openImage}
        alertHandler={handleAlert}
        authenticated={authenticated}
        onRemoveFromView={removeImage}
        showTypeIndicator
      />
    )

  const mobileFilters = [
    {
      key: 'type',
      label: 'Show',
      value: typeFilter,
      options: TYPE_OPTIONS,
      onChange: setTypeFilter,
      defaultValue: TYPE_OPTIONS[0].value,
    },
    tagOptions.length > 0 && {
      key: 'tags',
      label: 'Tags',
      value: tagFilter,
      render: <TagFilter options={tagOptions} value={tagFilter} onChange={handleTagChange} />,
    },
    {
      key: 'sort',
      label: 'Sort by',
      value: sortOrder,
      options: SORT_OPTIONS,
      onChange: setSortOrder,
      defaultValue: SORT_OPTIONS[0].value,
    },
    authenticated && {
      key: 'privacy',
      label: 'Visibility',
      value: privacyFilter,
      options: PRIVACY_OPTIONS,
      onChange: setPrivacyFilter,
      defaultValue: PRIVACY_OPTIONS[0].value,
    },
  ]

  return (
    <>
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert({ ...alert, open })}>
        {alert.message}
      </SnackbarAlert>
      {toolbarTarget &&
        ReactDOM.createPortal(
          <Box sx={{ display: 'flex', alignItems: 'center', gap: { xs: 0.5, sm: 1 }, flexWrap: 'nowrap', minWidth: 0 }}>
            {isMobile ? (
              <ToolbarFilterMenu filters={mobileFilters} />
            ) : (
              <>
                <ToggleButtonGroup
                  exclusive
                  size="small"
                  value={typeFilter.value}
                  onChange={(_, value) => value && setTypeFilter(TYPE_OPTIONS.find((o) => o.value === value))}
                  aria-label="Show"
                  sx={{ height: 38, flexShrink: 0, '& .MuiToggleButton-root': { px: 1.5, fontSize: 13, fontWeight: 600 } }}
                >
                  {TYPE_OPTIONS.map((o) => (
                    <ToggleButton key={o.value} value={o.value}>
                      {o.label}
                    </ToggleButton>
                  ))}
                </ToggleButtonGroup>
                {tagOptions.length > 0 && (
                  <Box sx={{ width: TAG_SELECT_WIDTH, flexShrink: 0 }}>
                    <TagFilter options={tagOptions} value={tagFilter} onChange={handleTagChange} />
                  </Box>
                )}
                <Box sx={{ minWidth: SORT_SELECT_WIDTH }}>
                  <Select
                    value={sortOrder}
                    options={SORT_OPTIONS}
                    formatOptionLabel={sortOptionLabel}
                    onChange={setSortOrder}
                    styles={folderSelectTheme}
                    menuPortalTarget={document.body}
                    menuPosition="fixed"
                    blurInputOnSelect
                    isSearchable={false}
                  />
                </Box>
                {authenticated && (
                  <Box sx={{ minWidth: PRIVACY_SELECT_WIDTH }}>
                    <Select
                      value={privacyFilter}
                      options={PRIVACY_OPTIONS}
                      onChange={setPrivacyFilter}
                      styles={folderSelectTheme}
                      menuPortalTarget={document.body}
                      menuPosition="fixed"
                      blurInputOnSelect
                      isSearchable={false}
                    />
                  </Box>
                )}
              </>
            )}
          </Box>,
          toolbarTarget,
        )}

      <VideoModal
        open={videoModal.open}
        onClose={() => setVideoModal({ open: false, id: null })}
        videoId={videoModal.id}
        feedView={!authenticated}
        authenticated={authenticated}
        updateCallback={handleVideoUpdate}
        onNext={() => stepVideo(1)}
        onPrev={() => stepVideo(-1)}
        onSuggestionSelect={(id) => setVideoModal({ open: true, id })}
      />
      <ImageModal
        open={Boolean(modalImage)}
        onClose={handleImageModalClose}
        image={modalImage}
        startInEditMode={modalImageEdit}
        alertHandler={setAlert}
        authenticated={authenticated}
        onNext={() => stepImage(1)}
        onPrev={() => stepImage(-1)}
      />

      {loading && <LoadingSpinner />}
      {!loading && (
        <Box sx={{ width: '100%' }}>
          {groups.length === 0 &&
            (items.length === 0 ? (
              <LibraryEmptyState kind="media" authenticated={authenticated} can={can} ownUploadsOnly={ownUploadsOnly} />
            ) : (
              <NoResults query={searchText} />
            ))}
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
            {groups.map((group) => (
              <Box key={group.key} component="section" sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                {group.label && (
                  <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1.25, px: { xs: 0.5, sm: 0 } }}>
                    <Typography component="h2" sx={{ m: 0, fontSize: 18, fontWeight: 700, color: '#E7EBF0' }}>
                      {group.label}
                    </Typography>
                    <Typography sx={{ fontSize: 13, color: '#B2BAC2' }}>{countLabel(group.items)}</Typography>
                  </Box>
                )}
                <Waterfall items={group.items} minColumn={cardSize} renderItem={renderItem} />
              </Box>
            ))}
          </Box>
        </Box>
      )}
    </>
  )
}

export default Home
