import React from 'react'
import { createPortal } from 'react-dom'
import { useLocation, useNavigate } from 'react-router-dom'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import Tooltip from '@mui/material/Tooltip'
import useMediaQuery from '@mui/material/useMediaQuery'
import ContentCutIcon from '@mui/icons-material/ContentCut'
import { SButton } from '../../settings/SettingsUI'
import { LIVE_COLORS as C } from '../liveUi'

/** Clip needs an account: said where it was pressed, or along the bottom of a phone. */
function SignInCard({ phone, onClose }) {
  const navigate = useNavigate()
  const { pathname, search } = useLocation()
  const ref = React.useRef(null)
  React.useEffect(() => {
    ref.current?.querySelector('button')?.focus()
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  const card = (
    <Box
      ref={ref}
      role="dialog"
      aria-label="Sign in to clip this"
      sx={{
        ...(phone
          ? { position: 'fixed', left: 12, right: 12, bottom: 12, zIndex: 1300 }
          : { position: 'absolute', right: 0, bottom: 52, width: 268 }),
        p: '14px',
        borderRadius: '12px',
        bgcolor: 'rgb(var(--fs-raised))',
        border: '1px solid rgb(var(--fs-edge))',
        boxShadow: '0 18px 44px rgba(0, 0, 0, 0.55)',
        color: 'rgb(var(--fs-text))',
        cursor: 'default',
      }}
    >
      <Box sx={{ fontSize: 14, fontWeight: 700 }}>Sign in to clip this</Box>
      <Box sx={{ fontSize: 13, color: C.muted, mt: '4px', lineHeight: 1.5 }}>
        Clips are saved to your videos, so they need an account.
      </Box>
      <Box sx={{ display: 'flex', gap: '8px', mt: '12px' }}>
        <SButton
          variant="primary"
          size="sm"
          onClick={() => navigate(`/login?next=${encodeURIComponent(pathname + search)}`)}
        >
          Sign in
        </SButton>
        <SButton variant="ghost" size="sm" onClick={onClose}>
          Not now
        </SButton>
      </Box>
    </Box>
  )
  return phone ? createPortal(card, document.body) : card
}

/** What the player's Clip button and its `c` key do. `clip` is what the page passes the
 * player: {allowed: 'yes' or 'signin', onClip}, or nothing where the visitor can't clip. */
export function useClip(clip, press) {
  const [asking, setAsking] = React.useState(false)
  const latest = React.useRef()
  latest.current = { clip, press }
  const start = React.useCallback(() => {
    const now = latest.current
    if (!now.clip?.allowed) return
    // A dialog can't be seen over a full-screen player.
    if (document.fullscreenElement) document.exitFullscreen?.()
    if (now.clip.allowed === 'signin') setAsking((a) => !a)
    else now.press()
  }, [])
  const stop = React.useCallback(() => setAsking(false), [])
  return { allowed: Boolean(clip?.allowed), asking, start, stop }
}

/** Beside the player's other controls: an icon and a word, so it is found the first time. */
export default function ClipButton({ clip, tip }) {
  const phone = useMediaQuery('(max-width: 599.95px)')
  if (!clip.allowed) return null
  return (
    <Box sx={{ position: 'relative', flexShrink: 0 }}>
      <Tooltip title={tip} placement="top" disableInteractive>
        <ButtonBase
          aria-label="Clip (c)"
          aria-expanded={clip.asking || undefined}
          onClick={clip.start}
          sx={{
            height: 34,
            px: phone ? 0 : '10px',
            width: phone ? 34 : 'auto',
            gap: '7px',
            borderRadius: '8px',
            color: 'rgb(var(--fs-text))',
            fontFamily: 'inherit',
            fontSize: 13.5,
            fontWeight: 700,
            bgcolor: clip.asking ? 'rgb(var(--fs-tint, var(--fs-text)) / 0.10)' : 'transparent',
            '&:hover': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.10)' },
            '& svg': { fontSize: phone ? 20 : 18 },
          }}
        >
          <ContentCutIcon />
          {!phone && 'Clip'}
        </ButtonBase>
      </Tooltip>
      {clip.asking && <SignInCard phone={phone} onClose={clip.stop} />}
    </Box>
  )
}
