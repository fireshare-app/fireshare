import React from 'react'
import Box from '@mui/material/Box'
import { Link } from 'react-router-dom'
import { SettingsPage, SettingsCard, Pill, SButton, monoSx, SETTINGS_COLORS as C } from '../SettingsUI'
import UserAvatar from '../../user/UserAvatar'
import { useHover } from '../../../common/movingPicture'
import ChangePassword from '../ChangePassword'
import SecuritySettings from '../SecuritySettings'

// Who you are signed in as, so it's clear whose password this page changes.
function AccountCard({ user, isAdmin }) {
  const [overName, hover] = useHover()
  if (!user) return null
  const name = user.name || user.display_name || user.username
  return (
    <SettingsCard
      sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap', p: { xs: '16px', sm: '18px 20px' } }}
    >
      <UserAvatar user={user} size={48} radius="50%" fontSize={17} play={overName} />
      <Box sx={{ flex: '1 1 200px', minWidth: 0 }}>
        <Box sx={{ fontSize: 16, fontWeight: 600 }}>
          <span {...hover}>{name}</span>
        </Box>
        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mt: '4px', flexWrap: 'wrap' }}>
          <Box component="span" sx={{ ...monoSx, color: C.muted }}>
            @{user.username}
          </Box>
          {isAdmin && (
            <Pill tone="blue" dot={false}>
              Administrator
            </Pill>
          )}
        </Box>
      </Box>
      <SButton component={Link} to={`/profile/${encodeURIComponent(user.username)}`}>
        View profile
      </SButton>
    </SettingsCard>
  )
}

export default function SecurityPane({ currentUser, isAdmin }) {
  return (
    <SettingsPage
      title="Sign-in & security"
      description="Your password and two-factor authentication. These apply to your account only."
    >
      <AccountCard user={currentUser} isAdmin={isAdmin} />
      <ChangePassword />
      <SecuritySettings />
    </SettingsPage>
  )
}
