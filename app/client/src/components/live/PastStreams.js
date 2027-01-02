import React from 'react'
import { useNavigate } from 'react-router-dom'
import Box from '@mui/material/Box'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import DeleteIcon from '@mui/icons-material/Delete'
import { ConfirmDialog } from '../admin/FileManagerDialogs'
import { getUrl, copyToClipboard, useMobileFullScreenDialog } from '../../common/utils'
import { dialogTitleSx } from '../../common/modalStyles'
import { LiveStreamService } from '../../services'
import GamePicker from './GamePicker'
import StreamCard, { cardGridSx } from './StreamCard'
import { longDate, vodTitle, vodUrl, LIVE_COLORS as C } from './liveUi'
import { Field, SButton, TextInput } from '../settings/SettingsUI'

// The room's saved streams (VODs), as cards like the library's. They are not
// library videos: they open in the replay page, /live/vod/<id>, with their chat.

export function VodEditDialog({ vod, open, onClose, onSaved }) {
  const dialogProps = useMobileFullScreenDialog()
  const [title, setTitle] = React.useState('')
  const [game, setGame] = React.useState({ name: '', game_id: null })
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState(null)
  // Filled once, as it opens: the lists refresh on their own, and refilling from
  // them would wipe what is being typed.
  const vodRef = React.useRef(vod)
  vodRef.current = vod
  React.useEffect(() => {
    if (!open) return
    const v = vodRef.current
    setTitle(v?.title || '')
    setGame({ name: v?.game || '', game_id: v?.game_info?.id || null })
    setError(null)
  }, [open])
  const save = async (e) => {
    e?.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const r = await LiveStreamService.updateVod(vod.id, { title, game: game.name, game_id: game.game_id })
      onSaved?.(r.data)
      onClose()
    } catch {
      setError('The changes couldn’t be saved. Try again.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <Dialog open={open} onClose={onClose} maxWidth="xs" fullWidth {...dialogProps}>
      <Box component="form" onSubmit={save}>
        <DialogTitle sx={{ ...dialogTitleSx, pb: 1 }}>Edit details</DialogTitle>
        <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: '16px', pt: '4px !important' }}>
          <Field label="Title" htmlFor="live-vod-title">
            <TextInput
              id="live-vod-title"
              value={title}
              autoFocus
              maxLength={256}
              placeholder="Untitled stream"
              onChange={(e) => setTitle(e.target.value)}
            />
          </Field>
          <Field label="Game" error={error}>
            <GamePicker value={game} onChange={setGame} />
          </Field>
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2.5, gap: 1 }}>
          <SButton variant="ghost" onClick={onClose}>
            Cancel
          </SButton>
          <SButton variant="primary" type="submit" disabled={busy}>
            {busy ? 'Saving…' : 'Save'}
          </SButton>
        </DialogActions>
      </Box>
    </Dialog>
  )
}

export function VodDeleteDialog({ vod, open, onClose, onDeleted }) {
  const [busy, setBusy] = React.useState(false)
  const [failed, setFailed] = React.useState(false)
  React.useEffect(() => {
    if (open) setFailed(false)
  }, [open])
  const del = async () => {
    setBusy(true)
    setFailed(false)
    try {
      await LiveStreamService.deleteVod(vod.id)
      onDeleted?.(vod)
      onClose()
    } catch {
      setFailed(true)
    } finally {
      setBusy(false)
    }
  }
  return (
    <ConfirmDialog
      open={open}
      onClose={onClose}
      busy={busy}
      danger
      title="Delete this stream?"
      confirmLabel="Delete stream"
      busyLabel="Deleting…"
      icon={<DeleteIcon />}
      onConfirm={del}
    >
      “{vod && vodTitle(vod)}” and its chat replay are deleted for good, from this server and from S3 storage if it was moved
      there. This can’t be undone.
      {failed && (
        <Box component="span" sx={{ display: 'block', mt: 1.5, color: 'var(--fs-bad, #FF99A2)' }}>
          It couldn’t be deleted. Try again.
        </Box>
      )}
    </ConfirmDialog>
  )
}

function VodCard({ vod, token, streamer, canManage, onChanged, onDeleted }) {
  const navigate = useNavigate()
  const [editing, setEditing] = React.useState(false)
  const [deleting, setDeleting] = React.useState(false)
  return (
    <>
      <StreamCard
        title={vodTitle(vod)}
        poster={`${getUrl()}${vod.poster_url}`}
        views={vod.views}
        duration={vod.duration}
        date={longDate(vod.started_at)}
        person={streamer}
        onOpen={() => navigate(`/live/vod/${vod.id}${token ? `?t=${encodeURIComponent(token)}` : ''}`)}
        items={[
          { text: 'Copy link', onClick: () => copyToClipboard(vodUrl(vod.id, token)) },
          ...(canManage
            ? [
                { text: 'Edit details', onClick: () => setEditing(true) },
                { text: 'Delete stream', danger: true, onClick: () => setDeleting(true) },
              ]
            : []),
        ]}
      />
      <VodEditDialog vod={vod} open={editing} onClose={() => setEditing(false)} onSaved={onChanged} />
      <VodDeleteDialog vod={vod} open={deleting} onClose={() => setDeleting(false)} onDeleted={onDeleted} />
    </>
  )
}

export default function PastStreams({
  title = 'Past streams',
  emptyText = 'No saved streams yet. Each stream is kept here when it ends.',
  vods,
  processing,
  token,
  streamer,
  canManage,
  action,
  onChange,
  // Bare: just the list, for a page that gives it its own heading (a profile's tab).
  bare = false,
  // Inset: with its heading, in a section the page has already padded.
  inset = false,
}) {
  return (
    <Box sx={bare || inset ? undefined : { bgcolor: C.page, px: { xs: 2, md: 3 }, py: 3, flex: 1 }}>
      {!bare && (
        <Box sx={{ display: 'flex', alignItems: 'center', mb: 2 }}>
          <Box sx={{ fontWeight: 700, fontSize: 17, flex: 1 }}>{title}</Box>
          {action}
        </Box>
      )}
      {processing > 0 && (
        <Box sx={{ fontSize: 13.5, color: C.muted, mb: 2 }}>
          {processing === 1 ? 'The last stream is' : `${processing} streams are`} being saved. It shows here in a
          minute.
        </Box>
      )}
      {vods?.length === 0 && !processing && <Box sx={{ fontSize: 14, color: C.muted }}>{emptyText}</Box>}
      <Box sx={cardGridSx}>
        {vods?.map((v) => (
          <VodCard
            key={v.id}
            vod={v}
            token={token}
            streamer={streamer || v.streamer}
            canManage={v.can_manage ?? canManage}
            onChanged={(next) => onChange?.((list) => list.map((x) => (x.id === v.id ? { ...x, ...next } : x)))}
            onDeleted={() => onChange?.((list) => list.filter((x) => x.id !== v.id))}
          />
        ))}
      </Box>
    </Box>
  )
}
