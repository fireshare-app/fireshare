import React from 'react'
import { Link } from 'react-router-dom'
import Box from '@mui/material/Box'
import ChevronRightIcon from '@mui/icons-material/ChevronRight'
import ContentCutIcon from '@mui/icons-material/ContentCut'
import { getPosterUrl, getUrl } from '../../../common/utils'
import { LIVE_COLORS as C, clock } from '../liveUi'

/** On a clip's Watch page: the stream it came from, opened at that moment. `source` is
 * the video's `clip_of`. A stream that is gone, or whose room the visitor can't open, is
 * only credited. */
export default function ClipSource({ source, videoId }) {
  const [pictured, setPictured] = React.useState(true)
  const name = source.streamer?.name
  const gone = source.state === 'gone'
  const live = source.state === 'live'
  if (gone && !name) return null
  const poster = source.poster_url ? `${getUrl()}${source.poster_url}` : getPosterUrl(videoId)
  return (
    <Box
      {...(gone ? {} : { component: Link, to: source.url })}
      sx={{
        display: 'inline-flex',
        alignSelf: 'flex-start',
        maxWidth: '100%',
        alignItems: 'center',
        gap: '12px',
        p: gone ? '8px 14px 8px 12px' : '6px 12px 6px 6px',
        borderRadius: '10px',
        border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)',
        bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.031)',
        color: 'rgb(var(--fs-text))',
        textDecoration: 'none',
        ...(!gone && {
          '&:hover': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.071)', borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.2)' },
          '&:focus-visible': { outline: '2px solid rgb(var(--fs-link))', outlineOffset: 2 },
        }),
      }}
    >
      {gone ? (
        <ContentCutIcon sx={{ fontSize: 17, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))' }} />
      ) : (
        <Box
          sx={{
            position: 'relative',
            width: 72,
            aspectRatio: '16 / 9',
            borderRadius: '6px',
            overflow: 'hidden',
            flexShrink: 0,
            bgcolor: 'rgb(var(--fs-lift))',
          }}
        >
          {pictured && (
            <Box
              component="img"
              src={poster}
              alt=""
              onError={() => setPictured(false)}
              sx={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
            />
          )}
          {live && (
            <Box
              sx={{
                position: 'absolute',
                left: 4,
                bottom: 4,
                px: '5px',
                borderRadius: '3px',
                bgcolor: C.red,
                fontSize: 9.5,
                fontWeight: 800,
                letterSpacing: '0.06em',
                lineHeight: '14px',
              }}
            >
              LIVE
            </Box>
          )}
        </Box>
      )}
      <Box sx={{ minWidth: 0 }}>
        <Box sx={{ fontSize: 12.5, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))', whiteSpace: 'nowrap' }}>
          {gone ? (
            'Clipped from a stream by'
          ) : (
            <>
              Clipped from {name}
              <Box component="span" sx={{ display: { xs: 'none', sm: 'inline' } }}>
                ’s stream
              </Box>
            </>
          )}
        </Box>
        <Box
          sx={{ fontSize: 14, fontWeight: 600, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}
        >
          {gone ? name : source.title}
        </Box>
      </Box>
      {!gone && (
        <Box
          sx={{
            ml: '10px',
            display: 'flex',
            alignItems: 'center',
            gap: '2px',
            fontSize: 13,
            fontWeight: 600,
            color: C.link,
            whiteSpace: 'nowrap',
          }}
        >
          {live ? 'Watch live' : source.state === 'vod' ? `at ${clock(source.at)}` : 'Go to the room'}
          <ChevronRightIcon sx={{ fontSize: 18 }} />
        </Box>
      )}
    </Box>
  )
}
