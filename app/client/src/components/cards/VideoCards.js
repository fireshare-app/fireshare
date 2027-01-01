import React from 'react'
import { Box } from '@mui/material'
import useStep, { videoIdOf } from '../../common/useStep'
import { applyVideoModalUpdate } from '../../common/utils'
import SnackbarAlert from '../alert/SnackbarAlert'
import MediaViewer from '../modal/MediaViewer'
import LibraryEmptyState from '../ui/LibraryEmptyState'
import CompactVideoCard from './CompactVideoCard'
import Waterfall, { scrollerOf } from './Waterfall'

const PAGE_SIZE = 48
const NONE = new Set()

const VideoCards = ({
  videos,
  loadingIcon = null,
  // What to show when there are no videos: each page knows whether that means an
  // empty library, an empty folder or a search with no hits.
  emptyState = null,
  authenticated,
  size,
  editMode = false,
  selectedVideos = NONE,
  onVideoSelect,
  removeOnMove = false,
  // Suppressed on a profile page, where every card has the same uploader and the
  // byline would just repeat the page's own heading.
  hideUploader = false,
}) => {
  const [vids, setVideos] = React.useState(videos)
  const [alert, setAlert] = React.useState({ open: false })
  const [videoModal, setVideoModal] = React.useState({
    open: false,
  })
  const [visibleCount, setVisibleCount] = React.useState(PAGE_SIZE)
  const sentinelRef = React.useRef()

  React.useEffect(() => {
    setVideos(videos || [])
  }, [videos])

  // None of these change, so that opening a video draws no card again.
  const openVideo = React.useCallback((id) => setVideoModal({ open: true, id }), [])

  const onModalClose = () => {
    setVideoModal({ open: false })
  }

  const handleUpdate = React.useCallback(
    (update) => setVideos((vs) => vs.map((v) => applyVideoModalUpdate(v, update))),
    [],
  )
  const handleDelete = React.useCallback((id) => setVideos((vs) => vs.filter((v) => v.video_id !== id)), [])

  React.useEffect(() => {
    const sentinel = sentinelRef.current
    if (!sentinel) return

    // Looked at again after each page: one that is still in view, as in a very large window,
    // would not be reported a second time.
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) setVisibleCount((prev) => (prev < vids.length ? prev + PAGE_SIZE : prev))
      },
      { root: scrollerOf(sentinel), rootMargin: '1200px' },
    )

    observer.observe(sentinel)
    return () => observer.disconnect()
  }, [vids.length, visibleCount])

  const shown = React.useMemo(
    () => (vids || []).slice(0, visibleCount).map((item) => ({ type: 'video', item })),
    [vids, visibleCount],
  )

  const renderItem = React.useCallback(
    ({ item: v }) => (
      <CompactVideoCard
        video={v}
        openVideoHandler={openVideo}
        alertHandler={setAlert}
        authenticated={authenticated}
        editMode={editMode}
        selected={selectedVideos.has(v.video_id)}
        onSelect={onVideoSelect}
        onRemoveFromView={handleDelete}
        onUpdate={handleUpdate}
        removeOnMove={removeOnMove}
        hideUploader={hideUploader}
      />
    ),
    [
      openVideo,
      authenticated,
      editMode,
      selectedVideos,
      onVideoSelect,
      handleDelete,
      handleUpdate,
      removeOnMove,
      hideUploader,
    ],
  )

  const videoAt = useStep(vids, videoIdOf, videoModal.id)

  return (
    <Box>
      <MediaViewer
        videoId={videoModal.open ? videoModal.id : null}
        videos={vids}
        authenticated={authenticated}
        onClose={onModalClose}
        onStep={(by) => {
          const next = videoAt(by)
          if (next) openVideo(next.video_id)
        }}
        onVideoUpdate={handleUpdate}
      />
      <SnackbarAlert
        severity={alert.type}
        open={alert.open}
        onClose={alert.onClose}
        setOpen={(open) => setAlert({ ...alert, open })}
      >
        {alert.message}
      </SnackbarAlert>

      {(!vids || vids.length === 0) && (loadingIcon || emptyState || <LibraryEmptyState kind="video" />)}
      {vids && vids.length !== 0 && (
        <>
          <Waterfall items={shown} minColumn={size} renderItem={renderItem} />
          <div ref={sentinelRef} style={{ height: 1 }} />
        </>
      )}
    </Box>
  )
}

export default VideoCards
