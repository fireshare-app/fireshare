import React from 'react'
import VideoLibraryIcon from '@mui/icons-material/VideoLibrary'
import PhotoLibraryIcon from '@mui/icons-material/PhotoLibrary'
import PermMediaIcon from '@mui/icons-material/PermMedia'
import FileUploadOutlinedIcon from '@mui/icons-material/FileUploadOutlined'
import SensorsIcon from '@mui/icons-material/Sensors'
import EmptyState from './EmptyState'
import SnackbarAlert from '../alert/SnackbarAlert'
import { RegisterUploadCardContext, RegisterImageUploadCardContext } from '../utils/GlobalDragDropOverlay'
import { VideoService, ImageService } from '../../services'
import { uploadsAllowed } from '../../common/utils'
import { ACCEPTED_IMAGE_TYPES, ACCEPTED_VIDEO_TYPES } from '../../common/constants'

const ACCEPT = { video: ACCEPTED_VIDEO_TYPES, image: ACCEPTED_IMAGE_TYPES }

/**
 * Opens a file picker and hands the chosen files to the sidebar's upload card,
 * the same way dropping them on the page does, so an empty page can offer
 * Upload without a second upload flow to keep in step.
 */
export function useUploadPicker() {
  const videoCard = React.useContext(RegisterUploadCardContext)
  const imageCard = React.useContext(RegisterImageUploadCardContext)
  return React.useCallback(
    (kind) => {
      const card = kind === 'image' ? imageCard : videoCard
      const input = document.createElement('input')
      input.type = 'file'
      input.multiple = true
      input.accept = ACCEPT[kind]
      input.onchange = () => {
        const files = Array.from(input.files || [])
        if (files.length) card?.current?.openFiles(files)
      }
      input.click()
    },
    [videoCard, imageCard],
  )
}

const COPY = {
  video: { icon: VideoLibraryIcon, noun: 'videos', one: 'a video', title: 'No videos yet' },
  image: { icon: PhotoLibraryIcon, noun: 'images', one: 'an image', title: 'No images yet' },
}

/**
 * What an empty library says depends on what the viewer can do about it: an
 * uploader is offered Upload, a library manager is offered Scan, and anyone
 * else is told things appear here once shared.
 *
 * kind: 'video' | 'image' | 'media' (both, for Home).
 */
export default function LibraryEmptyState({ kind = 'video', authenticated, can, ownUploadsOnly = false, variant }) {
  const [alert, setAlert] = React.useState({ open: false })
  const openPicker = useUploadPicker()
  const allowed = (perm) => Boolean(authenticated && typeof can === 'function' && can(perm))
  const canUpload = uploadsAllowed(allowed('upload'))
  const canScan = allowed('manage_library') && !ownUploadsOnly

  const scan = () => {
    const runs = kind === 'image' ? [ImageService.scan()] : kind === 'video' ? [VideoService.scan()] : [VideoService.scan(), ImageService.scan()]
    Promise.all(runs).catch((err) =>
      setAlert({ open: true, type: 'error', message: err.response?.data || 'The scan could not be started.' }),
    )
    setAlert({ open: true, type: 'info', message: 'Library scan started. New files appear as they are found.' })
  }
  const scanAction = { label: 'Scan library', icon: SensorsIcon, onClick: scan }

  let props
  if (kind === 'media') {
    const uploadVideos = { label: 'Upload videos', icon: FileUploadOutlinedIcon, onClick: () => openPicker('video') }
    const uploadImages = { label: 'Upload images', icon: FileUploadOutlinedIcon, onClick: () => openPicker('image') }
    if (ownUploadsOnly) {
      props = {
        icon: PermMediaIcon,
        title: 'You haven’t uploaded anything yet',
        description: 'Your videos and images show up here as you upload them.',
        primaryAction: canUpload && uploadVideos,
        secondaryAction: canUpload && uploadImages,
      }
    } else if (canUpload || canScan) {
      props = {
        icon: PermMediaIcon,
        // A visitor allowed to upload publicly is not looking at their own library.
        title: authenticated ? 'Your library is empty' : 'Nothing shared yet',
        description: canUpload
          ? `Upload videos and images, or drop files anywhere on this page.${
              canScan ? ' Files already in your library folders show up after a scan.' : ''
            }`
          : 'Add videos and images to your library folders, then scan to bring them in.',
        primaryAction: canUpload ? uploadVideos : scanAction,
        secondaryAction: canUpload && uploadImages,
      }
    } else {
      props = {
        icon: PermMediaIcon,
        title: 'Nothing shared yet',
        description: 'Videos and images show up here once they’re shared.',
      }
    }
  } else {
    const c = COPY[kind]
    const upload = { label: `Upload ${c.noun}`, icon: FileUploadOutlinedIcon, onClick: () => openPicker(kind) }
    let description
    if (canUpload && canScan)
      description = `Upload ${c.one} or drop files anywhere on this page. ${
        c.noun[0].toUpperCase() + c.noun.slice(1)
      } already in your library folder show up after a scan.`
    else if (canUpload) description = `Upload ${c.one} or drop files anywhere on this page to get started.`
    else if (canScan) description = `Add ${c.noun} to your library folder, then scan to bring them in.`
    else description = `${c.noun[0].toUpperCase() + c.noun.slice(1)} show up here once they’re shared.`
    props = {
      icon: c.icon,
      title: c.title,
      description,
      primaryAction: canUpload ? upload : canScan ? scanAction : null,
      secondaryAction: canUpload && canScan ? scanAction : null,
    }
  }

  return (
    <>
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert((a) => ({ ...a, open }))}>
        {alert.message}
      </SnackbarAlert>
      <EmptyState variant={variant} {...props} />
    </>
  )
}
