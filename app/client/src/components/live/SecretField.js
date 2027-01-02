import React from 'react'
import Box from '@mui/material/Box'
import { IconBtn, monoSx } from '../settings/SettingsUI'
import { CopyIcon, EyeIcon, EyeOffIcon } from '../settings/settingsIcons'
import { copyToClipboard } from '../../common/utils'

// The OBS fields a streamer copies (Server, Stream key, a private room's link), for
// Settings › Live streaming and a room's Stream setup.

export function SecretField({ value, secret, label, sx }) {
  const [shown, setShown] = React.useState(!secret)
  const [copied, setCopied] = React.useState(false)
  const display = shown ? value : value ? value.replace(/(key=).*/, (_, k) => k + '•'.repeat(12)) : ''
  return (
    <Box
      sx={{
        display: 'flex',
        alignItems: 'center',
        gap: '2px',
        height: 38,
        pl: '12px',
        pr: '3px',
        borderRadius: '9px',
        border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.16)',
        bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.04)',
        width: { xs: '100%', sm: 320 },
        minWidth: 0,
        ...sx,
      }}
    >
      <Box
        sx={{ ...monoSx, flex: 1, minWidth: 0, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}
        aria-label={label}
      >
        {display || '…'}
      </Box>
      {secret && (
        <IconBtn size={30} aria-label={shown ? `Hide ${label}` : `Show ${label}`} onClick={() => setShown((s) => !s)}>
          {shown ? <EyeOffIcon /> : <EyeIcon />}
        </IconBtn>
      )}
      <IconBtn
        size={30}
        aria-label={copied ? 'Copied' : `Copy ${label}`}
        onClick={() => {
          copyToClipboard(value)
          setCopied(true)
          setTimeout(() => setCopied(false), 1500)
        }}
      >
        <CopyIcon />
      </IconBtn>
    </Box>
  )
}

export const RefreshGlyph = () => (
  <Box component="svg" viewBox="0 0 24 24" sx={{ fill: 'none', stroke: 'currentColor', strokeWidth: 1.8 }}>
    <path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7" />
  </Box>
)
