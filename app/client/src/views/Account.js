import React from 'react'
import { Link as RouterLink, Navigate } from 'react-router-dom'
import { Helmet } from 'react-helmet'
import Box from '@mui/material/Box'
import { AuthService } from '../services'
import { useHover } from '../common/movingPicture'
import { quickShareOn } from '../common/quickShare'
import { loadUiConfig } from '../common/uiConfig'
import { getSetting } from '../common/utils'
import ChangePassword from '../components/settings/ChangePassword'
import SecuritySettings from '../components/settings/SecuritySettings'
import { SettingsCard, SettingsSection, SButton, monoSx, SETTINGS_COLORS as C } from '../components/settings/SettingsUI'
import { StandalonePage } from '../components/quick/quickUi'
import GetHearth from '../components/hearth/GetHearth'
import UserAvatar from '../components/user/UserAvatar'
import { DisableDragDrop } from '../components/utils/GlobalDragDropOverlay'

/** The only page of the website for someone signed in who isn't an administrator, where it is
 * for administrators only: their password and two-factor, which Hearth can't change, and how to
 * get Hearth. */
export default function Account({ authenticated, account }) {
  const [config, setConfig] = React.useState(() => getSetting('ui_config') || {})
  const [overName, hover] = useHover()
  React.useEffect(() => {
    loadUiConfig()
      .then(setConfig)
      .catch(() => {})
  }, [])
  // The rest of the website is open to them, with a page for this.
  if (authenticated || !account) return <Navigate to="/settings?tab=security" replace />
  const hearth = config.hearth !== 'off'
  const signOut = async () => {
    try {
      await AuthService.logout()
    } finally {
      window.location.href = '/'
    }
  }
  return (
    <DisableDragDrop>
      <Helmet>
        <title>Your account</title>
      </Helmet>
      <Box sx={{ height: '100%', overflowY: 'auto' }}>
        <StandalonePage home="/account" action={{ label: 'Sign out', onClick: signOut }}>
          <Box
            sx={{
              width: '100%',
              maxWidth: 640,
              mx: 'auto',
              px: 2,
              pt: { xs: 2, sm: 4 },
              pb: 6,
              display: 'flex',
              flexDirection: 'column',
              gap: 4,
            }}
          >
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
              <UserAvatar user={account} size={56} radius="50%" fontSize={20} play={overName} />
              <Box sx={{ minWidth: 0 }}>
                <Box
                  component="h1"
                  sx={{ m: 0, fontSize: 24, fontWeight: 700, lineHeight: 1.3, overflowWrap: 'anywhere' }}
                >
                  <span {...hover}>{account.name}</span>
                </Box>
                <Box sx={{ ...monoSx, color: C.muted }}>@{account.username}</Box>
              </Box>
            </Box>
            <SettingsSection
              title="Use this server with Hearth"
              description={
                hearth
                  ? 'Only administrators can use the website. Use the app for the rest.'
                  : 'Only administrators can use the website, and Hearth, the desktop app, is turned off here.'
              }
            >
              {hearth && (
                <SettingsCard sx={{ p: { xs: '16px', sm: '20px' } }}>
                  <GetHearth />
                </SettingsCard>
              )}
              {quickShareOn(config) && (
                <SButton component={RouterLink} to="/quick" sx={{ alignSelf: 'flex-start' }}>
                  Open Quick Share
                </SButton>
              )}
            </SettingsSection>
            <ChangePassword />
            <SecuritySettings />
          </Box>
        </StandalonePage>
      </Box>
    </DisableDragDrop>
  )
}
