import React from 'react'
import ReactDOM from 'react-dom'
import _ from 'lodash'
import { Box, ToggleButton, ToggleButtonGroup, useMediaQuery, useTheme } from '@mui/material'
import Select from 'react-select'
import sortOptionLabel from '../components/ui/SortLabel'
import CompactVideoCard from '../components/cards/CompactVideoCard'
import MasonryImageCard from '../components/cards/MasonryImageCard'
import { cardPictureUrl } from '../components/cards/CardPicture'
import DateCard, {
  DATE_CARD_HEIGHT,
  dateCardRatio,
  dateCardStyle,
  dateColor,
  dayKey,
} from '../components/cards/DateCard'
import Spotlight from '../components/cards/Spotlight'
import Waterfall from '../components/cards/Waterfall'
import MediaViewer from '../components/modal/MediaViewer'
import { applyImageUpdate, applyVideoModalUpdate } from '../common/utils'
import { useRestoredTick } from '../common/trash'
import { keepList, lastList, mergeList } from '../common/lastLists'
import useStartAtTop from '../common/useStartAtTop'
import useStep, { imageIdOf, videoIdOf } from '../common/useStep'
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

const Home = ({ authenticated, can, searchText, cardSize, dateCards, homeLayout, uploadTick }) => {
  useStartAtTop()
  const page = authenticated ? 'home' : 'public-home'
  const [last] = React.useState(() => lastList(page))
  const [videos, setVideos] = React.useState(last?.videos || [])
  const [images, setImages] = React.useState(last?.images || [])
  const [ownUploadsOnly, setOwnUploadsOnly] = React.useState(Boolean(last?.ownUploadsOnly))
  const [loading, setLoading] = React.useState(!last)
  const [alert, setAlert] = React.useState({ open: false })
  const [typeFilter, setTypeFilter] = React.useState(TYPE_OPTIONS[0])
  const [sortOrder, setSortOrder] = React.useState(SORT_OPTIONS[0])
  const [privacyFilter, setPrivacyFilter] = React.useState(PRIVACY_OPTIONS[0])
  const [toolbarTarget, setToolbarTarget] = React.useState(null)
  const [videoModal, setVideoModal] = React.useState({ open: false, id: null })
  const [modalImage, setModalImage] = React.useState(null)
  const [modalImageEdit, setModalImageEdit] = React.useState(false)
  const [columnCount, setColumnCount] = React.useState(0)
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

  const showFetched = React.useCallback(({ videos: v, images: i, ownUploadsOnly: own }) => {
    setVideos((prev) => mergeList(prev, v, videoIdOf, _.isEqual))
    setImages((prev) => mergeList(prev, i, imageIdOf, _.isEqual))
    setOwnUploadsOnly(own)
  }, [])

  React.useEffect(() => {
    let cancelled = false
    setLoading(!lastList(page))
    fetchAll()
      .then((fetched) => {
        if (cancelled) return
        showFetched(fetched)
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
  }, [fetchAll, showFetched, page, restoredTick])

  React.useEffect(() => {
    if (!loading) keepList(page, { videos, images, ownUploadsOnly })
  }, [loading, page, videos, images, ownUploadsOnly])

  // An upload is indexed by a background process, so the new file is not in
  // the database when the upload response arrives. Poll until the count grows.
  React.useEffect(() => {
    if (!uploadTick) return
    countRef.current = videos.length + images.length
    let attempts = 0
    const interval = setInterval(() => {
      attempts++
      fetchAll()
        .then((fetched) => {
          if (fetched.videos.length + fetched.images.length > countRef.current || attempts >= 8) {
            clearInterval(interval)
            showFetched(fetched)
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

  // In the order of their dates, each day starts with a card of its own. Sorted by views or
  // name there are no days.
  const dateStyle = dateCardStyle(dateCards)
  const sectioned = homeLayout === 'sections'
  const { entries, groups } = React.useMemo(() => {
    if (sortOrder.value !== 'newest' && sortOrder.value !== 'oldest') {
      return { entries: displayItems, groups: new Set() }
    }
    const days = []
    displayItems.forEach((item) => {
      const date = dateOf(item)
      const key = dayKey(date)
      if (days[days.length - 1]?.key !== key) days.push({ key, date, items: [] })
      days[days.length - 1].items.push(item)
    })
    const pictures = new Map(
      days.filter((day) => day.date).map(({ key, items: [{ type, item }] }) => [
        key,
        cardPictureUrl(type, type === 'video' ? item.video_id : item.image_id),
      ]),
    )
    return {
      groups: new Set(days.map((day) => day.key)),
      entries: days.flatMap(({ key, date, items: ofDay }, i) => [
        {
          type: 'date',
          key: `date:${key}`,
          group: key,
          ratio: (columns) => dateCardRatio(dateStyle, columns === 1),
          maxHeight: DATE_CARD_HEIGHT,
          date,
          items: ofDay,
          days: pictures,
          // From the oldest on, so that a new day leaves the others theirs.
          color: dateColor(sortOrder.value === 'newest' ? days.length - 1 - i : i),
        },
        ...ofDay.map((item) => ({ ...item, group: key })),
      ]),
    }
  }, [displayItems, sortOrder, dateStyle])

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

  const handleVideoUpdate = React.useCallback(
    (update) => setVideos((prev) => prev.map((v) => applyVideoModalUpdate(v, update))),
    [],
  )

  const videoAt = useStep(videoList, videoIdOf, videoModal.id)
  const imageAt = useStep(imageList, imageIdOf, modalImage?.image_id)
  const stepVideo = (by) => {
    const next = videoAt(by)
    if (next) setVideoModal({ open: true, id: next.video_id })
  }
  const stepImage = (by) => setModalImage(imageAt(by) || modalImage)

  const handleImageUpdate = (id, change) => {
    setImages((prev) => prev.map((img) => (img.image_id === id ? applyImageUpdate(img, change) : img)))
  }

  // Only changed by what the cards show, so that opening one draws none of them again.
  const renderItem = React.useCallback(
    (item, columns) =>
      item.type === 'date' ? (
        <DateCard
          style={dateStyle}
          date={item.date}
          items={item.items}
          days={item.days}
          color={item.color}
          across={columns === 1}
          group={sectioned ? undefined : item.group}
        />
      ) : item.type === 'video' ? (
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
      ),
    [authenticated, handleAlert, handleVideoUpdate, dateStyle, openImage, openVideo, removeImage, removeVideo, sectioned],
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

      <MediaViewer
        videoId={videoModal.id}
        videos={videoList}
        image={modalImage}
        startInEditMode={modalImageEdit}
        authenticated={authenticated}
        onClose={() => {
          setVideoModal({ open: false, id: null })
          setModalImage(null)
        }}
        onStep={videoModal.id ? stepVideo : stepImage}
        onVideoUpdate={handleVideoUpdate}
        onImageUpdate={handleImageUpdate}
      />

      {loading && <LoadingSpinner />}
      {!loading && (
        <Box sx={{ width: '100%' }}>
          {entries.length === 0 &&
            (items.length === 0 ? (
              <LibraryEmptyState kind="media" authenticated={authenticated} can={can} ownUploadsOnly={ownUploadsOnly} />
            ) : (
              <NoResults query={searchText} />
            ))}
          {/* In one column, and in sections, it is plain which date a card comes under. */}
          <Spotlight groups={groups} off={columnCount === 1 || sectioned}>
            <Waterfall
              items={entries}
              minColumn={cardSize}
              renderItem={renderItem}
              onColumns={setColumnCount}
              sectioned={sectioned}
            />
          </Spotlight>
        </Box>
      )}
    </>
  )
}

export default Home
