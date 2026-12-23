import React from 'react'
import { Box } from '@mui/material'
import LinkOffIcon from '@mui/icons-material/LinkOff'
import TimerOutlinedIcon from '@mui/icons-material/TimerOutlined'
import { DisableDragDrop } from '../components/utils/GlobalDragDropOverlay'
import EmptyState from '../components/ui/EmptyState'

/**
 * A share link that has ended, or the own link of a video that opens only by the links its
 * owner makes. Neither says which video it was, or whose.
 */
export default function LinkEnded({ expired, videoId, authenticated }) {
  const home = { label: 'Back to home', to: '/' }
  return (
    <DisableDragDrop>
      <Box sx={{ minHeight: '100vh', display: 'grid', placeItems: 'center', px: 2 }}>
        {expired ? (
          <EmptyState
            framed={false}
            icon={TimerOutlinedIcon}
            title="This link has expired"
            description="Links like this work for a limited time. Ask the person who shared it for a new one."
            primaryAction={home}
            sx={{ maxWidth: 560 }}
          />
        ) : (
          <EmptyState
            framed={false}
            icon={LinkOffIcon}
            title="This video isn’t available"
            description={
              authenticated
                ? 'It opens only through a link from its owner.'
                : 'It opens only through a link from its owner. If it’s yours, sign in to watch it.'
            }
            primaryAction={
              authenticated ? home : { label: 'Sign in', to: `/login?next=${encodeURIComponent(`/watch/${videoId}`)}` }
            }
            secondaryAction={authenticated ? null : home}
            sx={{ maxWidth: 560 }}
          />
        )}
      </Box>
    </DisableDragDrop>
  )
}
