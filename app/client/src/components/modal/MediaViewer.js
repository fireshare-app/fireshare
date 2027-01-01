import React from 'react'
import { GameService, ImageService, TagService, VideoService } from '../../services'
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

const loadVideo = async ({ id }) => {
  const [details, context, tags] = await Promise.all([
    VideoService.getDetails(id).then((res) => res.data),
    contextOf(VideoService, id, () => orNull(GameService.getVideoGame(id))),
    orNull(TagService.getVideoTags(id)),
  ])
  return { details, context, tags: tags || [] }
}

const loadImage = async ({ id, listed }) => {
  const [details, context] = await Promise.all([
    ImageService.getDetails(id).then(
      (res) => res.data,
      (err) => {
        if (listed) return listed
        throw err
      },
    ),
    contextOf(ImageService, id, async () => listed?.game || null),
  ])
  return { details, context }
}

/** What the page's list has of it, which is enough for the window to open with. Going on from
 * `shown`, it is enough within the same session: to or from another the window changes size,
 * which it does once, when everything is here. */
const known = ({ id, listed }, shown) => {
  const session = shown?.context.session
  if (!listed || (shown && !session?.items.some((item) => item.id === id))) return null
  return { details: listed, context: { game: listed.game, session }, tags: listed.tags || [] }
}

/**
 * The window that a page's videos and images open in.
 *
 * The page says which is open: `videoId`, with the `videos` it lists, or `image` (one from its
 * list). It opens at once with what the list has, and the rest joins it. From there, what
 * else was recorded that evening, and the video an image was taken during, open in the same
 * window, whether the page lists them or not; `onStep(1 or -1)` goes on through the page's
 * own list. `onVideoUpdate({ id, … })` and `onImageUpdate(id, change)` say what was changed,
 * as it is.
 */
export default function MediaViewer({
  videoId,
  videos,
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
  // What is in the window: the last one asked for of which something is known.
  const [shown, setShown] = React.useState(null)

  const imageId = image?.image_id
  const opened = videoId ? `video-${videoId}` : imageId ? `image-${imageId}` : null
  React.useEffect(() => setVisit(null), [opened])

  const target = React.useMemo(() => {
    if (!opened) return null
    if (visit) return visit
    return videoId
      ? { type: 'video', id: videoId, listed: videos?.find((v) => v.video_id === videoId) }
      : { type: 'image', id: imageId, listed: image, edit: startInEditMode }
    // By id: the page's own copy of it changes as it is edited here.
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
    const { type, id, start } = target
    // Only the image that was opened to be edited is, not the ones gone on to.
    const before = latest.current.shown
    const edit = Boolean(!before && target.edit && authenticated)
    const begun = known(target, before)
    if (begun) setShown({ type, id, start, edit, ...begun })
    const load = type === 'video' ? loadVideo(target) : loadImage(target)
    load.then(
      (loaded) => !cancelled && setShown({ type, id, start, edit, ...loaded }),
      () => {
        if (cancelled) return
        setAlert({ type: 'error', message: `Unable to load the ${type}.`, open: true })
        if (begun || !latest.current.shown) latest.current.onClose()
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
