import React from 'react'
import { useNavigate } from 'react-router-dom'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import IconButton from '@mui/material/IconButton'
import Menu from '@mui/material/Menu'
import MenuItem from '@mui/material/MenuItem'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import MoreVertIcon from '@mui/icons-material/MoreVert'
import VisibilityIcon from '@mui/icons-material/Visibility'
import DeleteIcon from '@mui/icons-material/Delete'
import { ConfirmDialog } from '../admin/FileManagerDialogs'
import { getUrl, copyToClipboard, useMobileFullScreenDialog } from '../../common/utils'
import { dialogTitleSx } from '../../common/modalStyles'
import { LiveStreamService } from '../../services'
import GamePicker from './GamePicker'
import { Avatar, longDate, stamp, vodUrl, LIVE_COLORS as C } from './liveUi'
import { Field, SButton, TextInput, menuPaperSx, menuItemSx } from '../settings/SettingsUI'

// The room's saved streams (VODs), as cards like the library's. They are not
// library videos: they open in the replay page, /live/vod/<id>, with their chat.

const tagSx = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: '4px',
  height: 22,
  px: '6px',
  borderRadius: '5px',
  bgcolor: 'rgba(2, 13, 26, 0.85)',
  color: '#fff',
  fontSize: 12.5,
  fontWeight: 800,
}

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
      “{vod?.title}” and its chat replay are deleted for good, from this server and from S3 storage if it was moved
      there. This can’t be undone.
      {failed && (
        <Box component="span" sx={{ display: 'block', mt: 1.5, color: '#FF99A2' }}>
          It couldn’t be deleted. Try again.
        </Box>
      )}
    </ConfirmDialog>
  )
}

function VodCard({ vod, token, streamer, canManage, onChanged, onDeleted }) {
  const navigate = useNavigate()
  const [anchor, setAnchor] = React.useState(null)
  const [editing, setEditing] = React.useState(false)
  const [deleting, setDeleting] = React.useState(false)
  const [posterOk, setPosterOk] = React.useState(true)
  const open = () => navigate(`/live/vod/${vod.id}${token ? `?t=${encodeURIComponent(token)}` : ''}`)
  return (
    <Box
      sx={{
        borderRadius: '10px',
        overflow: 'hidden',
        bgcolor: C.chat,
        border: `1px solid ${C.rowBorder}`,
        transition: 'transform .15s, box-shadow .15s',
        '&:hover': { transform: 'translateY(-2px)', boxShadow: '0 8px 24px rgba(0,0,0,0.35)' },
      }}
    >
      <ButtonBase
        onClick={open}
        aria-label={`Watch ${vod.title}`}
        sx={{ display: 'block', width: '100%', position: 'relative', aspectRatio: '16 / 9', bgcolor: '#0B2545' }}
      >
        {posterOk && (
          <Box
            component="img"
            src={`${getUrl()}${vod.poster_url}`}
            alt=""
            loading="lazy"
            onError={() => setPosterOk(false)}
            sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' }}
          />
        )}
        <Box sx={{ position: 'absolute', left: 8, bottom: 8, ...tagSx }}>
          {vod.views}
          <VisibilityIcon sx={{ fontSize: 14 }} />
        </Box>
        <Box sx={{ position: 'absolute', right: 8, bottom: 8, ...tagSx, fontFamily: 'monospace' }}>
          {stamp(vod.duration)}
        </Box>
      </ButtonBase>
      <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: '6px', p: '10px 6px 12px 12px' }}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Box
            onClick={open}
            sx={{
              fontWeight: 700,
              fontSize: 15,
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              cursor: 'pointer',
            }}
          >
            {vod.title}
          </Box>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px', mt: '4px', fontSize: 14, color: C.meta }}>
            <span>{longDate(vod.started_at)}</span>
            <Box sx={{ flex: 1 }} />
            {streamer && (
              <Box sx={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#fff', fontWeight: 500 }}>
                <Avatar name={streamer.name} src={streamer.avatar_url} size={18} />
                {streamer.name}
              </Box>
            )}
          </Box>
        </Box>
        <IconButton size="small" aria-label="More" onClick={(e) => setAnchor(e.currentTarget)} sx={{ color: C.muted }}>
          <MoreVertIcon sx={{ fontSize: 18 }} />
        </IconButton>
        <Menu
          anchorEl={anchor}
          open={Boolean(anchor)}
          onClose={() => setAnchor(null)}
          slotProps={{ paper: { sx: { ...menuPaperSx, minWidth: 180 } } }}
        >
          <MenuItem
            sx={menuItemSx()}
            onClick={() => {
              setAnchor(null)
              copyToClipboard(vodUrl(vod.id, token))
            }}
          >
            Copy link
          </MenuItem>
          {canManage && (
            <MenuItem
              sx={menuItemSx()}
              onClick={() => {
                setAnchor(null)
                setEditing(true)
              }}
            >
              Edit details
            </MenuItem>
          )}
          {canManage && (
            <MenuItem
              sx={menuItemSx(true)}
              onClick={() => {
                setAnchor(null)
                setDeleting(true)
              }}
            >
              Delete stream
            </MenuItem>
          )}
        </Menu>
      </Box>
      <VodEditDialog vod={vod} open={editing} onClose={() => setEditing(false)} onSaved={onChanged} />
      <VodDeleteDialog vod={vod} open={deleting} onClose={() => setDeleting(false)} onDeleted={onDeleted} />
    </Box>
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
}) {
  return (
    <Box sx={bare ? undefined : { bgcolor: C.page, px: { xs: 2, md: 3 }, py: 3, flex: 1 }}>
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
      <Box
        sx={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))',
          gap: 2,
        }}
      >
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
