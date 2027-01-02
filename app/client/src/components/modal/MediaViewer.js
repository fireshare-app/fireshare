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

// What it is, and what is around it, which the server takes longer to find.
const loadVideo = ({ id }) => ({
  itself: VideoService.getDetails(id).then((res) => res.data),
  around: Promise.all([
    contextOf(VideoService, id, () => orNull(GameService.getVideoGame(id))),
    orNull(TagService.getVideoTags(id)),
  ]).then(([context, tags]) => ({ context, tags: tags || [] })),
})

const loadImage = ({ id, listed }) => ({
  itself: ImageService.getDetails(id).then(
    (res) => res.data,
    (err) => {
      if (listed) return listed
      throw err
    },
  ),
  around: contextOf(ImageService, id, async () => listed?.game || null).then((context) => ({ context })),
})

/** An item of a session, as far as that says what it is. */
const detailsOf = ({ title, at, width, height, duration, private: isPrivate }) => ({
  info: { title, width, height, duration, private: isPrivate },
  recorded_at: at,
  created_at: at,
})

/** What the page's list has of it, or the session of the one `shown`, which is enough for the
 * window to open with. Going on from `shown`, it is enough within the same session: to or from
 * another the window changes size, which it does once, when everything is here.
 *
 * `brief` is for what only the session told of: the panel holds the place of the rest. */
const known = ({ type, id, listed }, shown) => {
  const session = shown?.context.session
  const there = session?.items.find((item) => item.type === type && item.id === id)
  if (shown && !there) return null
  if (listed)
    return { details: listed, context: { game: listed.game, session, pending: true }, tags: listed.tags || [] }
  return there ? { brief: true, details: detailsOf(there), context: { session, pending: true }, tags: [] } : null
}

const keyOf = ({ type, id }) => `${type}-${id}`

/**
 * The window that a page's videos and images open in.
 *
 * The page says which is open: `videoId`, with the `videos` it lists, or `image` (one from its
 * list). It opens at once with what the list has, and the rest joins it. From there, what
 * else was recorded that evening, and the video an image was taken during, open in the same
 * window, whether the page lists them or not, and as fast; `onStep(1 or -1)` goes on through
 * the page's own list. `onVideoUpdate({ id, … })` and `onImageUpdate(id, change)` say what was changed,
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
    if (visit) {
      const listed = visit.type === 'video' ? videos?.find((v) => v.video_id === visit.id) : undefined
      return { ...visit, listed }
    }
    return videoId
      ? { type: 'video', id: videoId, listed: videos?.find((v) => v.video_id === videoId) }
      : { type: 'image', id: imageId, listed: image, edit: startInEditMode }
    // By id: the page's own copy of it changes as it is edited here.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened, visit])

  const latest = React.useRef()
  latest.current = { shown, onClose, onStep, onVideoUpdate, onImageUpdate }
  // All there is of those that were shown since the window opened, for going back to one, and
  // which was the last of them.
  const loaded = React.useRef(new Map())
  const settled = React.useRef(null)

  React.useEffect(() => {
    if (!target) {
      loaded.current.clear()
      settled.current = null
      setShown(null)
      return undefined
    }
    let cancelled = false
    const { type, id, start } = target
    const key = keyOf(target)
    // Only the image that was opened to be edited is, not the ones gone on to.
    const before = latest.current.shown
    const edit = Boolean(!before && target.edit && authenticated)
    const begun = loaded.current.get(key) || known(target, before)
    if (begun) setShown({ type, id, start, edit, ...begun })
    const { itself, around } = type === 'video' ? loadVideo(target) : loadImage(target)
    // It plays as soon as it is known what it is, without waiting for what is around it.
    if (begun?.brief) {
      itself.then(
        (details) => !cancelled && setShown({ type, id, start, edit, ...begun, details, brief: false }),
        () => {},
      )
    }
    Promise.all([itself, around]).then(
      ([details, rest]) => {
        if (cancelled) return
        loaded.current.set(key, { details, ...rest })
        settled.current = { type, id, start }
        setShown({ type, id, start, edit, details, ...rest })
      },
      () => {
        if (cancelled) return
        setAlert({ type: 'error', message: `Unable to load the ${type}.`, open: true })
        // Back to the one before it.
        const last = settled.current
        const back = last && keyOf(last) !== key && loaded.current.get(keyOf(last))
        if (back) setShown({ ...last, ...back })
        else latest.current.onClose()
      },
    )
    return () => {
      cancelled = true
    }
  }, [target, authenticated])

  const close = React.useCallback(() => latest.current.onClose(), [])
  const step = React.useCallback((by) => latest.current.onStep?.(by), [])
  // What was kept of one is not what it is any more.
  const videoUpdated = React.useCallback((change) => {
    loaded.current.delete(keyOf({ type: 'video', id: change.id }))
    latest.current.onVideoUpdate?.(change)
  }, [])
  const imageUpdated = React.useCallback((id, change) => {
    loaded.current.delete(keyOf({ type: 'image', id }))
    latest.current.onImageUpdate?.(id, change)
  }, [])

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
          <VideoModal key={`${shown.id}-${shown.start ?? ''}`} item={shown} onUpdate={videoUpdated} {...common} />
        )}
        {shown?.type === 'image' && <ImageModal key={shown.id} item={shown} onUpdate={imageUpdated} {...common} />}
      </MediaModalShell>
    </>
  )
}
