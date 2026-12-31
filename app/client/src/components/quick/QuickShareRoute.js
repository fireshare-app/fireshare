import React from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import MainNavbar from '../nav/MainNavbar'
import { Box } from '@mui/material'
import { StandalonePage } from './quickUi'
import QuickShare from '../../views/QuickShare'
import QuickShareAdmin from '../../views/QuickShareAdmin'

/** The upload page, or with `all`, everyone's uploads. Where visitors don't get the library
 * (Settings → Access), theirs has no sidebar: there is nothing else to go to but the login page. */
export default function QuickShareRoute({ all, collapsed, ...user }) {
  // From "/", with Quick Share at the top of the sidebar.
  const landed = useLocation().state?.landing === true
  if (all && !user.isAdmin) return <Navigate to="/quick" replace />
  if (landed && user.account) return <Navigate to="/account" replace />
  if (landed && !user.authenticated && user.front === 'hearth') return <Navigate to="/hearth" replace />
  if (!user.authenticated && user.ownPage) {
    const own = user.front === 'quick_share'
    const login = user.loginAllowed && (!own || user.quickShareLogin) ? { label: 'Login', to: '/login' } : null
    return (
      <StandalonePage home={own ? '/quick' : '/'} action={user.account ? { label: 'Your account', to: '/account' } : login}>
        <Box sx={{ pt: { xs: 2.5, sm: 6 } }}>
          <QuickShare {...user} />
        </Box>
      </StandalonePage>
    )
  }
  return (
    <MainNavbar {...user} page="/quick" collapsed={collapsed} searchable={Boolean(all)} searchPlaceholder="Search quick shares..." hideTopBar={!all}>
      {all ? <QuickShareAdmin /> : <QuickShare />}
    </MainNavbar>
  )
}
