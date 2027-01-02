import React from 'react'
import ReactDOM from 'react-dom'
import _ from 'lodash'
import {
  Box,
  Grid,
  IconButton,
  useTheme,
  useMediaQuery,
} from '@mui/material'
import CasinoIcon from '@mui/icons-material/Casino'
import Select from 'react-select'
import sortOptionLabel from '../components/ui/SortLabel'
import ImageCards from '../components/cards/ImageCards'
import MediaViewer from '../components/modal/MediaViewer'
import { useRestoredTick } from '../common/trash'
import { keepList, lastList, mergeList } from '../common/lastLists'
import useStartAtTop from '../common/useStartAtTop'
import useStep, { imageIdOf } from '../common/useStep'
import { applyImageUpdate } from '../common/utils'
import { ImageService } from '../services'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import LibraryEmptyState from '../components/ui/LibraryEmptyState'
import { NoResults } from '../components/ui/EmptyState'
import SnackbarAlert from '../components/alert/SnackbarAlert'
import { folderSelectTheme as selectFolderTheme } from '../common/reactSelectThemes'
import MarqueeSingleValue, { MarqueeOption } from '../components/ui/MarqueeSingleValue'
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
import ToolbarFilterMenu from '../components/nav/ToolbarFilterMenu'
import MediaSelectionToolbar from '../components/selection/MediaSelectionToolbar'
import { useMediaSelection } from '../components/selection/useSelection'

// The folders at the top of the library that the images are in.
const foldersOf = (images) => {
  const folders = new Set(images.map((img) => img.path.split('/').slice(0, -1).find(Boolean)).filter(Boolean))
  return ['All Images', ...[...folders].sort((a, b) => (a.toLowerCase() > b.toLowerCase() ? 1 : -1))]
}

const ImageFeed = ({ authenticated, can, searchText, cardSize, selectedImageFolder, onImageFoldersLoaded, onImageFolderChange, showFolderDropdown, uploadTick }) => {
  useStartAtTop()
  const page = authenticated ? 'images' : 'public-images'
  const [last] = React.useState(() => lastList(page))
  const [images, setImages] = React.useState(last || [])
  const filteredImages = React.useMemo(() => images.filter(mediaSearch(searchText)), [images, searchText])
  const [loading, setLoading] = React.useState(!last)
  const imageCountRef = React.useRef(0)
  const [alert, setAlert] = React.useState({ open: false })
  const [modalImage, setModalImage] = React.useState(null)
  const [modalImageEdit, setModalImageEdit] = React.useState(false)
  const [sortOrder, setSortOrder] = React.useState(SORT_OPTIONS?.[0] || { value: 'newest', label: 'Newest' })
  const [privacyFilter, setPrivacyFilter] = React.useState(PRIVACY_OPTIONS[0])
  const [randomized, setRandomized] = React.useState(false)
  // Each image's place in the shuffled order, by id.
  const [shuffledPlaces, setShuffledPlaces] = React.useState(() => new Map())
  const [randomizeKey, setRandomizeKey] = React.useState(0)
  const [sortKey, setSortKey] = React.useState(0)
  const [imageFolderList, setImageFolderList] = React.useState(() => (last ? foldersOf(last) : []))
  const [toolbarTarget, setToolbarTarget] = React.useState(null)
  const { options: tagOptions, selected: tagFilter, setSelected: setTagFilter } = useTagFilter(images)

  const theme = useTheme()
  const selectingHidesFilters = useMediaQuery(SELECTING_HIDES_FILTERS)
  const isMobile = useMediaQuery(theme.breakpoints.down('sm'))

  React.useEffect(() => {
    setToolbarTarget(document.getElementById('navbar-toolbar-extra'))
  }, [])

  const restoredTick = useRestoredTick()

  const showFetched = (fetched) => {
    setImages((prev) => mergeList(prev, fetched, imageIdOf, _.isEqual))
    const folders = foldersOf(fetched)
    if (onImageFoldersLoaded) onImageFoldersLoaded(folders)
    setImageFolderList(folders)
  }

  React.useEffect(() => {
    if (!loading) keepList(page, images)
  }, [loading, page, images])

  function fetchImages() {
    const fetchFn = authenticated ? ImageService.getImages : ImageService.getPublicImages
    fetchFn()
      .then((res) => {
        showFetched(res.data.images)
        setLoading(false)
      })
      .catch((err) => {
        setLoading(false)
        setAlert({
          open: true,
          type: 'error',
          message: typeof err.response?.data === 'string' ? err.response.data : 'Unknown Error',
        })
      })
  }

  React.useEffect(() => {
    fetchImages()
    // eslint-disable-next-line
  }, [authenticated, restoredTick])

  React.useEffect(() => {
    if (uploadTick === 0) return
    imageCountRef.current = images.length
    let attempts = 0
    const interval = setInterval(() => {
      attempts++
      const fetchFn = authenticated ? ImageService.getImages : ImageService.getPublicImages
      fetchFn().then((res) => {
        const fetched = res.data.images
        if (fetched.length > imageCountRef.current || attempts >= 8) {
          clearInterval(interval)
          showFetched(fetched)
        }
      })
    }, 2000)
    return () => clearInterval(interval)
    // eslint-disable-next-line
  }, [uploadTick])

  const folder = selectedImageFolder || { value: 'All Images', label: 'All Images' }

  const prevFolderRef = React.useRef(folder.value)
  React.useEffect(() => {
    if (prevFolderRef.current !== folder.value) {
      prevFolderRef.current = folder.value
      setRandomizeKey((k) => k + 1)
      window.scrollTo({ top: 0 })
    }
  }, [folder.value])

  const displayImages = React.useMemo(() => {
    const folderFiltered =
      folder.value === 'All Images'
        ? filteredImages
        : filteredImages.filter(
            (img) =>
              img.path
                .split('/')
                .slice(0, -1)
                .filter((f) => f !== '')[0] === folder.value,
          )

    return folderFiltered.filter(
      (img) =>
        (privacyFilter.value === 'all' || img.info?.private === (privacyFilter.value === 'private')) &&
        hasAllTags(img, tagFilter),
    )
  }, [filteredImages, folder, privacyFilter, tagFilter])

  const sortedImages = React.useMemo(() => {
    if (!displayImages) return []
    return [...displayImages].sort((a, b) => {
      if (sortOrder.value === 'most_views') {
        return (b.view_count || 0) - (a.view_count || 0)
      } else if (sortOrder.value === 'least_views') {
        return (a.view_count || 0) - (b.view_count || 0)
      } else if (sortOrder.value === 'name_asc' || sortOrder.value === 'name_desc') {
        const nameA = (a.info?.title || '').toLowerCase()
        const nameB = (b.info?.title || '').toLowerCase()
        const cmp = nameA.localeCompare(nameB)
        return sortOrder.value === 'name_asc' ? cmp : -cmp
      } else {
        const dateA = a.created_at ? new Date(a.created_at) : new Date(0)
        const dateB = b.created_at ? new Date(b.created_at) : new Date(0)
        return sortOrder.value === 'newest' ? dateB - dateA : dateA - dateB
      }
    })
  }, [displayImages, sortOrder])

  // Shuffling only changes the order, so the search and filters go on applying. An
  // image that came since goes last.
  const finalImages = React.useMemo(() => {
    if (!randomized) return sortedImages
    const placeOf = (img) => shuffledPlaces.get(img.image_id) ?? shuffledPlaces.size
    return [...sortedImages].sort((a, b) => placeOf(a) - placeOf(b))
  }, [randomized, sortedImages, shuffledPlaces])

  const handleSortChange = (option) => {
    setSortOrder(option)
    setRandomized(false)
    setSortKey((k) => k + 1)
    window.scrollTo({ top: 0 })
  }

  const handleTagChange = (selected) => {
    setTagFilter(selected)
    setRandomized(false)
    setSortKey((k) => k + 1)
    window.scrollTo({ top: 0 })
  }

  const handlePrivacyChange = (option) => {
    setPrivacyFilter(option)
    setRandomized(false)
    setSortKey((k) => k + 1)
    window.scrollTo({ top: 0 })
  }

  // Same filters the desktop toolbar shows inline, described for the collapsed
  // mobile menu. The defaults drive the "filters are active" dot on the button.
  const mobileFilters = [
    showFolderDropdown &&
      imageFolderList.length > 1 && {
        key: 'folder',
        label: 'Folder',
        value: selectedImageFolder,
        options: imageFolderList.map((f) => ({ value: f, label: f })),
        onChange: onImageFolderChange,
        defaultValue: 'All Images',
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
      value: sortOrder,
      options: SORT_OPTIONS,
      onChange: handleSortChange,
      defaultValue: SORT_OPTIONS[0].value,
    },
    authenticated && {
      key: 'privacy',
      label: 'Visibility',
      value: privacyFilter,
      options: PRIVACY_OPTIONS,
      onChange: handlePrivacyChange,
      defaultValue: PRIVACY_OPTIONS[0].value,
    },
  ]

  const handleRandomize = () => {
    // All of them, for the ones a search or filter hides now to have a place later.
    const ids = images.map((img) => img.image_id)
    for (let i = ids.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1))
      ;[ids[i], ids[j]] = [ids[j], ids[i]]
    }
    setShuffledPlaces(new Map(ids.map((id, i) => [id, i])))
    setRandomized(true)
    setRandomizeKey((k) => k + 1)
    window.scrollTo({ top: 0 })
  }

  const handleImageOpen = React.useCallback((image, options) => {
    setModalImage(image)
    setModalImageEdit(Boolean(options?.edit))
  }, [])

  const selection = useMediaSelection(
    React.useMemo(() => finalImages.map((item) => ({ type: 'image', item })), [finalImages]),
  )

  const imageAt = useStep(finalImages, imageIdOf, modalImage?.image_id)
  const stepImage = (by) => setModalImage(imageAt(by) || modalImage)

  const handleImageUpdate = (id, change) => {
    setImages((prev) => prev.map((img) => (img.image_id === id ? applyImageUpdate(img, change) : img)))
  }

  return (
    <>
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert({ ...alert, open })}>
        {alert.message}
      </SnackbarAlert>
      {toolbarTarget &&
        ReactDOM.createPortal(
          <Box sx={{ display: 'flex', alignItems: 'center', gap: { xs: 0.5, sm: 1 }, flexWrap: 'nowrap', minWidth: 0 }}>
            {!(selection.active && selectingHidesFilters) && (
              <Box sx={{ display: 'flex', alignItems: 'center', gap: { xs: 0.5, sm: 1 }, flexShrink: 0 }}>
                {isMobile ? (
                  <ToolbarFilterMenu filters={mobileFilters} />
                ) : (
                  <>
                    {showFolderDropdown && imageFolderList.length > 1 && (
                      <Box sx={{ minWidth: 150, maxWidth: 200, flexShrink: 0 }}>
                        <Select
                          value={selectedImageFolder}
                          options={imageFolderList.map((f) => ({ value: f, label: f }))}
                          onChange={onImageFolderChange}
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
                        value={sortOrder}
                        options={SORT_OPTIONS}
                        formatOptionLabel={sortOptionLabel}
                        onChange={handleSortChange}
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
                          onChange={handlePrivacyChange}
                          styles={selectFolderTheme}
                          menuPortalTarget={document.body}
                          menuPosition="fixed"
                          blurInputOnSelect
                          isSearchable={false}
                        />
                      </Box>
                    )}
                  </>
                )}
                <IconButton
                  onClick={handleRandomize}
                  title="Randomize order"
                  sx={{
                    border: '1px solid',
                    borderColor: randomized ? 'rgb(var(--fs-tint, var(--fs-text)) / 0.333)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
                    borderRadius: '8px',
                    height: '38px',
                    width: '38px',
                    flexShrink: 0,
                    bgcolor: randomized ? 'rgb(var(--fs-tint, var(--fs-text)) / 0.094)' : 'transparent',
                    color: 'rgb(var(--fs-text) / 0.8)',
                    '&:hover': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)' },
                  }}
                >
                  <CasinoIcon fontSize="small" />
                </IconButton>
              </Box>
            )}
            {authenticated && (
              <MediaSelectionToolbar
                selection={selection}
                images={images}
                can={can}
                alertHandler={setAlert}
                onChanged={fetchImages}
              />
            )}
          </Box>,
          toolbarTarget,
        )}
      <MediaViewer
        image={modalImage}
        startInEditMode={modalImageEdit}
        authenticated={authenticated}
        onClose={() => setModalImage(null)}
        onStep={stepImage}
        onImageUpdate={handleImageUpdate}
      />
      <Box>
        <Grid container item justifyContent="center">
          <Grid item xs={12}>
            <Box>
              <Box>
                {loading && <LoadingSpinner />}
                {!loading && (
                  <ImageCards
                    key={`${randomizeKey}-${sortKey}`}
                    images={finalImages}
                    authenticated={authenticated}
                    feedView={!authenticated}
                    size={cardSize}
                    onImageOpen={handleImageOpen}
                    editMode={selection.active}
                    selectedImages={selection.imageIds}
                    onImageSelect={authenticated ? selection.toggleImage : undefined}
                    emptyState={
                      images.length === 0 ? (
                        <LibraryEmptyState kind="image" authenticated={authenticated} can={can} />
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

export default ImageFeed
