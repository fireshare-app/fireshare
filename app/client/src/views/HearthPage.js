import React from 'react'
import { Link as RouterLink, Navigate } from 'react-router-dom'
import { Helmet } from 'react-helmet'
import Box from '@mui/material/Box'
import logo from '../assets/logo.png'
import GetHearth from '../components/hearth/GetHearth'
import { SButton, settingsLinkSx, SETTINGS_COLORS as C } from '../components/settings/SettingsUI'
import { DisableDragDrop } from '../components/utils/GlobalDragDropOverlay'
import { inviteUrl } from '../common/hearth'
import { signupLabel } from '../common/signup'
import { loadUiConfig } from '../common/uiConfig'
import { HearthService } from '../services'

const initials = (name) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => Array.from(word)[0])
    .join('')
    .toUpperCase() || '?'

/** What people who can't use the website see at this server's address, where that is chosen
 * under Settings → Access: how to get to it with Hearth. Looks like the invite page
 * (templates/join.html). */
export default function HearthPage({ authenticated, account, loginAllowed }) {
  const [page, setPage] = React.useState(null)
  const [config, setConfig] = React.useState(null)
  const [off, setOff] = React.useState(false)

  React.useEffect(() => {
    let current = true
    // What is on is read again: this page is where people land, with an old copy cached.
    Promise.all([HearthService.getPage().then((res) => res.data), loadUiConfig().catch(() => ({}))])
      .then(([about, conf]) => {
        if (!current) return
        setPage(about)
        setConfig(conf)
      })
      .catch((err) => {
        if (!current) return
        // Hearth is turned off here, so there is no such page.
        if (err.response?.status === 404) setOff(true)
        else {
          setPage({ name: 'Fireshare', picture: null, invite: null })
          setConfig({})
        }
      })
    return () => {
      current = false
    }
  }, [])

  if (off) return <Navigate to="/" replace />
  if (!page) return null

  const signIn = authenticated
    ? { to: '/', label: 'Open the website' }
    : account
      ? { to: '/account', label: 'Your account' }
      : loginAllowed
        ? { to: '/login', label: config.website?.access === 'admins' ? 'Administrator sign-in' : 'Sign in' }
        : null
  const signup = loginAllowed && !authenticated && !account ? signupLabel(config.account_signup) : null
  const quick = config.quick_share?.enabled

  return (
    <DisableDragDrop>
      <Helmet>
        <title>{page.name}</title>
      </Helmet>
      <Box
        component="main"
        sx={{
          position: 'relative',
          height: '100%',
          overflowY: 'auto',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          px: 3,
          pt: { xs: 4, sm: 5 },
          pb: 3,
          color: C.muted,
          background:
            'radial-gradient(ellipse 80% 50% at 50% -10%, rgb(var(--fs-accent-strong) / 0.2) 0%, transparent 70%), rgb(var(--fs-panel))',
        }}
      >
        <Box sx={{ width: '100%', maxWidth: 432, my: 'auto', textAlign: 'center' }}>
          <Box
            aria-hidden
            sx={{
              width: 92,
              height: 92,
              mx: 'auto',
              mb: '20px',
              display: 'grid',
              placeItems: 'center',
              borderRadius: '24px',
              overflow: 'hidden',
              background: page.picture ? 'none' : 'linear-gradient(135deg, #a800cf, #db2a35)',
              color: '#fff',
              fontSize: 32,
              fontWeight: 700,
              boxShadow: '0 0 0 1px rgb(var(--fs-tint, var(--fs-text)) / 0.1), 0 18px 44px rgba(0,0,0,0.45)',
            }}
          >
            {page.picture ? (
              <Box
                component="img"
                src={page.picture}
                alt=""
                sx={{ width: '100%', height: '100%', objectFit: 'cover' }}
              />
            ) : (
              initials(page.name)
            )}
          </Box>
          <Box
            component="h1"
            sx={{
              m: 0,
              color: 'rgb(var(--fs-text))',
              fontWeight: 800,
              fontSize: Array.from(page.name).length > 22 ? { xs: 25, sm: 30 } : { xs: 32, sm: 40 },
              lineHeight: 1.12,
              letterSpacing: '-0.025em',
              textWrap: 'balance',
              overflowWrap: 'anywhere',
            }}
          >
            {page.name}
          </Box>
          <Box component="p" sx={{ m: 0, mt: '12px', fontSize: 16, lineHeight: 1.5, textWrap: 'balance' }}>
            This server is used through Hearth, the desktop app.
          </Box>
          {page.invite && (
            <SButton
              component="a"
              href={inviteUrl(page.invite)}
              variant="primary"
              sx={{ width: '100%', height: 48, mt: '24px', fontSize: 15, borderRadius: '12px' }}
            >
              Join this server
            </SButton>
          )}
          <Box
            sx={{
              mt: page.invite ? '14px' : '26px',
              p: { xs: '18px', sm: '22px' },
              border: `1px solid ${C.cardBorder}`,
              borderRadius: '18px',
              bgcolor: 'rgb(var(--fs-card) / 0.72)',
            }}
          >
            <GetHearth main={!page.invite} />
          </Box>
          {(signup || quick) && (
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, mt: '14px' }}>
              {signup && (
                <SButton component={RouterLink} to="/request-account" sx={{ flex: '1 1 180px', height: 44 }}>
                  {signup}
                </SButton>
              )}
              {quick && (
                <SButton component={RouterLink} to="/quick" sx={{ flex: '1 1 180px', height: 44 }}>
                  Quick Share
                </SButton>
              )}
            </Box>
          )}
        </Box>
        <Box
          component="footer"
          sx={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '6px 18px',
            pt: 4,
            fontSize: 13,
            color: C.faint,
            '& a': { ...settingsLinkSx, py: '6px' },
          }}
        >
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Box component="img" src={logo} alt="" sx={{ height: 20 }} />
            <span>
              Powered by{' '}
              <Box component="b" sx={{ color: C.soft, fontWeight: 600 }}>
                Fireshare
              </Box>
            </span>
          </Box>
          {signIn && <RouterLink to={signIn.to}>{signIn.label}</RouterLink>}
        </Box>
      </Box>
    </DisableDragDrop>
  )
}
