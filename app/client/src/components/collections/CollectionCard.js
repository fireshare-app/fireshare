import React from 'react'
import { Box, IconButton, Tooltip, Typography } from '@mui/material'
import EditIcon from '@mui/icons-material/Edit'
import LockIcon from '@mui/icons-material/Lock'
import CollectionsBookmarkIcon from '@mui/icons-material/CollectionsBookmark'
import PlayArrowRoundedIcon from '@mui/icons-material/PlayArrowRounded'
import { accessLabel, accessMode, collectionThumbnailUrl, placeholderGradient, pluralVideos } from './collectionAccess'

// A collection in the grid: its 4:3 picture, then the title and how many videos
// it holds and who can open it.
const CollectionCard = ({ collection, onOpen, onEdit }) => {
  const [broken, setBroken] = React.useState(false)
  const src = collectionThumbnailUrl(collection)
  const showImage = Boolean(src) && !broken
  const { Icon } = accessMode(collection.access)

  React.useEffect(() => setBroken(false), [src])

  return (
    <Box
      onClick={onOpen}
      sx={{
        cursor: 'pointer',
        '&:hover .collection-art': { transform: 'translateY(-3px)', boxShadow: '0 12px 32px #000000AA' },
        '&:hover .collection-play': { opacity: 1 },
        '&:hover .collection-edit': { opacity: 1 },
      }}
    >
      <Box
        className="collection-art on-media"
        sx={{
          position: 'relative',
          aspectRatio: '4 / 3',
          borderRadius: '12px',
          overflow: 'hidden',
          border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)',
          background: showImage ? '#000' : placeholderGradient(collection.uuid),
          boxShadow: '0 4px 16px #00000066',
          transition: 'transform 0.2s ease, box-shadow 0.2s ease',
        }}
      >
        {showImage ? (
          <Box
            component="img"
            src={src}
            alt=""
            loading="lazy"
            onError={() => setBroken(true)}
            sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' }}
          />
        ) : (
          <Box sx={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <CollectionsBookmarkIcon sx={{ fontSize: 56, color: 'rgb(var(--fs-text) / max(0.251, var(--fs-least, 0)))' }} />
          </Box>
        )}
        <Box
          sx={{
            position: 'absolute',
            inset: 0,
            background: 'linear-gradient(180deg, transparent 55%, #000000B3 100%)',
            pointerEvents: 'none',
          }}
        />
        {collection.locked ? (
          <Box
            sx={{
              position: 'absolute',
              inset: 0,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              bgcolor: '#00000066',
              backdropFilter: 'blur(4px)',
            }}
          >
            <LockIcon sx={{ fontSize: 40, color: 'rgb(var(--fs-text))' }} />
          </Box>
        ) : (
          <Box
            className="collection-play"
            sx={{
              position: 'absolute',
              inset: 0,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              opacity: 0,
              transition: 'opacity 0.2s ease',
              pointerEvents: 'none',
            }}
          >
            <Box
              sx={{
                width: 56,
                height: 56,
                borderRadius: '50%',
                bgcolor: '#000000AA',
                border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.251)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <PlayArrowRoundedIcon sx={{ fontSize: 36, color: 'rgb(var(--fs-text))' }} />
            </Box>
          </Box>
        )}
        <Box
          sx={{
            position: 'absolute',
            left: 8,
            bottom: 8,
            display: 'inline-flex',
            alignItems: 'center',
            gap: 0.5,
            px: 0.75,
            py: 0.25,
            borderRadius: '6px',
            bgcolor: '#000000B3',
            color: '#fff',
            fontSize: 12,
            fontWeight: 600,
          }}
        >
          {pluralVideos(collection.video_count)}
        </Box>
        {onEdit && (
          <Tooltip title="Edit collection">
            <IconButton
              className="collection-edit"
              size="small"
              onClick={(e) => {
                e.stopPropagation()
                onEdit()
              }}
              sx={{
                position: 'absolute',
                top: 8,
                right: 8,
                opacity: { xs: 1, md: 0 },
                // A touch screen can't hover to reveal it, whatever its width.
                '@media (hover: none)': { opacity: 1 },
                transition: 'opacity 0.2s ease',
                bgcolor: '#000000A0',
                color: '#fff',
                '&:hover': { bgcolor: '#000000D0' },
              }}
            >
              <EditIcon fontSize="small" />
            </IconButton>
          </Tooltip>
        )}
      </Box>
      <Box sx={{ mt: 1.25, px: 0.25 }}>
        <Typography
          sx={{
            fontWeight: 700,
            fontSize: 15,
            color: 'rgb(var(--fs-text))',
            lineHeight: 1.3,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
          }}
        >
          {collection.title}
        </Typography>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, mt: 0.25, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))' }}>
          <Icon sx={{ fontSize: 14 }} />
          <Typography sx={{ fontSize: 13, color: 'inherit' }}>{accessLabel(collection)}</Typography>
        </Box>
      </Box>
    </Box>
  )
}

export default CollectionCard
