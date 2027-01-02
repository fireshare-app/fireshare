import React from 'react'
import { createPortal } from 'react-dom'
import Box from '@mui/material/Box'
import useMediaQuery from '@mui/material/useMediaQuery'
import CheckIcon from '@mui/icons-material/Check'
import FlagOutlinedIcon from '@mui/icons-material/FlagOutlined'
import { LiveStreamService } from '../../services'
import { showToast } from '../../common/trash'
import { SButton } from '../settings/SettingsUI'
import { ControlButton } from './PlayerChrome'
import { fieldSx } from './chat/parts'
import { clock } from './liveUi'

// Long enough to notice the card and start typing; typing keeps it.
const CARD_MS = 10000

/** What the flag on the live player and its `b` key do: mark the moment on screen at once,
 * then offer to name it. `mark(moment)` posts it. */
export function useMark(mark, moment) {
  const [marked, setMarked] = React.useState(null)
  const latest = React.useRef()
  latest.current = { mark, moment }
  const start = React.useCallback(async () => {
    const { mark: post, moment: now } = latest.current
    if (!post) return
    try {
      setMarked((await post(now())).data)
    } catch (e) {
      const reason = typeof e.response?.data === 'string' && e.response.status < 500 ? e.response.data : null
      showToast({ severity: 'error', message: reason || 'The moment couldn’t be marked. Try again.' })
    }
  }, [])
  const stop = React.useCallback(() => setMarked(null), [])
  return { allowed: Boolean(mark), marked, start, stop }
}

function MarkedCard({ marked, onClose, sx }) {
  const [label, setLabel] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const ref = React.useRef(null)
  React.useEffect(() => {
    if (label || busy) return undefined
    const t = setTimeout(onClose, CARD_MS)
    return () => clearTimeout(t)
  }, [label, busy, onClose])
  React.useEffect(() => ref.current?.focus({ preventScroll: true }), [])
  const run = async (request, failed) => {
    setBusy(true)
    try {
      await request()
      onClose()
    } catch {
      setBusy(false)
      showToast({ severity: 'error', message: failed })
    }
  }
  return (
    <Box
      component="form"
      role="dialog"
      aria-label={`Marked at ${clock(marked.at)}`}
      onSubmit={(e) => {
        e.preventDefault()
        if (!label.trim()) onClose()
        else run(() => LiveStreamService.renameMarker(marked.id, label), 'The name couldn’t be saved. Try again.')
      }}
      onKeyDown={(e) => {
        e.stopPropagation()
        if (e.key === 'Escape') onClose()
      }}
      sx={{
        p: '14px',
        borderRadius: '12px',
        bgcolor: 'rgb(var(--fs-raised))',
        border: '1px solid rgb(var(--fs-edge))',
        boxShadow: '0 18px 44px rgba(0,0,0,0.55)',
        color: 'rgb(var(--fs-text))',
        cursor: 'default',
        ...sx,
      }}
    >
      <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: 14, fontWeight: 700 }}>
        <CheckIcon sx={{ fontSize: 18, color: 'var(--fs-good, #4ADE80)' }} />
        Marked at {clock(marked.at)}
      </Box>
      <Box
        component="input"
        ref={ref}
        aria-label="Name this marker"
        placeholder="Name it (optional)"
        autoComplete="off"
        maxLength={100}
        value={label}
        onChange={(e) => setLabel(e.target.value)}
        sx={{ ...fieldSx, mt: '10px' }}
      />
      <Box sx={{ display: 'flex', gap: '8px', mt: '10px' }}>
        <SButton variant="primary" size="sm" type="submit" disabled={busy}>
          {label.trim() ? 'Save name' : 'Done'}
        </SButton>
        <SButton
          variant="ghost"
          size="sm"
          disabled={busy}
          onClick={() => run(() => LiveStreamService.removeMarker(marked.id), 'The mark couldn’t be removed. Try again.')}
        >
          Undo
        </SButton>
      </Box>
    </Box>
  )
}

export default function MarkButton({ mark }) {
  const phone = useMediaQuery('(max-width: 599.95px)')
  if (!mark.allowed) return null
  const open = Boolean(mark.marked)
  const card = open && (
    <MarkedCard
      key={mark.marked.id}
      marked={mark.marked}
      onClose={mark.stop}
      sx={
        phone
          ? { position: 'fixed', left: 12, right: 12, bottom: 12, zIndex: 1300 }
          : { position: 'absolute', right: -60, bottom: 52, width: 270 }
      }
    />
  )
  return (
    <Box sx={{ position: 'relative', flexShrink: 0 }}>
      <ControlButton
        label="Mark this moment (b)"
        onClick={mark.start}
        sx={open ? { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.10)' } : undefined}
      >
        <FlagOutlinedIcon sx={{ fontSize: '21px !important' }} />
      </ControlButton>
      {phone && open ? createPortal(card, document.body) : card}
    </Box>
  )
}
