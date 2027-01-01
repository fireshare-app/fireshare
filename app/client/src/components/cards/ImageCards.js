import React from 'react'
import { Box } from '@mui/material'
import SnackbarAlert from '../alert/SnackbarAlert'
import MasonryImageCard from './MasonryImageCard'
import Waterfall from './Waterfall'
import LibraryEmptyState from '../ui/LibraryEmptyState'

const ImageCards = React.memo(
  ({
    images,
    loadingIcon = null,
    // What to show when there are no images (see VideoCards).
    emptyState = null,
    feedView = false,
    authenticated,
    size,
    onImageOpen,
    editMode = false,
    selectedImages,
    onImageSelect,
    hideUploader = false,
    // On a page that lists one folder, an image moved elsewhere leaves the page.
    removeOnMove = false,
  }) => {
    const [imgs, setImages] = React.useState(images || [])
    const [alert, setAlert] = React.useState({ open: false })

    React.useEffect(() => {
      setImages(images || [])
    }, [images])

    const items = React.useMemo(() => imgs.map((item) => ({ type: 'image', item })), [imgs])

    const handleDelete = React.useCallback((id) => setImages((prev) => prev.filter((img) => img.image_id !== id)), [])

    const renderItem = React.useCallback(
      ({ item }) => (
        <MasonryImageCard
          image={item}
          openImageHandler={onImageOpen}
          alertHandler={setAlert}
          authenticated={authenticated}
          onRemoveFromView={handleDelete}
          editMode={editMode}
          selected={selectedImages?.has(item.image_id)}
          onSelect={onImageSelect}
          hideUploader={hideUploader}
          removeOnMove={removeOnMove}
        />
      ),
      [onImageOpen, authenticated, handleDelete, editMode, selectedImages, onImageSelect, hideUploader, removeOnMove],
    )

    return (
      <Box>
        <SnackbarAlert
          severity={alert.type}
          open={alert.open}
          onClose={alert.onClose}
          setOpen={(open) => setAlert({ ...alert, open })}
        >
          {alert.message}
        </SnackbarAlert>

        {imgs.length === 0 && (loadingIcon || emptyState || <LibraryEmptyState kind="image" />)}
        {imgs.length > 0 && <Waterfall items={items} minColumn={size} unload renderItem={renderItem} />}
      </Box>
    )
  },
)

export default ImageCards
