import React from 'react'
import { Box, Typography } from '@mui/material'
import LockOutlinedIcon from '@mui/icons-material/LockOutlined'

// Shown in place of a page that lists media when browsing needs an
// account and this visitor's IP is not allowed to log in, so sending them to the login
// page would only bounce them back. Direct links still open as normal.
const PrivateInstance = () => (
  <Box
    sx={{
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      minHeight: '100%',
      px: 3,
      textAlign: 'center',
      background: 'rgb(var(--fs-page))',
    }}
  >
    <Box sx={{ maxWidth: 420 }}>
      <LockOutlinedIcon sx={{ fontSize: 40, color: 'rgb(var(--fs-quiet, var(--fs-line) / 0.6))', mb: 1.5 }} />
      <Typography variant="h5" sx={{ color: 'rgb(var(--fs-text))', fontWeight: 700, mb: 1 }}>
        This Fireshare is private
      </Typography>
      <Typography sx={{ color: 'rgb(var(--fs-quiet, var(--fs-line) / 0.7))' }}>
        Its owner shares videos and images by direct link. Ask them for the link to what you want to see.
      </Typography>
    </Box>
  </Box>
)

export default PrivateInstance
