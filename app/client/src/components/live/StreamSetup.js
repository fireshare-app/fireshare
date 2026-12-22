import React from 'react'
import Box from '@mui/material/Box'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import useMediaQuery from '@mui/material/useMediaQuery'
import { LiveStreamService } from '../../services'
import { useMobileFullScreenDialog } from '../../common/utils'
import { dialogTitleSx } from '../../common/modalStyles'
import {
  Note,
  SButton,
  Segmented,
  SettingRow,
  SettingsCard,
  TextInput,
  SwitchRow,
  SETTINGS_COLORS as C,
} from '../settings/SettingsUI'
import { SecretField, RefreshGlyph } from './SecretField'
import GamePicker from './GamePicker'
import ObsSettingsDialog from './ObsSettingsDialog'
import { roomUrl } from './liveUi'

// A room's Stream setup, for its streamer and administrators: OBS's Server and
// the streamer's own key (only the streamer sees that), who can watch, with the
// private link, and whether guests can chat. Built from the Settings pieces, so it
// reads like the rest of the app's dialogs.

function Group({ title, where, children, footnote }) {
  return (
    <Box sx={{ mt: '20px', '&:first-of-type': { mt: '8px' } }}>
      <Box sx={{ fontSize: 14, fontWeight: 700, color: C.text }}>{title}</Box>
      {where && <Box sx={{ fontSize: 12.5, color: C.faint, mt: '2px' }}>{where}</Box>}
      <SettingsCard sx={{ mt: '10px', borderRadius: '12px' }}>{children}</SettingsCard>
      {footnote && <Box sx={{ fontSize: 12.5, color: C.faint, lineHeight: 1.5, mt: '8px' }}>{footnote}</Box>}
    </Box>
  )
}

// A row whose control sits under its title, full width: the fields here are wider
// than a Settings row leaves room for beside the title.
const WIDE = { flex: '1 1 240px', width: 'auto' }

const underSx = { flexDirection: 'column', alignItems: 'stretch', gap: '10px' }

function FieldWithAction({ children, action }) {
  return (
    <Box sx={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
      {children}
      {action}
    </Box>
  )
}

export default function StreamSetup({ open, onClose, room, status, onChanged }) {
  const dialogProps = useMobileFullScreenDialog()
  const isHost = Boolean(status?.is_host)
  const [key, setKey] = React.useState(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState(null)
  const [obsOpen, setObsOpen] = React.useState(false)
  const isPrivate = Boolean(status?.private)
  const token = status?.room_token
  const narrow = useMediaQuery('(max-width: 599.95px)')
  const clipsBy = status?.clips_by || 'uploaders'
  const onlyYouClip = Boolean(status?.live && !status.broadcast?.save && clipsBy !== 'nobody')
  const whoClips = {
    uploaders: `Accounts that can upload videos, and ${isHost ? 'you' : 'the streamer'}.`,
    me: isHost ? 'Only you can clip your streams.' : 'Only the streamer can clip their streams.',
    nobody: 'No one sees the Clip button. Clips already made stay.',
  }
  const guestsCanChat = Boolean(status?.live ? status?.broadcast?.guests_can_chat : status?.next?.guests_can_chat)

  // The stream's title and game, filled once as the dialog opens: the room polls its
  // status every few seconds, and refilling from each poll would wipe the typing.
  const [title, setTitle] = React.useState('')
  const [game, setGame] = React.useState({ name: '', game_id: null })
  const statusRef = React.useRef(status)
  statusRef.current = status
  React.useEffect(() => {
    if (!open) return
    const s = statusRef.current
    setTitle(s?.title || '')
    setGame({ name: s?.game || '', game_id: s?.game_info?.id || null })
  }, [open])
  const dirty =
    title.trim() !== (status?.title || '') ||
    game.name.trim() !== (status?.game || '') ||
    (game.game_id || null) !== (status?.game_info?.id || null)
  const save = async (e) => {
    e?.preventDefault()
    if (!dirty) return onClose()
    setBusy(true)
    setError(null)
    try {
      await LiveStreamService.updateRoom(room, { title, game: game.name, game_id: game.game_id })
      onChanged?.()
      onClose()
    } catch {
      setError('The title and game could not be saved. Try again.')
    } finally {
      setBusy(false)
    }
  }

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
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth {...dialogProps}>
      <DialogTitle sx={{ ...dialogTitleSx, pb: 0 }}>
        Stream setup
        <Box sx={{ fontSize: 13, fontWeight: 400, color: C.muted, mt: '4px' }}>
          {isHost ? 'Your room' : `${status?.streamer?.name || 'This'}’s room`} · /live/{room}
        </Box>
      </DialogTitle>
      <DialogContent sx={{ pt: '8px !important' }}>
        <Group
          title="Stream"
          where={
            status?.live
              ? 'Changes the stream on now, and its saved copy.'
              : 'Shown on your room now, and carried into your stream when you go live.'
          }
        >
          <SettingRow title="Title" htmlFor="live-stream-title" sx={underSx}>
            <TextInput
              id="live-stream-title"
              value={title}
              maxLength={256}
              placeholder="What are you streaming?"
              onChange={(e) => setTitle(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && save(e)}
            />
          </SettingRow>
          <SettingRow
            title="Game"
            description={
              game.game_id
                ? 'Shown with its artwork.'
                : 'Pick one from your library or SteamGridDB for its artwork, or type any name.'
            }
            sx={underSx}
          >
            <GamePicker value={game} onChange={setGame} />
          </SettingRow>
        </Group>

        {isHost && (
          <Group
            title="Stream from OBS"
            where="OBS › Settings › Stream: choose Custom, then paste these two."
            footnote={
              key?.custom_server
                ? 'OBS needs to reach the Server above.'
                : 'OBS needs to reach TCP port 1935 on this server.'
            }
          >
            <SettingRow title="Server" sx={underSx}>
              <SecretField value={key?.obs_server || ''} label="Server" sx={{ width: '100%' }} />
            </SettingRow>
            <SettingRow
              title="Stream key"
              description="Yours alone: anyone with it can stream to this room."
              sx={underSx}
            >
              <FieldWithAction
                action={
                  <SButton startIcon={<RefreshGlyph />} onClick={regenerateKey} disabled={busy}>
                    Regenerate
                  </SButton>
                }
              >
                <SecretField value={key?.obs_stream_key || ''} secret label="Stream key" sx={WIDE} />
              </FieldWithAction>
            </SettingRow>
            <SettingRow
              title="Recommended OBS settings"
              description="The encoder settings for the lowest possible latency."
            >
              <SButton onClick={() => setObsOpen(true)}>Show</SButton>
            </SettingRow>
          </Group>
        )}

        <Group title="Who can watch">
          <SettingRow
            title={isPrivate ? 'Private link' : 'Public'}
            description={
              isPrivate
                ? `Only people with the link get in, and administrators. The room is left off the Live page for everyone else.${
                    status?.announces ? ' Its streams aren’t announced on Discord.' : ''
                  }`
                : 'Anyone with the room’s address. With “Require login to browse” on, visitors who aren’t signed in can still open it by its address, but the Live page and past streams are for signed-in accounts.'
            }
          >
            <Segmented
              label="Who can watch"
              value={isPrivate ? 'private' : 'public'}
              onChange={(v) => v !== (isPrivate ? 'private' : 'public') && setAccess(v)}
              options={[
                { value: 'public', label: 'Public' },
                { value: 'private', label: 'Private' },
              ]}
            />
          </SettingRow>
          {isPrivate && (
            <SettingRow
              title="Link to share"
              description="A new link stops the old one at once, and disconnects anyone watching with it."
              sx={underSx}
            >
              <FieldWithAction
                action={
                  <SButton startIcon={<RefreshGlyph />} onClick={regenerateLink} disabled={busy}>
                    New link
                  </SButton>
                }
              >
                <SecretField value={token ? roomUrl(room, token) : ''} label="Private link" sx={WIDE} />
              </FieldWithAction>
            </SettingRow>
          )}
        </Group>

        {status?.clips_allowed !== false && (
        <Group
          title="Clips"
          where={
            onlyYouClip
              ? `Save stream is off, so only ${isHost ? 'you' : 'the streamer'} can clip this one.`
              : `Clips belong to whoever makes them. ${isHost ? 'You can delete any clip of your streams.' : 'The streamer can delete any clip of their streams.'}`
          }
        >
          <SettingRow
            title="Who can clip"
            description={onlyYouClip ? 'This applies again when Save stream is on.' : whoClips[clipsBy]}
            disabled={onlyYouClip}
            sx={narrow ? underSx : undefined}
          >
            <Segmented
              label="Who can clip"
              fullWidth="xs"
              value={clipsBy}
              onChange={(by) =>
                by !== clipsBy &&
                act(() => LiveStreamService.updateRoom(room, { clips_by: by }), 'Who can clip could not be changed.')
              }
              options={[
                { value: 'uploaders', label: 'Uploaders', disabled: onlyYouClip },
                { value: 'me', label: isHost ? 'Only me' : 'Only them', disabled: onlyYouClip },
                { value: 'nobody', label: 'Nobody', disabled: onlyYouClip },
              ]}
            />
          </SettingRow>
        </Group>
        )}

        <Group title="Chat">
          <SwitchRow
            id="live-guests-can-chat"
            title="Guests can chat"
            description="Signed-out viewers chat under a nickname, and are muted and banned by IP address. Changes the stream on now too."
            checked={guestsCanChat}
            disabled={busy}
            onChange={(on) =>
              act(
                () => LiveStreamService.updateRoom(room, { guests_can_chat: on }),
                'The chat setting could not be changed.',
              )
            }
          />
        </Group>

        {error && <Note sx={{ mt: '16px', fontSize: 13.5 }}>{error}</Note>}
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2.5, gap: 1 }}>
        {dirty && (
          <SButton variant="ghost" onClick={onClose} disabled={busy}>
            Cancel
          </SButton>
        )}
        <SButton variant="primary" onClick={save} disabled={busy}>
          {dirty ? (busy ? 'Saving…' : 'Save') : 'Done'}
        </SButton>
      </DialogActions>
      <ObsSettingsDialog open={obsOpen} onClose={() => setObsOpen(false)} />
    </Dialog>
  )
}
