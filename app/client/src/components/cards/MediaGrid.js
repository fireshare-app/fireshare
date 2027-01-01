import React from 'react'
import useStep, { imageIdOf, videoIdOf } from '../../common/useStep'
import { applyImageUpdate, applyVideoModalUpdate } from '../../common/utils'
import MediaViewer from '../modal/MediaViewer'
import CompactVideoCard from './CompactVideoCard'
import MasonryImageCard from './MasonryImageCard'
import Waterfall, { scrollerOf } from './Waterfall'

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
 * Videos and images together in one waterfall, with the modals they open in: a game's page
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
    const sentinel = sentinelRef.current
    if (!sentinel) return
    // Looked at again after each page: one that is still in view, as in a very large window,
    // would not be reported a second time.
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) setVisibleCount((prev) => (prev < media.length ? prev + PAGE_SIZE : prev))
      },
      { root: scrollerOf(sentinel), rootMargin: '1200px' },
    )
    observer.observe(sentinel)
    return () => observer.disconnect()
  }, [media.length, visibleCount])

  const videos = React.useMemo(() => media.filter((m) => m.type === 'video').map((m) => m.item), [media])
  const images = React.useMemo(() => media.filter((m) => m.type === 'image').map((m) => m.item), [media])

  const shown = React.useMemo(() => media.slice(0, visibleCount), [media, visibleCount])

  const videoAt = useStep(videos, videoIdOf, videoId)
  const imageAt = useStep(images, imageIdOf, image?.image_id)
  const stepVideo = (by) => {
    const next = videoAt(by)
    if (next) setVideoId(next.video_id)
  }
  const stepImage = (by) => setImage(imageAt(by) || image)

  const openImage = React.useCallback((opened, options) => {
    setImage(opened)
    setEditImage(Boolean(options?.edit))
  }, [])

  const updateVideo = React.useCallback(
    (update) => setVideos((prev) => prev.map((v) => applyVideoModalUpdate(v, update))),
    [setVideos],
  )
  const removeVideo = React.useCallback((id) => setVideos((prev) => prev.filter((v) => v.video_id !== id)), [setVideos])
  const removeImage = React.useCallback((id) => setImages((prev) => prev.filter((i) => i.image_id !== id)), [setImages])

  const updateImage = (id, change) =>
    setImages((prev) => prev.map((i) => (i.image_id === id ? applyImageUpdate(i, change) : i)))

  // Only changed by what the cards show, so that opening one draws none of them again.
  const selecting = selection?.active
  const { videoIds, imageIds, toggleVideo, toggleImage } = selection || {}
  const renderItem = React.useCallback(
    ({ type, item }) =>
      type === 'video' ? (
        <CompactVideoCard
          video={item}
          openVideoHandler={setVideoId}
          alertHandler={alertHandler}
          authenticated={authenticated}
          editMode={selecting}
          selected={videoIds?.has(item.video_id)}
          onSelect={toggleVideo}
          onRemoveFromView={removeVideo}
          onUpdate={updateVideo}
          removeOnMove={removeOnMove}
        />
      ) : (
        <MasonryImageCard
          image={item}
          openImageHandler={openImage}
          alertHandler={alertHandler}
          authenticated={authenticated}
          editMode={selecting}
          selected={imageIds?.has(item.image_id)}
          onSelect={toggleImage}
          onRemoveFromView={removeImage}
          showTypeIndicator
        />
      ),
    [
      alertHandler,
      authenticated,
      selecting,
      videoIds,
      imageIds,
      toggleVideo,
      toggleImage,
      removeVideo,
      removeImage,
      updateVideo,
      openImage,
      removeOnMove,
    ],
  )

  return (
    <>
      <MediaViewer
        videoId={videoId}
        videos={videos}
        image={image}
        startInEditMode={editImage}
        authenticated={authenticated}
        onClose={() => {
          setVideoId(null)
          setImage(null)
        }}
        onStep={videoId ? stepVideo : stepImage}
        onVideoUpdate={updateVideo}
        onImageUpdate={updateImage}
      />
      {children ? (
        children(shown, { openVideo: setVideoId, openImage })
      ) : (
        <Waterfall items={shown} minColumn={cardSize} renderItem={renderItem} />
      )}
      <div ref={sentinelRef} style={{ height: 1 }} />
    </>
  )
}

export default MediaGrid
