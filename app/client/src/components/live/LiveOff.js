import React from 'react'
import Box from '@mui/material/Box'
import SensorsOffIcon from '@mui/icons-material/SensorsOff'
import EmptyState from '../ui/EmptyState'
import { LIVE_COLORS as C } from './liveUi'

/**
 * The Live page of a server without live streaming (ENABLE_LIVE_STREAMING=false). An
 * administrator is told why, in the operator's own words when LIVE_STREAMING_OFF_MESSAGE
 * has any (a host whose plan doesn't include it), and where to hide the page. Anyone else
 * only learns there is none.
 */
export default function LiveOff({ isAdmin, message }) {
  return (
    <Box sx={{ bgcolor: C.page, minHeight: '100vh', p: { xs: 2, md: 3 } }}>
      <EmptyState
        icon={SensorsOffIcon}
        title={isAdmin ? 'Live streaming is off' : 'No live streaming here'}
        description={
          isAdmin
            ? message || (
                <>
                  This server’s <code>ENABLE_LIVE_STREAMING</code> environment variable turns it off. Remove it and
                  restart Fireshare to stream from here.
                </>
              )
            : 'This Fireshare doesn’t have live streams.'
        }
        secondaryAction={isAdmin ? { label: 'Hide this page', to: '/settings?tab=sidebar' } : undefined}
      />
    </Box>
  )
}
