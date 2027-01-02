import React from 'react'
import { Box, Skeleton, Typography } from '@mui/material'
import CardEditButton from '../cards/CardEditButton'

const GameVideosHeader = ({ game, height = 200, onEditAssets }) => {
  // Artwork that didn't load. SteamGridDB has none for some games: their header is a
  // plain band with the name on it.
  const [failed, setFailed] = React.useState(new Set())
  const artFailed = (url) => setFailed((prev) => new Set(prev).add(url))
  const usable = (url) => (url && !failed.has(url) ? url : null)
  const bgUrl = usable(game?.banner_url) || usable(game?.hero_url)
  const logoUrl = usable(game?.logo_url)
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
        bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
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
            onError={() => artFailed(bgUrl)}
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
        {logoUrl ? (
          <Box
            component="img"
            src={logoUrl}
            alt={game.name}
            onError={() => artFailed(logoUrl)}
            sx={{
              maxHeight: 80,
              maxWidth: 300,
              objectFit: 'contain',
            }}
          />
        ) : (
          game && (
            <Typography
              component="h1"
              sx={{
                fontWeight: 900,
                fontSize: { xs: 28, sm: 36 },
                lineHeight: 1.1,
                color: 'rgb(var(--fs-text))',
                overflowWrap: 'anywhere',
                textShadow: '0 2px 8px #000000AA',
              }}
            >
              {game.name}
            </Typography>
          )
        )}
      </Box>
      {onEditAssets && game && <CardEditButton label="Edit game" onClick={onEditAssets} />}
    </Box>
  )
}

export default GameVideosHeader
