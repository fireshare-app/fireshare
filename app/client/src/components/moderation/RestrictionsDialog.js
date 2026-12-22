import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import Dialog from '@mui/material/Dialog'
import { CommentService } from '../../services'
import { Avatar, LIVE_COLORS as C, RoleBadge } from '../live/liveUi'

/** The time a timeout ends, with the day when it isn't today. */
const endOf = (value) => {
  const d = new Date(value)
  const time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
  return d.toDateString() === new Date().toDateString() ? time : `${d.toLocaleDateString([], { weekday: 'long' })}, ${time}`
}

/** Everyone timed out or banned, in live chat and under videos alike, and lifting it. */
export default function RestrictionsDialog({ open, onClose }) {
  const [rows, setRows] = React.useState(null)
  const load = React.useCallback(() => {
    CommentService.getRestrictions()
      .then((r) => setRows(r.data))
      .catch(() => setRows([]))
  }, [])
  React.useEffect(() => {
    if (open) load()
  }, [open, load])
  const lift = async (id) => {
    await CommentService.liftRestriction(id).catch(() => {})
    load()
  }
  return (
    <Dialog
      open={open}
      onClose={onClose}
      PaperProps={{ sx: { bgcolor: C.chat, border: `1px solid ${C.border}`, borderRadius: '14px', width: 420 } }}
    >
      <Box sx={{ p: '18px 20px 8px', fontSize: 17, fontWeight: 700 }}>Timed out and banned</Box>
      <Box sx={{ px: '20px', pb: '6px', fontSize: 13, color: C.muted }}>
        For comments and live chat alike. Guests are held to it by IP address. Lifting one takes effect at once.
      </Box>
      <Box sx={{ px: '12px', pb: '14px', maxHeight: 360, overflowY: 'auto' }}>
        {rows === null && <Box sx={{ p: '12px', color: C.muted, fontSize: 14 }}>Loading…</Box>}
        {rows?.length === 0 && <Box sx={{ p: '12px', color: C.muted, fontSize: 14 }}>No one is timed out or banned.</Box>}
        {rows?.map((r) => (
          <Box
            key={r.id}
            sx={{
              display: 'flex',
              alignItems: 'center',
              gap: '10px',
              p: '10px 8px',
              borderTop: `1px solid ${C.rowBorder}`,
            }}
          >
            <Avatar name={r.name} size={26} />
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Box sx={{ fontWeight: 600, fontSize: 14 }}>
                {r.name || 'Someone'} {r.guest && <RoleBadge role="guest" />}
              </Box>
              <Box sx={{ fontSize: 12.5, color: C.faint }}>
                {r.kind === 'ban' ? 'Banned' : `Timed out until ${endOf(r.until)}`}
              </Box>
            </Box>
            {r.can_lift !== false && (
              <ButtonBase
                onClick={() => lift(r.id)}
                sx={{
                  px: '10px',
                  height: 30,
                  borderRadius: '7px',
                  border: `1px solid ${C.border}`,
                  fontSize: 13,
                  fontWeight: 600,
                }}
              >
                Lift
              </ButtonBase>
            )}
          </Box>
        ))}
      </Box>
    </Dialog>
  )
}
