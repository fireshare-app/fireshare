import React from 'react'
import { Box } from '@mui/material'
import LinkOffIcon from '@mui/icons-material/LinkOff'
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline'
import RefreshIcon from '@mui/icons-material/Refresh'
import { DisableDragDrop } from '../components/utils/GlobalDragDropOverlay'
import EmptyState from '../components/ui/EmptyState'

// The one "there is nothing at this address" page: an unknown URL, a video,
// image, collection, folder or profile that is gone or not shared, or a load that
// failed (error). It is the shared empty state, centred in the page.
const NotFound = ({ title, body, icon, error = false, backTo = '/', backLabel = 'Back to home' }) => {
  const back = { label: backLabel, to: backTo }
  return (
    <DisableDragDrop>
      <Box
        sx={{
          minHeight: 'calc(100vh - 128px)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          px: 2,
        }}
      >
        <EmptyState
          framed={false}
          icon={icon || (error ? ErrorOutlineIcon : LinkOffIcon)}
          title={title || (error ? 'Something went wrong' : 'Page not found')}
          description={
            body ||
            (error
              ? 'This page couldn’t be loaded. Check your connection and try again.'
              : 'The page you’re looking for doesn’t exist, or the link is incorrect.')
          }
          primaryAction={error ? { label: 'Try again', icon: RefreshIcon, onClick: () => window.location.reload() } : back}
          secondaryAction={error ? back : null}
          sx={{ maxWidth: 560 }}
        />
      </Box>
    </DisableDragDrop>
  )
}

export default NotFound
