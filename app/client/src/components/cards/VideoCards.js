import React, { useCallback } from 'react'
import { motion } from 'framer-motion'
import { Box, Grid } from '@mui/material'
import { applyVideoModalUpdate } from '../../common/utils'
import SnackbarAlert from '../alert/SnackbarAlert'
import VideoModal from '../modal/VideoModal'
import LibraryEmptyState from '../ui/LibraryEmptyState'
import CompactVideoCard from './CompactVideoCard'

const PAGE_SIZE = 48

const VideoCards = ({
  videos,
  loadingIcon = null,
  // What to show when there are no videos: each page knows whether that means an
  // empty library, an empty folder or a search with no hits.
  emptyState = null,
  feedView = false,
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
  }, [vids.length])

  return (
    <Box>
      <VideoModal
        open={videoModal.open}
        onClose={onModalClose}
        videoId={videoModal.id}
        feedView={feedView}
        authenticated={authenticated}
        updateCallback={handleUpdate}
        onNext={() => {
          const i = vids.findIndex((v) => v.video_id === videoModal.id)
          if (i < vids.length - 1) setVideoModal({ open: true, id: vids[i + 1].video_id })
        }}
        onPrev={() => {
          const i = vids.findIndex((v) => v.video_id === videoModal.id)
          if (i > 0) setVideoModal({ open: true, id: vids[i - 1].video_id })
        }}
        onSuggestionSelect={(id) => setVideoModal({ open: true, id })}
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
          <Box
            sx={{
              display: 'grid',
              width: '100%',
              gridTemplateColumns: `repeat(auto-fill, minmax(min(100%, ${size}px), 1fr))`,
              gap: 2,
            }}
          >
            {vids.slice(0, visibleCount).map((v, index) => (
              <motion.div
                key={v.path + v.video_id}
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.3, delay: Math.min(index % PAGE_SIZE, 12) * 0.04 }}
              >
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
              </motion.div>
            ))}
          </Box>
          <div ref={sentinelRef} style={{ height: 1 }} />
        </>
      )}
    </Box>
  )
}

export default VideoCards
