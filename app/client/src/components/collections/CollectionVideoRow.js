import React from 'react'
import { Box, IconButton, Tooltip, Typography } from '@mui/material'
import { keyframes } from '@mui/system'
import MoreVertIcon from '@mui/icons-material/MoreVert'
import LockIcon from '@mui/icons-material/Lock'
import CheckCircleIcon from '@mui/icons-material/CheckCircle'
import { getCollectionPosterUrl, toHHMMSS } from '../../common/utils'
import { PAGE_SM, PAGE_WIDE } from './pageWidth'

const bounce = keyframes`
  0%, 100% { transform: scaleY(0.35); }
  50% { transform: scaleY(1); }
`

// Three bars that bob while a video plays, the usual "now playing" mark.
export const NowPlayingBars = ({ size = 14, color = '#66B2FF' }) => (
  <Box sx={{ display: 'inline-flex', alignItems: 'flex-end', gap: '2px', height: size }}>
    {[0, 0.25, 0.5].map((delay) => (
      <Box
        key={delay}
        sx={{
          width: Math.max(2, Math.round(size / 5)),
          height: '100%',
          bgcolor: color,
          borderRadius: '1px',
          transformOrigin: 'bottom',
          animation: `${bounce} 0.9s ease-in-out ${delay}s infinite`,
        }}
      />
    ))}
  </Box>
)

export const videoDate = (video) => video.recorded_at || video.created_at

export const formatVideoDate = (video) => {
  const iso = videoDate(video)
  if (!iso) return null
  return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

// "12 min left", "40 sec left": what remains of a video started but not finished.
export const formatRemaining = (seconds) => {
  if (!(seconds > 0)) return null
  if (seconds < 60) return `${Math.max(1, Math.round(seconds))} sec left`
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} min left`
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return rest ? `${hours} hr ${rest} min left` : `${hours} hr left`
}

const clampSx = (lines) => ({
  display: '-webkit-box',
  WebkitLineClamp: lines,
  WebkitBoxOrient: 'vertical',
  overflow: 'hidden',
})

/**
 * One video in a collection, as a full-width row of the collection page and of
 * the list with the player. `inPlayer` is for that list, a narrow column on a wide page. `uuid` is the collection's: the video is named by its
 * `id` in the collection, never by its own id.
 *
 * `progress` is the viewer's { watched, fraction } (see getWatchState): a watched
 * video is checked off and dimmed, one in progress shows how much is left.
 *
 * `access` is the collection's. Those who manage it never need a video's own
 * password, so a lock badge tells them where visitors are still asked for one
 * (the server's `asks_password`).
 */
const CollectionVideoRow = ({
  uuid,
  video,
  index,
  nowPlaying = false,
  progress = null,
  onClick,
  onMenu,
  dragHandle = null,
  access,
  inPlayer = false,
}) => {
  // What changes in the column beside the player.
  const beside = (sx) => (inPlayer ? { [PAGE_WIDE]: sx } : {})
  const [posterBroken, setPosterBroken] = React.useState(false)
  const info = video.info || {}
  const locked = info.has_password && !info.session_unlocked
  const asksPassword = Boolean(video.asks_password) && !locked
  const date = formatVideoDate(video)
  const views = video.view_count ?? 0
  const finished = Boolean(progress?.watched)
  const fraction = finished ? 1 : progress?.fraction || 0
  // Dimmed only in the list: the playing one stays bright even if seen before.
  const dimmed = finished && !nowPlaying
  const remaining =
    !finished && fraction > 0 && info.duration > 0 ? formatRemaining(info.duration * (1 - fraction)) : null

  return (
    <Box
      onClick={onClick}
      data-collection-video={video.id}
      sx={{
        position: 'relative',
        display: 'flex',
        alignItems: 'center',
        gap: 2,
        p: 1.25,
        borderRadius: '12px',
        cursor: onClick ? 'pointer' : 'default',
        bgcolor: nowPlaying ? '#3399FF1F' : 'transparent',
        border: '1px solid',
        borderColor: nowPlaying ? '#3399FF66' : 'transparent',
        opacity: video.available === false ? 0.5 : 1,
        transition: 'background-color 0.15s ease',
        '&:hover': { bgcolor: nowPlaying ? '#3399FF29' : '#FFFFFF0D' },
        '&:hover .row-menu': { opacity: 1 },
        ...beside({ gap: 1.25, p: 0.75, flexShrink: 0 }),
      }}
    >
      {dragHandle}
      <Typography
        sx={{
          width: 28,
          flexShrink: 0,
          textAlign: 'center',
          fontSize: 14,
          fontWeight: 600,
          color: nowPlaying ? '#66B2FF' : '#FFFFFF66',
          display: 'none',
          [PAGE_SM]: { display: 'block' },
          ...beside({ width: 20, fontSize: 12.5 }),
        }}
      >
        {nowPlaying ? (
          <NowPlayingBars />
        ) : finished ? (
          <CheckCircleIcon titleAccess="Watched" sx={{ fontSize: 20, color: 'white', verticalAlign: 'middle' }} />
        ) : (
          index + 1
        )}
      </Typography>
      <Box
        sx={{
          position: 'relative',
          flexShrink: 0,
          width: 136,
          [PAGE_SM]: { width: 220 },
          ...beside({ width: 128 }),
          aspectRatio: '16 / 9',
          borderRadius: '8px',
          overflow: 'hidden',
          bgcolor: '#000',
          border: '1px solid #FFFFFF14',
        }}
      >
        {!posterBroken && (
          <Box
            component="img"
            src={getCollectionPosterUrl(uuid, video.id)}
            alt=""
            loading="lazy"
            onError={() => setPosterBroken(true)}
            sx={{
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              display: 'block',
              filter: dimmed ? 'brightness(0.45) saturate(0.6)' : 'none',
              transition: 'filter 0.2s ease',
            }}
          />
        )}
        {dimmed && !locked && (
          <Box
            sx={{
              position: 'absolute',
              top: 4,
              left: 4,
              display: 'inline-flex',
              alignItems: 'center',
              gap: 0.4,
              px: 0.6,
              py: 0.1,
              borderRadius: '4px',
              bgcolor: '#FFFFFFF2',
              color: '#041223',
              fontSize: 10.5,
              fontWeight: 800,
              letterSpacing: '0.06em',
              textTransform: 'uppercase',
              lineHeight: '18px',
            }}
          >
            <CheckCircleIcon sx={{ fontSize: 12 }} /> Watched
          </Box>
        )}
        {locked && (
          <Box
            sx={{
              position: 'absolute',
              inset: 0,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              bgcolor: '#00000080',
              backdropFilter: 'blur(4px)',
            }}
          >
            <LockIcon sx={{ color: 'white', fontSize: 26 }} />
          </Box>
        )}
        {asksPassword && (
          <Tooltip
            title={
              access === 'password'
                ? 'Visitors still need this video’s own password. The collection’s password doesn’t open it, because whoever added it can’t edit it.'
                : 'Visitors need this video’s own password.'
            }
          >
            <Box
              role="img"
              aria-label="Visitors need this video’s own password"
              sx={{
                position: 'absolute',
                top: 4,
                right: 4,
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                width: 22,
                height: 20,
                borderRadius: '4px',
                bgcolor: '#000000CC',
                color: 'white',
              }}
            >
              <LockIcon sx={{ fontSize: 13 }} />
            </Box>
          </Tooltip>
        )}
        {/* A phone has no number column for the playing bars, so they go here. */}
        {nowPlaying && (
          <Box
            sx={{
              position: 'absolute',
              inset: 0,
              display: 'flex',
              [PAGE_SM]: { display: 'none' },
              alignItems: 'center',
              justifyContent: 'center',
              bgcolor: '#00000080',
            }}
          >
            <NowPlayingBars size={18} color="white" />
          </Box>
        )}
        {info.duration > 0 && (
          <Box
            sx={{
              position: 'absolute',
              right: 4,
              bottom: fraction > 0 ? 7 : 4,
              px: 0.5,
              borderRadius: '4px',
              bgcolor: '#000000CC',
              color: 'white',
              fontSize: 11,
              fontWeight: 600,
              lineHeight: '18px',
            }}
          >
            {toHHMMSS(info.duration)}
          </Box>
        )}
        {fraction > 0 && (
          <Box sx={{ position: 'absolute', left: 0, right: 0, bottom: 0, height: 3, bgcolor: '#FFFFFF33' }}>
            <Box
              sx={{
                width: `${Math.round(fraction * 100)}%`,
                height: '100%',
                bgcolor: finished ? 'white' : '#FF3729',
              }}
            />
          </Box>
        )}
      </Box>
      <Box sx={{ flex: 1, minWidth: 0 }}>
        {nowPlaying && (
          <Typography
            sx={{
              fontSize: 11,
              fontWeight: 800,
              letterSpacing: '0.08em',
              textTransform: 'uppercase',
              color: '#66B2FF',
              mb: 0.25,
            }}
          >
            Now playing
          </Typography>
        )}
        <Typography
          sx={{
            ...clampSx(2),
            fontWeight: 700,
            fontSize: 14.5,
            [PAGE_SM]: { fontSize: 16 },
            ...beside({ fontSize: 13.5 }),
            lineHeight: 1.35,
            color: dimmed ? '#FFFFFF99' : 'white',
            wordBreak: 'break-word',
          }}
        >
          {info.title || 'Untitled'}
        </Typography>
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: 0.75,
            mt: 0.4,
            color: '#FFFFFF80',
            fontSize: 13,
            flexWrap: 'wrap',
            ...beside({ fontSize: 12, gap: 0.5 }),
          }}
        >
          {date && <span>{date}</span>}
          {date && <span>·</span>}
          <span>
            {views.toLocaleString()} {views === 1 ? 'view' : 'views'}
          </span>
          {remaining && (
            <>
              <span>·</span>
              <Box component="span" sx={{ color: '#FF8A80' }}>
                {remaining}
              </Box>
            </>
          )}
          {video.available === false && <span>· File missing</span>}
          {/* Made private after it was added, so this public collection keeps it from visitors. */}
          {video.withheld && <span>· Made private, hidden from visitors</span>}
        </Box>
        {info.description && (
          <Typography
            sx={{
              ...clampSx(2),
              mt: 0.5,
              fontSize: 13,
              color: '#FFFFFF99',
              lineHeight: 1.5,
              ...beside({ display: 'none' }),
            }}
          >
            {info.description}
          </Typography>
        )}
      </Box>
      {onMenu && (
        <IconButton
          className="row-menu"
          size="small"
          onClick={(e) => {
            e.stopPropagation()
            onMenu(e.currentTarget)
          }}
          aria-label="Video options"
          sx={{
            alignSelf: 'center',
            color: '#FFFFFF80',
            opacity: { xs: 1, md: 0 },
            // A touch screen can't hover to reveal it, whatever its width.
            '@media (hover: none)': { opacity: 1 },
            transition: 'opacity 0.15s ease',
            '&:hover': { color: 'white' },
          }}
        >
          <MoreVertIcon fontSize="small" />
        </IconButton>
      )}
    </Box>
  )
}

export default CollectionVideoRow
