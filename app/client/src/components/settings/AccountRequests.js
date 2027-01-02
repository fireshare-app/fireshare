import React from 'react'
import { Box, Button, ButtonBase, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from '@mui/material'
import { UserService } from '../../services'
import PermissionPicker from './PermissionPicker'
import UserAvatar from '../user/UserAvatar'
import { dialogPaperSx, dialogTitleSx } from '../../common/modalStyles'
import { WAITS_BECAUSE } from '../../common/signup'
import { SButton, relativeTime, SETTINGS_COLORS as C } from './SettingsUI'

/**
 * The people waiting for an account, above the user list: approve one, choosing what
 * the account may do, or deny it. Nothing is shown while nobody waits.
 */
export default function AccountRequests({ requests, defaultPermissions, access, onAnswered, onError }) {
  const [approving, setApproving] = React.useState(null)
  const [denying, setDenying] = React.useState(null)
  // The address everyone from is to be denied.
  const [denyingFrom, setDenyingFrom] = React.useState(null)
  const [permissions, setPermissions] = React.useState([])
  const [busy, setBusy] = React.useState(false)

  const answer = async (send, message) => {
    setBusy(true)
    try {
      await send()
      setApproving(null)
      setDenying(null)
      setDenyingFrom(null)
      onAnswered(message)
    } catch (err) {
      onError(err, 'Could not answer that request.')
    }
    setBusy(false)
  }

  if (requests.length === 0) return null

  const from = (ip) => requests.filter((r) => r.ip === ip).length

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
              <Typography sx={{ mt: 0.25, fontSize: 13.5, color: 'rgb(var(--fs-soft))', overflowWrap: 'anywhere' }}>
                {r.bio}
              </Typography>
            )}
            <Typography sx={{ mt: 0.25, fontSize: 12.5, color: C.muted }}>
              {relativeTime(r.created_at)} · from {r.ip}
              {from(r.ip) > 1 && (
                <>
                  {' · '}
                  <ButtonBase
                    onClick={() => setDenyingFrom(r.ip)}
                    sx={{ fontSize: 'inherit', fontFamily: 'inherit', color: C.link, borderRadius: '4px', verticalAlign: 'baseline' }}
                  >
                    Deny all {from(r.ip)} from there
                  </ButtonBase>
                </>
              )}
            </Typography>
            {WAITS_BECAUSE[r.reason] && (
              <Typography sx={{ mt: 0.25, fontSize: 12.5, color: C.warn }}>{WAITS_BECAUSE[r.reason]}</Typography>
            )}
          </Box>
          <Box sx={{ display: 'flex', gap: 1 }}>
            <SButton size="sm" onClick={() => setDenying(r)}>
              Deny
            </SButton>
            <SButton
              size="sm"
              variant="primary"
              onClick={() => {
                setPermissions(defaultPermissions)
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
          <Typography sx={{ fontSize: 13.5, color: 'rgb(var(--fs-muted))', mb: 2 }}>
            They can sign in right away with the password they chose. Pick what the account may do; you can change it
            later.
          </Typography>
          {permissions.length === 0 && (
            <Typography sx={{ fontSize: 12.5, color: 'rgb(var(--fs-muted))', mb: 1.5 }}>
              Without any of these, an account has a profile and can comment and react. It only sees what is public.
            </Typography>
          )}
          <PermissionPicker access={access} value={permissions} onChange={setPermissions} />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setApproving(null)} disabled={busy} sx={{ color: 'rgb(var(--fs-muted))' }}>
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
          <Typography sx={{ fontSize: 13.5, color: 'rgb(var(--fs-muted))' }}>
            Their request is deleted. They aren’t told, and they can ask again.
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDenying(null)} disabled={busy} sx={{ color: 'rgb(var(--fs-muted))' }}>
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

      <Dialog
        open={Boolean(denyingFrom)}
        onClose={() => !busy && setDenyingFrom(null)}
        fullWidth
        maxWidth="xs"
        PaperProps={{ sx: dialogPaperSx }}
      >
        <DialogTitle sx={dialogTitleSx}>Deny everyone from {denyingFrom}?</DialogTitle>
        <DialogContent>
          <Typography sx={{ fontSize: 13.5, color: 'rgb(var(--fs-muted))' }}>
            The {from(denyingFrom)} requests from this address are deleted:{' '}
            {requests
              .filter((r) => r.ip === denyingFrom)
              .map((r) => `@${r.username}`)
              .join(', ')}
            . They can ask again.
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDenyingFrom(null)} disabled={busy} sx={{ color: 'rgb(var(--fs-muted))' }}>
            Cancel
          </Button>
          <Button
            variant="contained"
            color="error"
            disabled={busy}
            onClick={() =>
              answer(
                () => UserService.denyAccountRequestsFrom(denyingFrom),
                `Denied the requests from ${denyingFrom}.`,
              )
            }
          >
            {busy ? 'Denying…' : 'Deny all'}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}
