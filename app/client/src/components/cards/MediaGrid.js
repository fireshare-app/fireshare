import React from 'react'
import { motion } from 'framer-motion'
import { Box } from '@mui/material'
import { applyImageUpdate, applyVideoModalUpdate } from '../../common/utils'
import ImageModal from '../modal/ImageModal'
import VideoModal from '../modal/VideoModal'
import CompactImageCard from './CompactImageCard'
import CompactVideoCard from './CompactVideoCard'

const PAGE_SIZE = 48

const titleOf = (item) => (item.info?.title || '').toLowerCase()

/**
 * Videos and images as the one list MediaGrid and useMediaSelection take: those whose
 * title has searchText in it, in the order of one of SORT_OPTIONS.
 */
export const listMedia = (videos, images, sortOrder, searchText) => {
  const query = (searchText || '').toLowerCase()
  const media = [
    ...videos.map((item) => ({ type: 'video', item, date: new Date(item.recorded_at || 0) })),
    ...images.map((item) => ({ type: 'image', item, date: new Date(item.created_at || 0) })),
  ].filter(({ item }) => titleOf(item).includes(query))
  const compare = {
    most_views: (a, b) => (b.item.view_count || 0) - (a.item.view_count || 0),
    least_views: (a, b) => (a.item.view_count || 0) - (b.item.view_count || 0),
    name_asc: (a, b) => titleOf(a.item).localeCompare(titleOf(b.item)),
    name_desc: (a, b) => titleOf(b.item).localeCompare(titleOf(a.item)),
    newest: (a, b) => b.date - a.date,
    oldest: (a, b) => a.date - b.date,
  }
  return media.sort(compare[sortOrder.value] || compare.oldest)
}

/**
 * Videos and images together in one grid, with the modals they open in: a game's page
 * and a tag's page.
 *
 * media: from listMedia, memoized.
 * selection: from useMediaSelection, or left out where nothing can be selected.
 * children: (media, { openVideo, openImage }) draws them, for a page with a layout of its own.
 * setVideos, setImages: the page's state setters, for edits and removals made here.
 */
const MediaGrid = ({
  media,
  cardSize,
  authenticated,
  selection,
  setVideos,
  setImages,
  alertHandler,
  removeOnMove = false,
  children,
}) => {
  const [videoId, setVideoId] = React.useState(null)
  const [image, setImage] = React.useState(null)
  const [editImage, setEditImage] = React.useState(false)
  const [visibleCount, setVisibleCount] = React.useState(PAGE_SIZE)
  const sentinelRef = React.useRef()

  React.useEffect(() => {
    setVisibleCount(PAGE_SIZE)
  }, [media])

  React.useEffect(() => {
    const sentinel = sentinelRef.current
    if (!sentinel) return
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) setVisibleCount((prev) => Math.min(prev + PAGE_SIZE, media.length))
      },
      { rootMargin: '400px' },
    )
    observer.observe(sentinel)
    return () => observer.disconnect()
  }, [media.length])

  const videos = React.useMemo(() => media.filter((m) => m.type === 'video').map((m) => m.item), [media])
  const images = React.useMemo(() => media.filter((m) => m.type === 'image').map((m) => m.item), [media])

  const stepVideo = (by) => {
    const next = videos[videos.findIndex((v) => v.video_id === videoId) + by]
    if (next) setVideoId(next.video_id)
  }

  const stepImage = React.useCallback(
    (by) => setImage((cur) => cur && (images[images.findIndex((i) => i.image_id === cur.image_id) + by] || cur)),
    [images],
  )
  const nextImage = React.useCallback(() => stepImage(1), [stepImage])
  const prevImage = React.useCallback(() => stepImage(-1), [stepImage])

  const openImage = React.useCallback((opened, options) => {
    setImage(opened)
    setEditImage(Boolean(options?.edit))
  }, [])

  const updateVideo = (update) => setVideos((prev) => prev.map((v) => applyVideoModalUpdate(v, update)))

  const closeImage = (update) => {
    if (update && image) {
      setImages((prev) => prev.map((i) => (i.image_id === image.image_id ? applyImageUpdate(i, update) : i)))
    }
    setImage(null)
  }

  return (
    <>
      <VideoModal
        open={Boolean(videoId)}
        onClose={() => setVideoId(null)}
        videoId={videoId}
        feedView={false}
        authenticated={authenticated}
        updateCallback={updateVideo}
        onSuggestionSelect={setVideoId}
        onNext={() => stepVideo(1)}
        onPrev={() => stepVideo(-1)}
      />
      <ImageModal
        open={Boolean(image)}
        onClose={closeImage}
        image={image}
        startInEditMode={editImage}
        alertHandler={alertHandler}
        authenticated={authenticated}
        onNext={nextImage}
        onPrev={prevImage}
      />
      {children?.(media.slice(0, visibleCount), { openVideo: setVideoId, openImage })}
      <Box
        sx={{
          display: 'grid',
          gridTemplateColumns: `repeat(auto-fill, minmax(min(100%, ${cardSize}px), 1fr))`,
          gap: 2,
        }}
      >
        {(children ? [] : media).slice(0, visibleCount).map(({ type, item }, index) => (
          <motion.div
            key={type === 'video' ? `v-${item.video_id}` : `i-${item.image_id}`}
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.3, delay: Math.min(index % PAGE_SIZE, 12) * 0.04 }}
          >
            {type === 'video' ? (
              <CompactVideoCard
                video={item}
                openVideoHandler={setVideoId}
                alertHandler={alertHandler}
                authenticated={authenticated}
                editMode={selection?.active}
                selected={selection?.videoIds.has(item.video_id)}
                onSelect={selection?.toggleVideo}
                onRemoveFromView={(id) => setVideos((prev) => prev.filter((v) => v.video_id !== id))}
                onUpdate={updateVideo}
                removeOnMove={removeOnMove}
                showTypeIndicator
              />
            ) : (
              <CompactImageCard
                image={item}
                openImageHandler={openImage}
                alertHandler={alertHandler}
                authenticated={authenticated}
                editMode={selection?.active}
                selected={selection?.imageIds.has(item.image_id)}
                onSelect={selection?.toggleImage}
                onRemoveFromView={(id) => setImages((prev) => prev.filter((i) => i.image_id !== id))}
                showTypeIndicator
              />
            )}
          </motion.div>
        ))}
      </Box>
      <div ref={sentinelRef} style={{ height: 1 }} />
    </>
  )
}

export default MediaGrid
