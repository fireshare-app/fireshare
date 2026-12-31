import React from 'react'
import { GameService, ImageService, TagService, VideoService } from '../../services'
import { getImageApiUrl, getImageUrl } from '../../common/utils'
import SnackbarAlert from '../alert/SnackbarAlert'
import ImageModal from './ImageModal'
import MediaModalShell from './MediaModalShell'
import VideoModal from './VideoModal'

const orNull = (request) =>
  request.then(
    (res) => res.data || null,
    () => null,
  )

/** What surrounds a video or image, or as much as is known when that can't be had. */
const contextOf = async (service, id, gameOf) => (await orNull(service.getContext(id))) || { game: await gameOf() }

const loadVideo = async ({ id, start }) => {
  const [details, context, tags] = await Promise.all([
    VideoService.getDetails(id).then((res) => res.data),
    contextOf(VideoService, id, () => orNull(GameService.getVideoGame(id))),
    orNull(TagService.getVideoTags(id)),
  ])
  return { type: 'video', id, start, details, context, tags: tags || [] }
}

/** The address the full image loads from. nginx serves the WebP as a plain file, with no
 * fallback, so an image without one is asked of the API, which sends the original. */
const pictureUrl = (id) =>
  new Promise((resolve) => {
    const url = getImageUrl(id)
    const img = new window.Image()
    img.onload = () => resolve(url)
    img.onerror = () => resolve(getImageApiUrl(id))
    img.src = url
  })
// Going from one to the next doesn't wait longer than this for a large image.
const PATIENCE_MS = 700
const wait = (ms, value) => new Promise((resolve) => setTimeout(() => resolve(value), ms))

const loadImage = async ({ id, image }, hurry) => {
  const url = pictureUrl(id)
  const [details, context, src] = await Promise.all([
    ImageService.getDetails(id).then(
      (res) => res.data,
      (err) => {
        if (image) return image
        throw err
      },
    ),
    contextOf(ImageService, id, async () => image?.game || null),
    hurry ? Promise.race([url, wait(PATIENCE_MS, getImageUrl(id))]) : url,
  ])
  return { type: 'image', id, details, context, src }
}

/**
 * The window that a page's videos and images open in.
 *
 * The page says which is open: `videoId`, or `image` (one from its list). From there, what
 * else was recorded that evening, and the video an image was taken during, open in the same
 * window, whether the page lists them or not; `onStep(1 or -1)` goes on through the page's
 * own list. `onVideoUpdate({ id, … })` and `onImageUpdate(id, change)` say what was changed,
 * as it is.
 */
export default function MediaViewer({
  videoId,
  image,
  startInEditMode,
  authenticated,
  onClose,
  onStep,
  onVideoUpdate,
  onImageUpdate,
}) {
  const [alert, setAlert] = React.useState({ open: false, type: 'info', message: '' })
  // Where the visitor went from the one the page opened.
  const [visit, setVisit] = React.useState(null)
  // What is in the window: the last one asked for whose details are here.
  const [shown, setShown] = React.useState(null)

  const imageId = image?.image_id
  const opened = videoId ? `video-${videoId}` : imageId ? `image-${imageId}` : null
  React.useEffect(() => setVisit(null), [opened])

  const target = React.useMemo(() => {
    if (!opened) return null
    if (visit) return visit
    return videoId ? { type: 'video', id: videoId } : { type: 'image', id: imageId, image, edit: startInEditMode }
    // By id: the page's own copy of an image changes as it is edited here.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened, visit])

  const latest = React.useRef()
  latest.current = { shown, onClose, onStep }

  React.useEffect(() => {
    if (!target) {
      setShown(null)
      return undefined
    }
    let cancelled = false
    const first = !latest.current.shown
    const load = target.type === 'video' ? loadVideo(target) : loadImage(target, !first)
    load.then(
      // Only the image that was opened to be edited is, not the ones gone on to.
      (item) => !cancelled && setShown({ ...item, edit: Boolean(first && target.edit && authenticated) }),
      () => {
        if (cancelled) return
        setAlert({ type: 'error', message: `Unable to load the ${target.type}.`, open: true })
        if (!latest.current.shown) latest.current.onClose()
      },
    )
    return () => {
      cancelled = true
    }
  }, [target, authenticated])

  const close = React.useCallback(() => latest.current.onClose(), [])
  const step = React.useCallback((by) => latest.current.onStep?.(by), [])

  const common = {
    authenticated,
    alertHandler: setAlert,
    onClose: close,
    onStep: step,
    onVisit: setVisit,
  }
  return (
    <>
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert({ ...alert, open })}>
        {alert.message}
      </SnackbarAlert>
      <MediaModalShell open={Boolean(shown)} onClose={close}>
        {shown?.type === 'video' && (
          <VideoModal key={`${shown.id}-${shown.start ?? ''}`} item={shown} onUpdate={onVideoUpdate} {...common} />
        )}
        {shown?.type === 'image' && <ImageModal key={shown.id} item={shown} onUpdate={onImageUpdate} {...common} />}
      </MediaModalShell>
    </>
  )
}
