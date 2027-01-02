import React from 'react'
import ReactDOM from 'react-dom'
import { Box, Typography, useMediaQuery, useTheme } from '@mui/material'
import { useParams } from 'react-router-dom'
import Select from 'react-select'
import sortOptionLabel from '../components/ui/SortLabel'
import { TagService } from '../services'
import { useRestoredTick } from '../common/trash'
import { getImageUrl } from '../common/utils'
import MediaGrid, { listMedia } from '../components/cards/MediaGrid'
import MediaSelectionToolbar from '../components/selection/MediaSelectionToolbar'
import { useMediaSelection } from '../components/selection/useSelection'
import SnackbarAlert from '../components/alert/SnackbarAlert'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import EmptyState, { NoResults } from '../components/ui/EmptyState'
import LocalOfferIcon from '@mui/icons-material/LocalOffer'
import { SORT_OPTIONS, SORT_SELECT_WIDTH } from '../common/constants'
import { folderSelectTheme } from '../common/reactSelectThemes'

const BANNER_SLIDES = 6

const TagVideos = ({ cardSize, authenticated, can, searchText }) => {
  const { tagId } = useParams()
  const theme = useTheme()
  const isMdDown = useMediaQuery(theme.breakpoints.down('md'))
  const [videos, setVideos] = React.useState([])
  const [images, setImages] = React.useState([])
  const [tag, setTag] = React.useState(null)
  const [loading, setLoading] = React.useState(true)
  const [alert, setAlert] = React.useState({ open: false })
  const [sortOrder, setSortOrder] = React.useState(SORT_OPTIONS?.[0] || { value: 'newest', label: 'Newest' })
  const [toolbarTarget, setToolbarTarget] = React.useState(null)
  const [currentSlide, setCurrentSlide] = React.useState(0)
  const slideRefs = React.useRef([])

  const media = React.useMemo(
    () => listMedia(videos, images, sortOrder, searchText),
    [videos, images, sortOrder, searchText],
  )
  const selection = useMediaSelection(media)

  const [mediaTick, setMediaTick] = React.useState(0)
  const restoredTick = useRestoredTick()

  React.useEffect(() => {
    Promise.all([TagService.getTags(), TagService.getTagVideos(tagId), TagService.getTagImages(tagId)])
      .then(([tagsRes, videosRes, imagesRes]) => {
        const foundTag = tagsRes.data.find((t) => t.id === parseInt(tagId))
        setTag(foundTag || null)
        setVideos(videosRes.data || [])
        setImages(imagesRes.data || [])
        setLoading(false)
      })
      .catch((err) => {
        console.error('Error fetching tag media:', err)
        setLoading(false)
      })
  }, [tagId, mediaTick, restoredTick])

  React.useEffect(() => {
    setToolbarTarget(document.getElementById('navbar-toolbar-extra'))
  }, [])

  // What cycles behind the tag's name: its videos' previews, then images while there
  // is room.
  const slides = React.useMemo(
    () =>
      [
        ...videos
          .filter((v) => (v.info?.duration || 0) >= 5)
          .map((v) => ({ type: 'video', src: `/api/video/poster?id=${v.video_id}&animated=true` })),
        ...images.map((img) => ({ type: 'image', src: getImageUrl(img.image_id) })),
      ].slice(0, BANNER_SLIDES),
    [videos, images],
  )

  React.useEffect(() => {
    setCurrentSlide(0)
    if (slides.length <= 1) return
    const timer = setInterval(() => {
      setCurrentSlide((i) => (i + 1) % slides.length)
    }, 3000)
    return () => clearInterval(timer)
  }, [slides.length])

  React.useEffect(() => {
    slideRefs.current.forEach((el) => {
      el?.play?.().catch(() => {})
    })
  }, [slides])

  if (loading) return <LoadingSpinner />

  const color = tag?.color || 'rgb(var(--fs-accent-strong))'

  return (
    <>
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert({ ...alert, open })}>
        {alert.message}
      </SnackbarAlert>
      {toolbarTarget &&
        ReactDOM.createPortal(
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'nowrap', minWidth: 0 }}>
            {!(selection.active && isMdDown) && (
              <Box sx={{ minWidth: SORT_SELECT_WIDTH, flexShrink: 0 }}>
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
            )}
            {authenticated && (
              <MediaSelectionToolbar
                selection={selection}
                videos={videos}
                images={images}
                can={can}
                alertHandler={setAlert}
                onChanged={() => setMediaTick((t) => t + 1)}
              />
            )}
          </Box>,
          toolbarTarget,
        )}
      <Box>
      {/* Tag hero banner */}
      <Box
        sx={{
          position: 'relative',
          width: '100%',
          height: 200,
          overflow: 'hidden',
          mb: 3,
          bgcolor: 'rgb(var(--fs-card))',
        }}
      >
        {/* Videos and images cycling in the background */}
        {slides.map(({ type, src }, i) => (
          <Box
            key={src}
            component={type === 'video' ? 'video' : 'img'}
            ref={(el) => {
              slideRefs.current[i] = el
            }}
            src={src}
            {...(type === 'video'
              ? {
                  autoPlay: true,
                  muted: true,
                  loop: true,
                  playsInline: true,
                  onLoadedMetadata: (e) => {
                    e.target.currentTime = (e.target.duration / slides.length) * i
                  },
                }
              : {
                  alt: '',
                  onError: (e) => {
                    e.currentTarget.style.display = 'none'
                  },
                })}
            sx={{
              position: 'absolute',
              inset: 0,
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              opacity: i === currentSlide ? 0.45 : 0,
              transition: 'opacity 1.5s ease',
              pointerEvents: 'none',
            }}
          />
        ))}

        <Box
          sx={{
            position: 'absolute',
            inset: 0,
            background: 'linear-gradient(to top, #00000066 0%, transparent 60%)',
            pointerEvents: 'none',
          }}
        />

        {/* Solid color multiply overlay */}
        <Box
          sx={{
            position: 'absolute',
            inset: 0,
            bgcolor: color,
            mixBlendMode: 'multiply',
            opacity: 1,
            pointerEvents: 'none',
          }}
        />

        {/* Tag name - bottom left */}
        <Box
          sx={{
            position: 'relative',
            height: '100%',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'center',
            alignItems: 'flex-start',
            px: 3,
          }}
        >
          <Typography
            sx={{
              fontSize: 11,
              fontWeight: 700,
              color: '#999',
              letterSpacing: 1.5,
              textTransform: 'uppercase',
              mb: 0.5,
            }}
          >
            Tag
          </Typography>
          <Typography
            sx={{
              fontWeight: 800,
              fontSize: { xs: 36, sm: 52 },
              color: 'rgb(var(--fs-text))',
              letterSpacing: '-0.5px',
              lineHeight: 1,
              fontFamily: '"Montserrat",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif',
            }}
          >
            {(tag?.name || 'Tag').replace(/_/g, ' ')}
          </Typography>
        </Box>
      </Box>

      <Box sx={{ p: 3 }}>
        {media.length === 0 ? (
          videos.length + images.length === 0 ? (
            <EmptyState
              icon={LocalOfferIcon}
              title="Nothing with this tag"
              description={`Add the ${(tag?.name || 'tag').replace(/_/g, ' ')} tag to a video or image and it shows up here.`}
            />
          ) : (
            <NoResults query={searchText} />
          )
        ) : (
          <MediaGrid
            media={media}
            cardSize={cardSize}
            authenticated={authenticated}
            selection={authenticated ? selection : undefined}
            setVideos={setVideos}
            setImages={setImages}
            alertHandler={setAlert}
          />
        )}
      </Box>
      </Box>
    </>
  )
}

export default TagVideos
