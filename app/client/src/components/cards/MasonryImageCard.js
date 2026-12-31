import React from 'react'
import ImageIcon from '@mui/icons-material/Image'
import { getImageThumbnailUrl, getPublicImageUrl, mediaTitle } from '../../common/utils'
import MediaCard, { CardChip } from './MediaCard'
import { cardRatio } from './Waterfall'
import useImageCardActions from './useImageCardActions'

const IMAGE_VERSION = Date.now()
const MAX_RETRIES = 20

/** An image's card: the image at its own shape, with a video card's details and actions. */
const MasonryImageCard = ({
  image,
  openImageHandler,
  alertHandler,
  authenticated,
  onRemoveFromView,
  removeOnMove = false,
  editMode = false,
  selected = false,
  onSelect,
  hideUploader = false,
  // Marks the card as a photo when it sits among videos, as on the Home feed.
  showTypeIndicator = false,
}) => {
  const [imgLoaded, setImgLoaded] = React.useState(false)
  const [imgRetryKey, setImgRetryKey] = React.useState(0)
  const retryTimeoutRef = React.useRef(null)
  const retryCountRef = React.useRef(0)

  const { privateView, togglePrivacy, copy, menuItems, modals } = useImageCardActions({
    image,
    alertHandler,
    openImageHandler,
    onRemoveFromView,
    removeOnMove,
  })

  React.useEffect(() => () => clearTimeout(retryTimeoutRef.current), [])

  // The image may still be processing just after an upload.
  const handleImgError = () => {
    if (retryCountRef.current >= MAX_RETRIES) return
    retryCountRef.current += 1
    retryTimeoutRef.current = setTimeout(() => setImgRetryKey((k) => k + 1), 4000)
  }

  return (
    <>
      <MediaCard
        title={mediaTitle(image)}
        ratio={cardRatio(image.info)}
        loaded={imgLoaded}
        game={image.game}
        viewCount={image.view_count || 0}
        date={image.created_at}
        uploader={hideUploader ? null : image.uploader}
        privateView={privateView}
        authenticated={authenticated}
        chips={showTypeIndicator && <CardChip Icon={ImageIcon}>Photo</CardChip>}
        onOpen={() => openImageHandler?.(image)}
        shareUrl={`${getPublicImageUrl()}${image.image_id}`}
        onCopy={copy}
        onTogglePrivacy={togglePrivacy}
        onEdit={() => openImageHandler?.(image, { edit: true })}
        menuItems={menuItems}
        editMode={editMode}
        selected={selected}
        onSelect={onSelect && ((shiftKey) => onSelect(image.image_id, shiftKey))}
      >
        <img
          key={imgRetryKey}
          src={getImageThumbnailUrl(image.image_id, IMAGE_VERSION)}
          alt=""
          onLoad={() => setImgLoaded(true)}
          onError={handleImgError}
          style={{
            position: 'absolute',
            inset: 0,
            width: '100%',
            height: '100%',
            objectFit: 'cover',
            opacity: imgLoaded ? 1 : 0,
            transition: 'opacity 0.8s ease',
          }}
        />
      </MediaCard>
      {modals}
    </>
  )
}

export default MasonryImageCard
