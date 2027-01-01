import React from 'react'
import ImageIcon from '@mui/icons-material/Image'
import { getPublicImageUrl, mediaTitle } from '../../common/utils'
import CardPicture from './CardPicture'
import MediaCard, { CardChip } from './MediaCard'
import { cardRatio } from './Waterfall'
import useImageCardActions from './useImageCardActions'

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
  const [covered, setCovered] = React.useState(false)

  const { privateView, togglePrivacy, copy, menuItems, modals } = useImageCardActions({
    image,
    alertHandler,
    openImageHandler,
    onRemoveFromView,
    removeOnMove,
  })

  return (
    <>
      <MediaCard
        title={mediaTitle(image)}
        ratio={cardRatio(image.info)}
        covered={covered}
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
        <CardPicture key={image.image_id} type="image" id={image.image_id} onShown={() => setCovered(true)} />
      </MediaCard>
      {modals}
    </>
  )
}

export default React.memo(MasonryImageCard)
