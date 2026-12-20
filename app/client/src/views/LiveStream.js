import React from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import Dialog from '@mui/material/Dialog'
import InputBase from '@mui/material/InputBase'
import Switch from '@mui/material/Switch'
import Tooltip from '@mui/material/Tooltip'
import useMediaQuery from '@mui/material/useMediaQuery'
import SettingsIcon from '@mui/icons-material/Settings'
import TuneIcon from '@mui/icons-material/Tune'
import EditIcon from '@mui/icons-material/Edit'
import LinkIcon from '@mui/icons-material/Link'
import PlayArrowIcon from '@mui/icons-material/PlayArrow'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import LockIcon from '@mui/icons-material/Lock'
import FiberManualRecordIcon from '@mui/icons-material/FiberManualRecord'
import { LiveStreamService } from '../services'
import { copyToClipboard } from '../common/utils'
import { announceLiveStatus } from '../common/liveStatus'
import LivePlayer from '../components/live/LivePlayer'
import ChatPanel from '../components/live/ChatPanel'
import PastStreams from '../components/live/PastStreams'
import GamePicker from '../components/live/GamePicker'
import StreamSetup from '../components/live/StreamSetup'
import {
  Avatar,
  MetaLine,
  GamePill,
  OverlayPill,
  PanelButton,
  ago,
  clock,
  roomUrl,
  useRoomToken,
  roomPath,
  LIVE_COLORS as C,
} from '../components/live/liveUi'

// A streamer's live room, /live/<username>: the stream with its chat beside it,
// or, between streams, the room's offline card. Its past streams (VODs) are
// listed under either.

const STATUS_POLL_MS = 5000
const CHAT_WIDTH = 360

function ShareRow({ url }) {
  const [copied, setCopied] = React.useState(false)
  return (
    <Box
      sx={{
        display: 'flex',
        alignItems: 'center',
        gap: '8px',
        height: 42,
        pl: '14px',
        pr: '6px',
        borderRadius: '9px',
        border: `1px solid ${C.border}`,
        bgcolor: '#071425',
      }}
    >
      <Box
        sx={{
          flex: 1,
          minWidth: 0,
          fontFamily: 'monospace',
          fontSize: 13,
          color: C.muted,
          whiteSpace: 'nowrap',
          overflow: 'hidden',
          textOverflow: 'ellipsis',
        }}
      >
        {url}
      </Box>
      <Tooltip title={copied ? 'Copied' : 'Copy link'}>
        <ButtonBase
          aria-label="Copy link"
          onClick={() => {
            copyToClipboard(url)
            setCopied(true)
            setTimeout(() => setCopied(false), 1500)
          }}
          sx={{ width: 32, height: 32, borderRadius: '7px', color: C.muted, '&:hover': { color: '#fff' } }}
        >
          <ContentCopyIcon sx={{ fontSize: 18 }} />
        </ButtonBase>
      </Tooltip>
    </Box>
  )
}

function RoomEditDialog({ open, onClose, room, status, onSaved }) {
  const [title, setTitle] = React.useState('')
  const [game, setGame] = React.useState({ name: '', game_id: null })
  const [saving, setSaving] = React.useState(false)
  React.useEffect(() => {
    if (open) {
      setTitle(status?.title || '')
      setGame({ name: status?.game || '', game_id: status?.game_info?.id || null })
    }
  }, [open, status])
  const save = async () => {
    setSaving(true)
    try {
      await LiveStreamService.updateRoom(room, { title, game: game.name, game_id: game.game_id })
      onSaved()
      onClose()
    } finally {
      setSaving(false)
    }
  }
  const field = (label, value, set, placeholder) => (
    <Box component="label" sx={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
      <Box sx={{ fontSize: 13, fontWeight: 600, color: C.muted }}>{label}</Box>
      <InputBase
        value={value}
        placeholder={placeholder}
        onChange={(e) => set(e.target.value.slice(0, 256))}
        sx={{ height: 40, px: '12px', borderRadius: '9px', border: `1px solid ${C.border}`, bgcolor: '#071425' }}
      />
    </Box>
  )
  return (
    <Dialog
      open={open}
      onClose={onClose}
      PaperProps={{ sx: { bgcolor: C.chat, border: `1px solid ${C.border}`, borderRadius: '14px', width: 460 } }}
    >
      <Box sx={{ p: '20px', display: 'flex', flexDirection: 'column', gap: '14px' }}>
        <Box>
          <Box sx={{ fontSize: 17, fontWeight: 700 }}>{status?.live ? 'This stream' : 'The next stream'}</Box>
          <Box sx={{ fontSize: 13, color: C.muted, mt: '4px' }}>Shown on the room, and on the stream’s VOD.</Box>
        </Box>
        {field('Title', title, setTitle, 'What are you streaming?')}
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
          <Box sx={{ fontSize: 13, fontWeight: 600, color: C.muted }}>Game</Box>
          <GamePicker value={game} onChange={setGame} />
        </Box>
        <Box sx={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', mt: '4px' }}>
          <ButtonBase onClick={onClose} sx={{ px: '14px', height: 36, borderRadius: '8px', fontWeight: 600 }}>
            Cancel
          </ButtonBase>
          <ButtonBase
            onClick={save}
            disabled={saving}
            sx={{ px: '16px', height: 36, borderRadius: '8px', bgcolor: C.primary, fontWeight: 700 }}
          >
            {saving ? 'Saving…' : 'Save'}
          </ButtonBase>
        </Box>
      </Box>
    </Dialog>
  )
}

function SaveToggle({ save, live, onChange }) {
  return (
    <Tooltip
      title={
        live
          ? 'Keep this stream as a VOD when it ends, with its chat.'
          : 'Keep the next stream as a VOD. Settings › Live streaming sets the default.'
      }
    >
      <Box
        component="label"
        sx={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: '8px',
          height: 36,
          pl: '12px',
          pr: '4px',
          borderRadius: '8px',
          border: '1px solid rgba(194, 224, 255, 0.22)',
          fontSize: 14,
          fontWeight: 600,
          cursor: 'pointer',
          whiteSpace: 'nowrap',
        }}
      >
        <FiberManualRecordIcon sx={{ fontSize: 14, color: save ? '#FF3B4E' : C.faint }} />
        {live ? 'Saving this stream' : 'Save the next stream'}
        <Switch size="small" checked={!!save} onChange={(e) => onChange(e.target.checked)} />
      </Box>
    </Tooltip>
  )
}

function useElapsed(since) {
  const [, tick] = React.useState(0)
  React.useEffect(() => {
    if (!since) return undefined
    const t = setInterval(() => tick((n) => n + 1), 1000)
    return () => clearInterval(t)
  }, [since])
  return since ? (Date.now() - new Date(since).getTime()) / 1000 : 0
}

/** In place of the player while the room is at its viewer limit (Settings > Live streaming). The page
 * keeps polling, so the stream starts as soon as someone leaves. Chat still works. */
function RoomFull({ max }) {
  return (
    <Box
      sx={{
        width: '100%',
        aspectRatio: { xs: '4 / 3', sm: '16 / 9' },
        maxHeight: 'calc(100vh - 170px)',
        background: 'radial-gradient(ellipse at 50% 35%, #0E2A4A 0%, #050E1A 55%, #000 100%)',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        textAlign: 'center',
        px: 2,
        gap: '10px',
      }}
    >
      <Box sx={{ fontSize: { xs: 20, sm: 26 }, fontWeight: 900 }}>The room is full</Box>
      <Box sx={{ fontSize: 14, color: C.muted, maxWidth: 420 }}>
        {max ? `This stream allows ${max} viewers at once. ` : ''}You’ll get in automatically when a spot opens. The
        chat is open in the meantime.
      </Box>
    </Box>
  )
}

function OfflineHero({ room, streamer, game, lastVod, onWatchLast, token }) {
  const [copied, setCopied] = React.useState(false)
  const name = streamer?.name || 'The streamer'
  return (
    <Box
      sx={{
        position: 'relative',
        width: '100%',
        aspectRatio: { xs: '4 / 3', sm: '16 / 9' },
        maxHeight: 'calc(100vh - 170px)',
        background: 'radial-gradient(ellipse at 50% 35%, #0E2A4A 0%, #050E1A 55%, #000 100%)',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        textAlign: 'center',
        px: 2,
        gap: '10px',
        overflow: 'hidden',
      }}
    >
      {game?.hero_url && <GameBackdrop src={game.hero_url} />}
      <Avatar name={name} size={72} sx={{ fontSize: 30 }} />
      <Box
        sx={{
          px: '9px',
          py: '2px',
          borderRadius: '5px',
          border: `1px solid ${C.border}`,
          bgcolor: 'rgba(194,224,255,0.06)',
          fontSize: 12,
          fontWeight: 800,
          letterSpacing: '0.08em',
          color: C.muted,
        }}
      >
        OFFLINE
      </Box>
      <Box sx={{ fontSize: { xs: 20, sm: 26 }, fontWeight: 900 }}>{name} isn’t live right now</Box>
      <Box sx={{ fontSize: 14, color: C.muted }}>
        {lastVod
          ? `Last live ${ago(lastVod.ended_at)}. Its VOD is below, with the chat replay.`
          : 'The stream starts here as soon as they go live.'}
      </Box>
      <Box sx={{ display: 'flex', gap: '10px', mt: '8px', flexWrap: 'wrap', justifyContent: 'center' }}>
        {lastVod && (
          <ButtonBase
            onClick={onWatchLast}
            sx={{
              gap: '8px',
              height: 36,
              px: '16px',
              borderRadius: '8px',
              bgcolor: C.primary,
              fontWeight: 700,
              fontSize: 14,
            }}
          >
            <PlayArrowIcon sx={{ fontSize: 20 }} /> Watch the last stream
          </ButtonBase>
        )}
        <PanelButton
          icon={<LinkIcon />}
          onClick={() => {
            copyToClipboard(roomUrl(room, token))
            setCopied(true)
            setTimeout(() => setCopied(false), 1500)
          }}
        >
          {copied ? 'Copied' : 'Copy room link'}
        </PanelButton>
      </Box>
    </Box>
  )
}

/** The next stream's game art, dimmed behind the offline card. */
function GameBackdrop({ src }) {
  const [ok, setOk] = React.useState(true)
  if (!ok) return null
  return (
    <>
      <Box
        component="img"
        src={src}
        alt=""
        onError={() => setOk(false)}
        sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', opacity: 0.35 }}
      />
      <Box
        sx={{
          position: 'absolute',
          inset: 0,
          background: 'radial-gradient(ellipse at 50% 45%, rgba(5,14,26,0.55) 0%, rgba(0,0,0,0.92) 100%)',
        }}
      />
    </>
  )
}

function NoRoom() {
  const navigate = useNavigate()
  return (
    <Box sx={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', p: 4, minHeight: '70vh' }}>
      <Box sx={{ textAlign: 'center', maxWidth: 420 }}>
        <Box sx={{ fontSize: 22, fontWeight: 800 }}>There’s no live room here</Box>
        <Box sx={{ fontSize: 14, color: C.muted, mt: 1 }}>
          The address may be wrong, or the account can no longer stream. A private room opens only with the link its
          streamer shared.
        </Box>
        <ButtonBase onClick={() => navigate('/live')} sx={{ mt: 2, color: C.link, fontWeight: 600 }}>
          See who’s live
        </ButtonBase>
      </Box>
    </Box>
  )
}

function PrivateRoom() {
  return (
    <Box sx={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', p: 4, minHeight: '70vh' }}>
      <Box sx={{ textAlign: 'center', maxWidth: 420 }}>
        <LockIcon sx={{ fontSize: 40, color: C.muted }} />
        <Box sx={{ fontSize: 22, fontWeight: 800, mt: 1 }}>This live room is private</Box>
        <Box sx={{ fontSize: 14, color: C.muted, mt: 1 }}>
          Open it with the link the streamer shared. If the link stopped working, ask them for the new one.
        </Box>
      </Box>
    </Box>
  )
}

export default function LiveStream() {
  const navigate = useNavigate()
  const { room } = useParams()
  const token = useRoomToken(room)
  const wide = useMediaQuery('(min-width: 1000px)')
  const [status, setStatus] = React.useState(null)
  // The link to share. The streamer and administrators get into a private room
  // without one, so theirs comes with the status.
  const shareToken = status?.room_token || token
  const [vods, setVods] = React.useState(null)
  const [processing, setProcessing] = React.useState(0)
  const [theater, setTheater] = React.useState(false)
  const [editing, setEditing] = React.useState(false)
  const [setupOpen, setSetupOpen] = React.useState(false)
  const live = Boolean(status?.live)
  const elapsed = useElapsed(live ? status?.broadcast?.started_at : null)

  const loadStatus = React.useCallback(async () => {
    try {
      const r = await LiveStreamService.getStatus(room, token)
      setStatus(r.data)
      announceLiveStatus(r.data)
    } catch (e) {
      const code = e.response?.status
      if (code === 404) setStatus({ missing: true })
      else if (code === 403) setStatus({ access: false })
      else setStatus((s) => (s && !s.missing ? s : { error: true }))
    }
  }, [room, token])

  const loadVods = React.useCallback(async () => {
    try {
      const r = await LiveStreamService.listVods(room, token)
      setVods(r.data.vods)
      setProcessing(r.data.processing)
    } catch {
      setVods((v) => v || [])
    }
  }, [room, token])

  // A different room: start from nothing rather than show the last one's.
  React.useEffect(() => {
    setStatus(null)
    setVods(null)
  }, [room])

  // Slower when the stream comes from the bucket, where the audience can be large.
  const pollMs = status?.poll_ms || STATUS_POLL_MS
  React.useEffect(() => {
    loadStatus()
    const t = setInterval(loadStatus, pollMs)
    return () => clearInterval(t)
  }, [loadStatus, pollMs])

  React.useEffect(() => {
    if (status?.access) loadVods()
  }, [status?.access, live, loadVods])

  React.useEffect(() => {
    if (!processing) return undefined
    const t = setInterval(loadVods, 10000)
    return () => clearInterval(t)
  }, [processing, loadVods])

  if (!status) return <Box sx={{ minHeight: '100vh', bgcolor: C.page }} />
  if (status.missing) return <NoRoom />
  if (status.error) {
    return (
      <Box sx={{ p: 4, color: C.muted }}>
        The live room can’t be reached right now. It comes back on its own; try again in a moment.
      </Box>
    )
  }
  if (!status.access) return <PrivateRoom />

  const streamer = status.streamer
  const setSave = async (save) => {
    setStatus((s) => (s.live ? { ...s, broadcast: { ...s.broadcast, save } } : { ...s, next: { ...s.next, save } }))
    await LiveStreamService.updateRoom(room, { save }).catch(() => loadStatus())
  }
  const lastVod = vods?.[0]
  const showChat = !(theater && wide) && status.chat_enabled !== false
  const title = live
    ? status.title || `${streamer?.name || 'The'} stream`
    : `${streamer?.name ? `${streamer.name}’s` : 'The'} stream room`

  const info = (
    <Box sx={{ bgcolor: C.panel, px: { xs: 2, md: 3 }, pt: 2.5, pb: 2.5 }}>
      <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 2, flexWrap: 'wrap' }}>
        <Box sx={{ flex: '1 1 320px', minWidth: 0 }}>
          <Box component="h1" sx={{ m: 0, fontSize: 21, fontWeight: 900, lineHeight: 1.3, overflowWrap: 'anywhere' }}>
            {title}
          </Box>
          <Box sx={{ mt: '8px' }}>
            <MetaLine>
              {live && (
                <OverlayPill tone="red">
                  <Box component="span" sx={{ width: 6, height: 6, borderRadius: '50%', bgcolor: '#fff' }} />
                  LIVE
                </OverlayPill>
              )}
              {live ? <span>{status.viewers} watching</span> : <span>{vods?.length ?? 0} past streams</span>}
              {live && <span>Live for {clock(elapsed)}</span>}
              {streamer && (
                <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: '6px', color: '#fff' }}>
                  <Avatar name={streamer.name} size={20} />
                  {streamer.name}
                </Box>
              )}
              {status.game && <GamePill name={status.game} game={status.game_info} />}
            </MetaLine>
          </Box>
        </Box>
        {status.can_manage && (
          <Box sx={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
            {status.vods_allowed !== false && (
              <SaveToggle live={live} save={live ? status.broadcast?.save : status.next?.save} onChange={setSave} />
            )}
            <PanelButton icon={<EditIcon />} onClick={() => setEditing(true)}>
              {live ? 'Edit title' : 'Next stream'}
            </PanelButton>
            <PanelButton icon={<TuneIcon />} onClick={() => setSetupOpen(true)}>
              Stream setup
            </PanelButton>
            {status.is_admin && (
              <PanelButton icon={<SettingsIcon />} onClick={() => navigate('/settings?tab=live')}>
                Live settings
              </PanelButton>
            )}
          </Box>
        )}
      </Box>
      {live && (
        <Box sx={{ mt: 2.5 }}>
          <ShareRow url={roomUrl(room, status.private ? shareToken : null)} />
        </Box>
      )}
      <RoomEditDialog
        open={editing}
        onClose={() => setEditing(false)}
        room={room}
        status={status}
        onSaved={loadStatus}
      />
      {status.can_manage && (
        <StreamSetup
          open={setupOpen}
          onClose={() => setSetupOpen(false)}
          room={room}
          status={status}
          onChanged={loadStatus}
        />
      )}
    </Box>
  )

  const main = (
    <Box sx={{ display: 'flex', flexDirection: 'column', minWidth: 0, flex: 1 }}>
      {live && status.full ? (
        <RoomFull max={status.max_viewers} />
      ) : live ? (
        <LivePlayer
          playlist={status.playlist}
          lowLatency={status.delivery !== 'bucket'}
          viewers={status.viewers}
          theater={theater}
          onTheater={wide ? () => setTheater((t) => !t) : undefined}
        />
      ) : (
        <OfflineHero
          room={room}
          streamer={streamer}
          game={status.game_info}
          lastVod={lastVod}
          token={status.private ? shareToken : null}
          onWatchLast={() => navigate(`/live/vod/${lastVod.id}${token ? `?t=${encodeURIComponent(token)}` : ''}`)}
        />
      )}
      {info}
      {!wide && showChat && (
        <ChatPanel
          room={room}
          token={token}
          live={live}
          streamerName={streamer?.name}
          sx={{ height: 480, borderTop: `1px solid ${C.rowBorder}` }}
        />
      )}
      <PastStreams
        vods={vods}
        processing={processing}
        token={shareToken}
        streamer={streamer}
        canManage={status.can_manage}
        onChange={setVods}
      />
    </Box>
  )

  if (!wide) return <Box sx={{ bgcolor: C.page, minHeight: '100vh' }}>{main}</Box>

  return (
    <Box sx={{ display: 'flex', height: '100vh', bgcolor: C.page }}>
      <Box sx={{ flex: 1, minWidth: 0, overflowY: 'auto', display: 'flex', flexDirection: 'column' }}>{main}</Box>
      {showChat && (
        <ChatPanel
          room={room}
          token={token}
          live={live}
          streamerName={streamer?.name}
          sx={{ width: CHAT_WIDTH, flexShrink: 0, borderLeft: `1px solid ${C.rowBorder}`, height: '100vh' }}
        />
      )}
    </Box>
  )
}
