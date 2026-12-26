import React from 'react'
import { Navigate } from 'react-router-dom'
import MainNavbar from '../nav/MainNavbar'
import { Box } from '@mui/material'
import { StandalonePage } from './quickUi'
import QuickShare from '../../views/QuickShare'
import QuickShareAdmin from '../../views/QuickShareAdmin'

/** The upload page, or with `all`, everyone's uploads. Where visitors see only Quick Share,
 * theirs has no sidebar: there is nothing else to go to but the login page. */
export default function QuickShareRoute({ all, collapsed, ...user }) {
  if (all && !user.isAdmin) return <Navigate to="/quick" replace />
  if (!user.authenticated && user.quickShareOnly)
    return (
      <StandalonePage home="/quick" action={user.loginAllowed && user.quickShareLogin ? { label: 'Login', to: '/login' } : null}>
        <Box sx={{ pt: { xs: 2.5, sm: 6 } }}>
          <QuickShare {...user} />
        </Box>
      </StandalonePage>
    )
  return (
    <MainNavbar {...user} page="/quick" collapsed={collapsed} searchable={Boolean(all)} searchPlaceholder="Search quick shares..." hideTopBar={!all}>
      {all ? <QuickShareAdmin /> : <QuickShare />}
    </MainNavbar>
  )
}
