import React from 'react'
import { Box } from '@mui/material'
import LoginForm, { nextPath } from '../components/forms/LoginForm'
import { Navigate } from 'react-router-dom'
import { DisableDragDrop } from '../components/utils/GlobalDragDropOverlay'

const Login = function ({ authenticated, account, loginAllowed }) {
  // Non-whitelisted IPs are silently sent home, as if the login page doesn't exist.
  if (authenticated) return <Navigate to={nextPath()} replace />
  if (account) return <Navigate to="/account" replace />
  if (loginAllowed === false) return <Navigate to="/" replace />

  return (
    <DisableDragDrop>
      <Box
        className="fs-alone"
        sx={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          minHeight: '100%',
          px: 2,
          // Subtle radial glow anchored top-center, matching the app's blue palette
          background: `
            radial-gradient(ellipse 80% 50% at 50% -10%, rgb(var(--fs-accent-strong) / 0.12) 0%, transparent 70%),
            rgb(var(--fs-page))
          `,
        }}
      >
        <LoginForm />
      </Box>
    </DisableDragDrop>
  )
}

export default Login
