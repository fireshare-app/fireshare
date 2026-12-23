import React from 'react'
import { Box, Skeleton } from '@mui/material'
import CardEditButton from '../cards/CardEditButton'

const GameVideosHeader = ({ game, height = 200, onEditAssets }) => {
  const bgUrl = game?.banner_url || game?.hero_url || null
  const [imgLoaded, setImgLoaded] = React.useState(false)
  const imgRef = React.useRef(null)

  React.useEffect(() => {
    setImgLoaded(false)
    // Chromium serves cached images synchronously, firing onLoad before React attaches
    // the handler. Check .complete after reset to catch that case.
    if (imgRef.current?.complete && imgRef.current.naturalWidth > 0) {
      setImgLoaded(true)
    }
  }, [bgUrl])

  return (
    <Box
      sx={{
        position: 'relative',
        width: '100%',
        height,
        overflow: 'hidden',
        mb: 2,
      }}
    >
      {bgUrl && (
        <>
          <Skeleton
            variant="rectangular"
            animation="wave"
            sx={{
              position: 'absolute',
              inset: 0,
              width: '100%',
              height: '100%',
              opacity: imgLoaded ? 0 : 1,
              transition: 'opacity 0.3s ease',
            }}
          />
          <Box
            component="img"
            ref={imgRef}
            src={bgUrl}
            onLoad={() => setImgLoaded(true)}
            sx={{
              position: 'absolute',
              inset: 0,
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              objectPosition: 'center',
              opacity: imgLoaded ? 0.7 : 0,
              transition: 'opacity 0.3s ease',
              pointerEvents: 'none',
            }}
          />
        </>
      )}
      <Box
        sx={{
          position: 'relative',
          height: '100%',
          display: 'flex',
          justifyContent: { xs: 'center', sm: 'flex-start' },
          alignItems: 'center',
          px: 3,
        }}
      >
        {game?.logo_url && (
          <Box
            component="img"
            src={game.logo_url}
            sx={{
              maxHeight: 80,
              maxWidth: 300,
              objectFit: 'contain',
            }}
          />
        )}
      </Box>
      {onEditAssets && game && <CardEditButton label="Edit game" onClick={onEditAssets} />}
    </Box>
  )
}

export default GameVideosHeader
