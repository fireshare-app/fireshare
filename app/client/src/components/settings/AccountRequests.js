import React from 'react'
import {
  Box,
  Button,
  Checkbox,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@mui/material'
import { UserService } from '../../services'
import UserAvatar from '../user/UserAvatar'
import { dialogPaperSx, dialogTitleSx } from '../../common/modalStyles'
import { SButton, relativeTime, SETTINGS_COLORS as C } from './SettingsUI'

const samePermissions = (a, b) => a.length === b.length && a.every((p) => b.includes(p))

/**
 * The people waiting for an account, above the user list: approve one, choosing what
 * the account may do, or deny it. Nothing is shown while nobody waits.
 */
export default function AccountRequests({ requests, presets, permissionList, onAnswered, onError }) {
  const [approving, setApproving] = React.useState(null)
  const [denying, setDenying] = React.useState(null)
  const [permissions, setPermissions] = React.useState([])
  const [busy, setBusy] = React.useState(false)

  // Only what signing in gives anyone, unless the administrator picks more.
  const levels = [{ key: 'basic', label: 'Basic', permissions: [] }, ...presets]
  const level = levels.find((l) => samePermissions(l.permissions, permissions))

  const answer = async (send, message) => {
    setBusy(true)
    try {
      await send()
      setApproving(null)
      setDenying(null)
      onAnswered(message)
    } catch (err) {
      onError(err, 'Could not answer that request.')
    }
    setBusy(false)
  }

  if (requests.length === 0) return null

  return (
    <Box
      component="section"
      aria-label="Account requests"
      sx={{ mb: 3, border: `1px solid ${C.cardBorder}`, borderRadius: '14px', bgcolor: C.card, overflow: 'hidden' }}
    >
      <Box sx={{ px: '20px', py: '14px', borderBottom: `1px solid ${C.rowBorder}`, fontSize: 14, fontWeight: 600 }}>
        {requests.length === 1 ? '1 person is' : `${requests.length} people are`} asking for an account
      </Box>
      {requests.map((r, i) => (
        <Box
          key={r.id}
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: 2,
            flexWrap: 'wrap',
            px: '20px',
            py: '14px',
            borderTop: i ? `1px solid ${C.rowBorder}` : 0,
          }}
        >
          <UserAvatar user={{ ...r, name: r.display_name || r.username }} size={44} />
          <Box sx={{ flex: '1 1 220px', minWidth: 0 }}>
            <Typography sx={{ fontSize: 14.5, fontWeight: 600, overflowWrap: 'anywhere' }}>
              {r.display_name || r.username}{' '}
              <Box component="span" sx={{ fontWeight: 400, color: C.muted }}>
                @{r.username}
              </Box>
            </Typography>
            {r.bio && (
              <Typography sx={{ mt: 0.25, fontSize: 13.5, color: '#CDD2D7', overflowWrap: 'anywhere' }}>
                {r.bio}
              </Typography>
            )}
            <Typography sx={{ mt: 0.25, fontSize: 12.5, color: C.muted }}>
              {relativeTime(r.created_at)} · from {r.ip}
            </Typography>
          </Box>
          <Box sx={{ display: 'flex', gap: 1 }}>
            <SButton size="sm" onClick={() => setDenying(r)}>
              Deny
            </SButton>
            <SButton
              size="sm"
              variant="primary"
              onClick={() => {
                setPermissions([])
                setApproving(r)
              }}
            >
              Approve
            </SButton>
          </Box>
        </Box>
      ))}

      <Dialog
        open={Boolean(approving)}
        onClose={() => !busy && setApproving(null)}
        fullWidth
        maxWidth="sm"
        PaperProps={{ sx: dialogPaperSx }}
      >
        <DialogTitle sx={dialogTitleSx}>Approve @{approving?.username}</DialogTitle>
        <DialogContent>
          <Typography sx={{ fontSize: 13.5, color: '#B2BAC2', mb: 2 }}>
            They can sign in right away with the password they chose. Pick what the account may do; you can change it
            later.
          </Typography>
          <ToggleButtonGroup
            size="small"
            exclusive
            aria-label="Access"
            value={level?.key || 'custom'}
            onChange={(_, v) => {
              const picked = levels.find((l) => l.key === v)
              if (picked) setPermissions([...picked.permissions])
            }}
            sx={{ flexWrap: 'wrap', mb: 1.5 }}
          >
            {levels.map((l) => (
              <ToggleButton key={l.key} value={l.key}>
                {l.label}
              </ToggleButton>
            ))}
            {!level && <ToggleButton value="custom">Custom</ToggleButton>}
          </ToggleButtonGroup>
          {level?.key === 'basic' && (
            <Typography sx={{ fontSize: 12.5, color: '#B2BAC2', mb: 1.5 }}>
              Basic accounts have a profile and can comment and react. They only see what is public.
            </Typography>
          )}
          <Box
            sx={{
              display: 'grid',
              gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' },
              border: '1px solid #1E4976',
              borderRadius: '8px',
              p: 1,
            }}
          >
            {permissionList.map((p) => (
              <FormControlLabel
                key={p.key}
                control={
                  <Checkbox
                    size="small"
                    checked={permissions.includes(p.key)}
                    onChange={() =>
                      setPermissions((now) => (now.includes(p.key) ? now.filter((x) => x !== p.key) : [...now, p.key]))
                    }
                  />
                }
                label={<Typography sx={{ fontSize: 12.5 }}>{p.label}</Typography>}
              />
            ))}
          </Box>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setApproving(null)} disabled={busy} sx={{ color: '#B2BAC2' }}>
            Cancel
          </Button>
          <Button
            variant="contained"
            disabled={busy}
            onClick={() =>
              answer(
                () => UserService.approveAccountRequest(approving.id, permissions),
                `@${approving.username} can sign in now.`,
              )
            }
          >
            {busy ? 'Approving…' : 'Approve account'}
          </Button>
        </DialogActions>
      </Dialog>

      <Dialog
        open={Boolean(denying)}
        onClose={() => !busy && setDenying(null)}
        fullWidth
        maxWidth="xs"
        PaperProps={{ sx: dialogPaperSx }}
      >
        <DialogTitle sx={dialogTitleSx}>Deny @{denying?.username}?</DialogTitle>
        <DialogContent>
          <Typography sx={{ fontSize: 13.5, color: '#B2BAC2' }}>
            Their request is deleted. They aren’t told, and they can ask again.
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDenying(null)} disabled={busy} sx={{ color: '#B2BAC2' }}>
            Cancel
          </Button>
          <Button
            variant="contained"
            color="error"
            disabled={busy}
            onClick={() =>
              answer(() => UserService.denyAccountRequest(denying.id), `Denied the request from @${denying.username}.`)
            }
          >
            {busy ? 'Denying…' : 'Deny request'}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}
