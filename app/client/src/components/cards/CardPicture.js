import React from 'react'
import { getImageThumbnailUrl, getPosterUrl } from '../../common/utils'

// The same for as long as the page is open, so that the browser has the picture already
// wherever it is shown again.
const VERSION = Date.now()

const addressOf = (type, id, version) =>
  type === 'video' ? getPosterUrl(id, version) : getImageThumbnailUrl(id, version)

/** The small picture of a video or an image, as its card shows it. */
export const cardPictureUrl = (type, id) => addressOf(type, id, VERSION)

// The ones that were shown last, held on to: one that nothing on the page uses any more is
// asked for again, and is missing from its card until the answer.
const MAX_KEPT = 300
const kept = new Map()
const keep = (url) => {
  const picture = kept.get(url) || Object.assign(new window.Image(), { src: url })
  kept.delete(url)
  kept.set(url, picture)
  if (kept.size > MAX_KEPT) kept.delete(kept.keys().next().value)
}

// It may still be processing just after an upload.
const MAX_RETRIES = 20
const RETRY_MS = 4000

/**
 * A card's picture, filling it. It fades in the first time; one that was shown before is
 * simply there, or a page of them would flash each time it is opened.
 *
 * onSize(width, height): told the picture's own size. onShown: once nothing of what is under
 * it can be seen.
 */
const CardPicture = ({ type, id, onSize, onShown }) => {
  const [retry, setRetry] = React.useState(0)
  const src = retry ? addressOf(type, id, `${VERSION}-${retry}`) : cardPictureUrl(type, id)
  const ref = React.useRef(null)
  const timer = React.useRef(null)
  const [known] = React.useState(() => kept.has(src))
  const [loaded, setLoaded] = React.useState(known)
  const latest = React.useRef()
  latest.current = { onSize, onShown }

  const handleLoad = () => {
    const { naturalWidth, naturalHeight } = ref.current
    if (!naturalWidth) return
    clearTimeout(timer.current)
    keep(src)
    setLoaded(true)
    latest.current.onSize?.(naturalWidth, naturalHeight)
    if (known) latest.current.onShown?.()
  }

  // One the browser still has is there before the first time the card is drawn.
  React.useLayoutEffect(() => {
    if (known && ref.current.complete) handleLoad()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  React.useEffect(() => () => clearTimeout(timer.current), [])

  return (
    <img
      ref={ref}
      src={src}
      alt=""
      decoding={known ? 'sync' : 'async'}
      onLoad={handleLoad}
      onError={() => {
        if (retry < MAX_RETRIES) timer.current = setTimeout(() => setRetry((n) => n + 1), RETRY_MS)
      }}
      onTransitionEnd={() => latest.current.onShown?.()}
      style={{
        position: 'absolute',
        inset: 0,
        width: '100%',
        height: '100%',
        objectFit: 'cover',
        display: 'block',
        opacity: loaded ? 1 : 0,
        transition: known ? 'none' : 'opacity 0.35s ease',
      }}
    />
  )
}

export default CardPicture
