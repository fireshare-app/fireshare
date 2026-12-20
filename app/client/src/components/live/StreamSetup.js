import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import Dialog from '@mui/material/Dialog'
import Switch from '@mui/material/Switch'
import { LiveStreamService } from '../../services'
import { SecretField, RefreshGlyph } from './SecretField'
import ObsSettingsDialog from './ObsSettingsDialog'
import { roomUrl, LIVE_COLORS as C } from './liveUi'

// A room's Stream setup, for its streamer and administrators: OBS's Server and
// the streamer's own key (only the streamer sees that), who can watch, with the
// private link, and whether guests can chat. Every account that can go live sets up its own room here.

function Section({ title, description, children }) {
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
      <Box>
        <Box sx={{ fontSize: 14, fontWeight: 700 }}>{title}</Box>
        {description && <Box sx={{ fontSize: 13, color: C.muted, mt: '3px', lineHeight: 1.5 }}>{description}</Box>}
      </Box>
      {children}
    </Box>
  )
}

function SmallButton({ children, onClick, disabled, icon }) {
  return (
    <ButtonBase
      onClick={onClick}
      disabled={disabled}
      sx={{
        gap: '6px',
        height: 36,
        px: '12px',
        borderRadius: '9px',
        border: '1px solid rgba(255,255,255,0.16)',
        fontSize: 13,
        fontWeight: 600,
        whiteSpace: 'nowrap',
        '& svg': { width: 16, height: 16 },
        '&:hover': { bgcolor: 'rgba(255,255,255,0.06)' },
        '&.Mui-disabled': { opacity: 0.5 },
      }}
    >
      {icon}
      {children}
    </ButtonBase>
  )
}

function Choice({ value, onChange, options }) {
  return (
    <Box
      role="radiogroup"
      aria-label="Who can watch"
      sx={{ display: 'inline-flex', p: '3px', gap: '3px', borderRadius: '10px', bgcolor: 'rgba(255,255,255,0.06)' }}
    >
      {options.map((o) => (
        <ButtonBase
          key={o.value}
          role="radio"
          aria-checked={value === o.value}
          onClick={() => value !== o.value && onChange(o.value)}
          sx={{
            height: 32,
            px: '14px',
            borderRadius: '8px',
            fontSize: 13,
            fontWeight: 600,
            color: value === o.value ? '#0A1929' : C.muted,
            bgcolor: value === o.value ? '#fff' : 'transparent',
          }}
        >
          {o.label}
        </ButtonBase>
      ))}
    </Box>
  )
}

export default function StreamSetup({ open, onClose, room, status, onChanged }) {
  const isHost = Boolean(status?.is_host)
  const [key, setKey] = React.useState(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState(null)
  const [obsOpen, setObsOpen] = React.useState(false)
  const isPrivate = Boolean(status?.private)
  const token = status?.room_token
  const guestsCanChat = Boolean(status?.live ? status?.broadcast?.guests_can_chat : status?.next?.guests_can_chat)

  React.useEffect(() => {
    if (!open) return
    setError(null)
    if (isHost)
      LiveStreamService.getKey()
        .then((r) => setKey(r.data))
        .catch(() => setKey(null))
  }, [open, isHost])

  const act = async (fn, failure) => {
    setBusy(true)
    setError(null)
    try {
      await fn()
      onChanged?.()
    } catch {
      setError(failure)
    } finally {
      setBusy(false)
    }
  }
  const regenerateKey = () => {
    if (
      !window.confirm(
        'Make a new stream key? The old one stops working at once, and a stream using it is disconnected. Paste the new key into OBS.',
      )
    )
      return
    act(async () => setKey((await LiveStreamService.regenerateKey()).data), 'The stream key could not be changed.')
  }
  const setAccess = (access) =>
    act(() => LiveStreamService.updateRoom(room, { access }), 'Who can watch could not be changed.')
  const regenerateLink = () => {
    if (
      !window.confirm(
        'Make a new private link? The old link stops working, and anyone watching with it is disconnected.',
      )
    )
      return
    act(() => LiveStreamService.regenerateRoomLink(room), 'The link could not be changed.')
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      PaperProps={{
        sx: { bgcolor: C.chat, border: `1px solid ${C.border}`, borderRadius: '14px', width: 520, maxWidth: '94vw' },
      }}
    >
      <Box sx={{ p: '20px', display: 'flex', flexDirection: 'column', gap: '22px' }}>
        <Box>
          <Box sx={{ fontSize: 17, fontWeight: 700 }}>Stream setup</Box>
          <Box sx={{ fontSize: 13, color: C.muted, mt: '4px' }}>
            {isHost ? 'Your room' : `${status?.streamer?.name || 'This'}’s room`} · /live/{room}
          </Box>
        </Box>

        {isHost && (
          <Section
            title="Stream from OBS"
            description="In OBS, open Settings › Stream, choose Custom, and paste these two. The key is yours: anyone with it can stream to this room."
          >
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              <Box sx={{ fontSize: 12.5, color: C.muted, fontWeight: 600 }}>Server</Box>
              <SecretField value={key?.obs_server || ''} label="Server" />
              <Box sx={{ fontSize: 12.5, color: C.muted, fontWeight: 600, mt: '4px' }}>Stream key</Box>
              <Box sx={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
                <SecretField value={key?.obs_stream_key || ''} secret label="Stream key" />
                <SmallButton icon={<RefreshGlyph />} onClick={regenerateKey} disabled={busy}>
                  Regenerate
                </SmallButton>
              </Box>
              <Box sx={{ fontSize: 12.5, color: C.muted, lineHeight: 1.5 }}>
                {key?.custom_server
                  ? 'OBS needs to reach the Server above.'
                  : 'OBS needs to reach TCP port 1935 on this server.'}
              </Box>
              <Box
                sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px', mt: '4px' }}
              >
                <Box sx={{ fontSize: 13, color: C.muted }}>
                  The encoder settings that keep viewers about 2 seconds behind you.
                </Box>
                <SmallButton onClick={() => setObsOpen(true)}>Recommended OBS settings</SmallButton>
              </Box>
            </Box>
          </Section>
        )}

        <Section
          title="Who can watch"
          description={
            isPrivate
              ? 'Only people with the private link get in, and administrators. The room is left out of the Live page for everyone else.'
              : 'Anyone who can browse this Fireshare. With “Require login to browse” on, that means signed-in accounts.'
          }
        >
          <Box>
            <Choice
              value={isPrivate ? 'private' : 'public'}
              onChange={setAccess}
              options={[
                { value: 'public', label: 'Public' },
                { value: 'private', label: 'Private link' },
              ]}
            />
          </Box>
          {isPrivate && (
            <Box sx={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
              <SecretField value={token ? roomUrl(room, token) : ''} label="Private link" />
              <SmallButton icon={<RefreshGlyph />} onClick={regenerateLink} disabled={busy}>
                New link
              </SmallButton>
            </Box>
          )}
        </Section>

        <Section
          title="Chat"
          description="Whether signed-out viewers can chat here, under a nickname. They are muted and banned by IP address. Changes the stream on now too."
        >
          <Box
            component="label"
            sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px', fontSize: 14 }}
          >
            Guests can chat
            <Switch
              checked={guestsCanChat}
              disabled={busy}
              onChange={(e) =>
                act(
                  () => LiveStreamService.updateRoom(room, { guests_can_chat: e.target.checked }),
                  'The chat setting could not be changed.',
                )
              }
            />
          </Box>
        </Section>

        {error && <Box sx={{ fontSize: 13, color: C.danger }}>{error}</Box>}

        <Box sx={{ display: 'flex', justifyContent: 'flex-end' }}>
          <ButtonBase
            onClick={onClose}
            sx={{ px: '16px', height: 36, borderRadius: '8px', bgcolor: C.primary, fontWeight: 700 }}
          >
            Done
          </ButtonBase>
        </Box>
      </Box>
      <ObsSettingsDialog open={obsOpen} onClose={() => setObsOpen(false)} />
    </Dialog>
  )
}
