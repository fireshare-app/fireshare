import React, { useCallback } from 'react'
import { Box } from '@mui/material'
import useStep, { videoIdOf } from '../../common/useStep'
import { applyVideoModalUpdate } from '../../common/utils'
import SnackbarAlert from '../alert/SnackbarAlert'
import MediaViewer from '../modal/MediaViewer'
import LibraryEmptyState from '../ui/LibraryEmptyState'
import CompactVideoCard from './CompactVideoCard'
import Waterfall from './Waterfall'

const PAGE_SIZE = 48

const VideoCards = ({
  videos,
  loadingIcon = null,
  // What to show when there are no videos: each page knows whether that means an
  // empty library, an empty folder or a search with no hits.
  emptyState = null,
  authenticated,
  size,
  editMode = false,
  selectedVideos = new Set(),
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
    setVisibleCount(PAGE_SIZE)
  }, [videos])

  const openVideo = (id) => {
    setVideoModal({
      open: true,
      id,
    })
  }

  const onModalClose = () => {
    setVideoModal({ open: false })
  }

  const memoizedHandleAlert = useCallback((alert) => {
    setAlert(alert)
  }, [])

  const handleUpdate = (update) => {
    setVideos((vs) => vs.map((v) => applyVideoModalUpdate(v, update)))
  }

  const handleDelete = (id) => {
    setVideos((vs) => vs.filter((v) => v.video_id !== id))
  }

  React.useEffect(() => {
    const sentinel = sentinelRef.current
    if (!sentinel) return

    // Looked at again after each page: one that is still in view, as in a very large window,
    // would not be reported a second time.
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setVisibleCount((prev) => Math.min(prev + PAGE_SIZE, vids.length))
        }
      },
      { rootMargin: '400px' },
    )

    observer.observe(sentinel)
    return () => observer.disconnect()
  }, [vids.length, visibleCount])

  const shown = React.useMemo(
    () => (vids || []).slice(0, visibleCount).map((item) => ({ type: 'video', item })),
    [vids, visibleCount],
  )

  const videoAt = useStep(vids, videoIdOf, videoModal.id)

  return (
    <Box>
      <MediaViewer
        videoId={videoModal.open ? videoModal.id : null}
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
          <Waterfall
            items={shown}
            minColumn={size}
            renderItem={({ item: v }) => (
              <CompactVideoCard
                video={v}
                openVideoHandler={openVideo}
                alertHandler={memoizedHandleAlert}
                authenticated={authenticated}
                editMode={editMode}
                selected={selectedVideos.has(v.video_id)}
                onSelect={onVideoSelect}
                onRemoveFromView={handleDelete}
                onUpdate={handleUpdate}
                removeOnMove={removeOnMove}
                hideUploader={hideUploader}
              />
            )}
          />
          <div ref={sentinelRef} style={{ height: 1 }} />
        </>
      )}
    </Box>
  )
}

export default VideoCards
