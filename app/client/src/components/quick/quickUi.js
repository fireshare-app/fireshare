import React from 'react'
import { Link as RouterLink } from 'react-router-dom'
import { Box } from '@mui/material'
import CheckIcon from '@mui/icons-material/Check'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import ImageOutlinedIcon from '@mui/icons-material/ImageOutlined'
import PlayArrowIcon from '@mui/icons-material/PlayArrow'
import logo from '../../assets/logo.png'
import { SButton, SETTINGS_COLORS as C } from '../settings/SettingsUI'
import { showToast } from '../../common/trash'
import { copyToClipboard } from '../../common/utils'

/** A page of its own, without the sidebar: the name on the left, one way on at the right. */
export function StandalonePage({ action, home = '/', children }) {
  return (
    <Box
      sx={{
        minHeight: '100vh',
        display: 'flex',
        flexDirection: 'column',
        color: '#fff',
        background: 'radial-gradient(ellipse 80% 50% at 50% -10%, rgb(var(--fs-accent-strong) / 0.12) 0%, transparent 70%), rgb(var(--fs-page))',
      }}
    >
      <Box
        component="header"
        sx={{ height: { xs: 56, sm: 64 }, flexShrink: 0, px: { xs: 2, sm: 3 }, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 2 }}
      >
        <Box
          component={RouterLink}
          to={home}
          sx={{ display: 'flex', alignItems: 'center', gap: 1.5, color: 'rgb(var(--fs-text))', textDecoration: 'none', fontSize: { xs: 19, sm: 22 }, fontWeight: 700 }}
        >
          <Box component="img" src={logo} alt="" sx={{ height: 34 }} />
          Fireshare
        </Box>
        {action && (
          <SButton
            {...(action.onClick
              ? { onClick: action.onClick }
              : action.href
                ? { component: 'a', href: action.href }
                : { component: RouterLink, to: action.to })}
            sx={{ height: { xs: 44, sm: 36 } }}
          >
            {action.label}
          </SButton>
        )}
      </Box>
      <Box component="main" sx={{ flex: 1, display: 'flex', flexDirection: 'column' }}>
        {children}
      </Box>
    </Box>
  )
}

/** Copies a link, and says so on the button itself. */
export function CopyButton({ url, label = 'Copy link', what = 'link', ...rest }) {
  const [copied, setCopied] = React.useState(false)
  React.useEffect(() => {
    if (!copied) return undefined
    const timer = setTimeout(() => setCopied(false), 2000)
    return () => clearTimeout(timer)
  }, [copied])
  const copy = async () => {
    try {
      await copyToClipboard(url)
      setCopied(true)
    } catch {
      showToast({ severity: 'error', message: `Couldn’t copy the ${what}. Your browser blocked it.` })
    }
  }
  return (
    <SButton onClick={copy} startIcon={copied ? <CheckIcon /> : <ContentCopyIcon />} aria-live="polite" {...rest}>
      {copied ? 'Copied' : label}
    </SButton>
  )
}

/** A small picture of an upload, or an icon for one that has none. */
export function Thumb({ src, kind, video, sx, className }) {
  const [broken, setBroken] = React.useState(false)
  React.useEffect(() => setBroken(false), [src])
  const Icon = kind === 'image' ? ImageOutlinedIcon : PlayArrowIcon
  const media = { width: '100%', height: '100%', objectFit: 'cover', display: 'block' }
  return (
    <Box
      aria-hidden
      className={className}
      sx={{ aspectRatio: '16 / 9', flexShrink: 0, overflow: 'hidden', display: 'grid', placeItems: 'center', bgcolor: 'rgb(var(--fs-outline) / 0.2)', color: C.faint, ...sx }}
    >
      {!src || broken ? (
        <Icon />
      ) : video ? (
        <Box component="video" src={`${src}#t=0.1`} muted playsInline preload="metadata" onError={() => setBroken(true)} sx={media} />
      ) : (
        <Box component="img" src={src} alt="" loading="lazy" onError={() => setBroken(true)} sx={media} />
      )}
    </Box>
  )
}
