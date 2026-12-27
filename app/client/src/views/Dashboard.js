import React from 'react'
import ReactDOM from 'react-dom'
import {
  Box,
  Grid,
  useTheme,
  useMediaQuery,
} from '@mui/material'
import VideoCards from '../components/cards/VideoCards'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import LibraryEmptyState from '../components/ui/LibraryEmptyState'
import { NoResults } from '../components/ui/EmptyState'
import { VideoService } from '../services'
import { useRestoredTick } from '../common/trash'
import Select from 'react-select'
import sortOptionLabel from '../components/ui/SortLabel'
import SnackbarAlert from '../components/alert/SnackbarAlert'

import { folderSelectTheme as selectFolderTheme } from '../common/reactSelectThemes'
import MarqueeSingleValue, { MarqueeOption } from '../components/ui/MarqueeSingleValue'
import ToolbarFilterMenu from '../components/nav/ToolbarFilterMenu'
import MediaSelectionToolbar from '../components/selection/MediaSelectionToolbar'
import { useMediaSelection } from '../components/selection/useSelection'
import {
  SORT_OPTIONS,
  PRIVACY_OPTIONS,
  SORT_SELECT_WIDTH,
  PRIVACY_SELECT_WIDTH,
  TAG_SELECT_WIDTH,
  SELECTING_HIDES_FILTERS,
} from '../common/constants'
import { mediaSearch } from '../common/mediaSearch'
import TagFilter, { hasAllTags, useTagFilter } from '../components/nav/TagFilter'

const Dashboard = ({
  authenticated,
  can,
  searchText,
  cardSize,
  selectedFolder,
  onFolderChange,
  onFoldersLoaded,
  showFolderDropdown,
  uploadTick,
}) => {
  const [videos, setVideos] = React.useState([])
  const filteredVideos = React.useMemo(() => videos.filter(mediaSearch(searchText)), [videos, searchText])
  const [folderList, setFolderList] = React.useState([])
  const [loading, setLoading] = React.useState(true)
  const [dateSortOrder, setDateSortOrder] = React.useState(SORT_OPTIONS?.[0] || { value: 'newest', label: 'Newest' })
  const [privacyFilter, setPrivacyFilter] = React.useState(PRIVACY_OPTIONS[0])

  const [alert, setAlert] = React.useState({ open: false })

  const [prevCardSize, setPrevCardSize] = React.useState(cardSize)

  const [refreshKey, setRefreshKey] = React.useState(0)
  const [toolbarTarget, setToolbarTarget] = React.useState(null)
  const { options: tagOptions, selected: tagFilter, setSelected: handleTagChange } = useTagFilter(videos)
  const theme = useTheme()
  const selectingHidesFilters = useMediaQuery(SELECTING_HIDES_FILTERS)
  const isMobile = useMediaQuery(theme.breakpoints.down('sm'))

  if (cardSize !== prevCardSize) {
    setPrevCardSize(cardSize)
  }

  function fetchVideos() {
    const fetchFn = authenticated ? VideoService.getVideos() : VideoService.getPublicVideos()
    fetchFn
      .then((res) => {
        setVideos(res.data.videos)
        const tfolders = []
        res.data.videos.forEach((v) => {
          const split = v.path
            .split('/')
            .slice(0, -1)
            .filter((f) => f !== '')
          if (split.length > 0 && !tfolders.includes(split[0])) {
            tfolders.push(split[0])
          }
        })
        tfolders.sort((a, b) => (a.toLowerCase() > b.toLowerCase() ? 1 : -1)).unshift('All Videos')
        if (onFoldersLoaded) onFoldersLoaded(tfolders)
        setFolderList(tfolders)
        setLoading(false)
      })
      .catch((err) => {
        setLoading(false)
        setAlert({
          open: true,
          type: 'error',
          message: typeof err.response?.data === 'string' ? err.response.data : 'Unknown Error',
        })
        console.log(err)
      })
  }

  const videoCountRef = React.useRef(0)
  const restoredTick = useRestoredTick()

  React.useEffect(() => {
    fetchVideos()
    // eslint-disable-next-line
  }, [restoredTick])

  React.useEffect(() => {
    if (uploadTick === 0) return
    // scan-video runs as a background subprocess so the video isn't in the DB
    // immediately when the upload HTTP response returns. Poll until the count grows.
    videoCountRef.current = videos.length
    let attempts = 0
    const interval = setInterval(() => {
      attempts++
      const fetchFn = authenticated ? VideoService.getVideos() : VideoService.getPublicVideos()
      fetchFn.then((res) => {
        const fetched = res.data.videos
        if (fetched.length > videoCountRef.current || attempts >= 8) {
          clearInterval(interval)
          setVideos(fetched)
          const tfolders = []
          fetched.forEach((v) => {
            const split = v.path
              .split('/')
              .slice(0, -1)
              .filter((f) => f !== '')
            if (split.length > 0 && !tfolders.includes(split[0])) tfolders.push(split[0])
          })
          tfolders.sort((a, b) => (a.toLowerCase() > b.toLowerCase() ? 1 : -1)).unshift('All Videos')
          if (onFoldersLoaded) onFoldersLoaded(tfolders)
          setFolderList(tfolders)
        }
      })
    }, 2000)
    return () => clearInterval(interval)
    // eslint-disable-next-line
  }, [uploadTick])

  React.useEffect(() => {
    setToolbarTarget(document.getElementById('navbar-toolbar-extra'))
  }, [])

  // Use folder from Navbar props (falls back to All Videos)
  const folder = selectedFolder || { value: 'All Videos', label: 'All Videos' }

  // Get the filtered videos based on folder selection
  const displayVideos = React.useMemo(() => {
    const folderFiltered =
      folder.value === 'All Videos'
        ? filteredVideos
        : filteredVideos.filter(
            (v) => 
              v.path
                .split('/')
                .slice(0, -1)
                .filter((f) => f !== '')[0] === folder.value,
          )

    return folderFiltered.filter(
      (v) =>
        (privacyFilter.value === 'all' || v.info?.private === (privacyFilter.value === 'private')) &&
        hasAllTags(v, tagFilter),
    )
  }, [filteredVideos, folder, privacyFilter, tagFilter])

  // Sort videos by recorded date or views
  const sortedVideos = React.useMemo(() => {
    if (!displayVideos) return []

    return [...displayVideos].sort((a, b) => {
      if (dateSortOrder.value === 'most_views') {
        return (b.view_count || 0) - (a.view_count || 0)
      } else if (dateSortOrder.value === 'least_views') {
        return (a.view_count || 0) - (b.view_count || 0)
      } else if (dateSortOrder.value === 'name_asc' || dateSortOrder.value === 'name_desc') {
        const nameA = (a.info?.title || '').toLowerCase()
        const nameB = (b.info?.title || '').toLowerCase()
        const cmp = nameA.localeCompare(nameB)
        return dateSortOrder.value === 'name_asc' ? cmp : -cmp
      } else {
        const dateA = a.recorded_at ? new Date(a.recorded_at) : new Date(0)
        const dateB = b.recorded_at ? new Date(b.recorded_at) : new Date(0)
        return dateSortOrder.value === 'newest' ? dateB - dateA : dateA - dateB
      }
    })
  }, [displayVideos, dateSortOrder])

  const selection = useMediaSelection(
    React.useMemo(() => sortedVideos.map((item) => ({ type: 'video', item })), [sortedVideos]),
  )

  // Load what was changed, and have the cards read their game and tags again.
  const handleSelectionChanged = () => {
    fetchVideos()
    setRefreshKey((k) => k + 1)
  }

  // Same filters the desktop toolbar shows inline, described for the collapsed
  // mobile menu. The defaults drive the "filters are active" dot on the button.
  const mobileFilters = [
    showFolderDropdown &&
      folderList.length > 1 && {
        key: 'folder',
        label: 'Folder',
        value: selectedFolder,
        options: folderList.map((f) => ({ value: f, label: f })),
        onChange: onFolderChange,
        defaultValue: 'All Videos',
        selectProps: { components: { SingleValue: MarqueeSingleValue, Option: MarqueeOption } },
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
      value: dateSortOrder,
      options: SORT_OPTIONS,
      onChange: setDateSortOrder,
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
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'nowrap', minWidth: 0 }}>
            {!(selection.active && selectingHidesFilters) &&
              (isMobile ? (
                <ToolbarFilterMenu filters={mobileFilters} />
              ) : (
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexShrink: 0 }}>
                  {showFolderDropdown && folderList.length > 1 && (
                    <Box sx={{ minWidth: 150, maxWidth: 200, flexShrink: 0 }}>
                      <Select
                        value={selectedFolder}
                        options={folderList.map((f) => ({ value: f, label: f }))}
                        onChange={onFolderChange}
                        styles={selectFolderTheme}
                        menuPortalTarget={document.body}
                        menuPosition="fixed"
                        blurInputOnSelect
                        isSearchable={false}
                        components={{ SingleValue: MarqueeSingleValue, Option: MarqueeOption }}
                      />
                    </Box>
                  )}
                  {tagOptions.length > 0 && (
                    <Box sx={{ width: TAG_SELECT_WIDTH, flexShrink: 0 }}>
                      <TagFilter options={tagOptions} value={tagFilter} onChange={handleTagChange} />
                    </Box>
                  )}
                  <Box sx={{ minWidth: SORT_SELECT_WIDTH }}>
                    <Select
                      value={dateSortOrder}
                      options={SORT_OPTIONS}
                      formatOptionLabel={sortOptionLabel}
                      onChange={setDateSortOrder}
                      styles={selectFolderTheme}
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
                        styles={selectFolderTheme}
                        menuPortalTarget={document.body}
                        menuPosition="fixed"
                        blurInputOnSelect
                        isSearchable={false}
                      />
                    </Box>
                  )}
                </Box>
              ))}
            {authenticated && (
              <MediaSelectionToolbar
                selection={selection}
                videos={videos}
                can={can}
                alertHandler={setAlert}
                onChanged={handleSelectionChanged}
              />
            )}
          </Box>,
          toolbarTarget,
        )}
      <Box>
        <Grid container item justifyContent="center">
          <Grid item xs={12}>
            <Box>
              <Box>
                {loading && <LoadingSpinner />}
                {!loading && (
                  <VideoCards
                    key={refreshKey}
                    videos={sortedVideos}
                    authenticated={authenticated}
                    feedView={!authenticated}
                    size={cardSize}
                    editMode={selection.active}
                    selectedVideos={selection.videoIds}
                    onVideoSelect={authenticated ? selection.toggleVideo : undefined}
                    emptyState={
                      videos.length === 0 ? (
                        <LibraryEmptyState kind="video" authenticated={authenticated} can={can} />
                      ) : (
                        <NoResults query={searchText} />
                      )
                    }
                  />
                )}
              </Box>
            </Box>
          </Grid>
        </Grid>
      </Box>
    </>
  )
}

export default Dashboard
