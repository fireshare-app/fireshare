import React from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import Switch from '@mui/material/Switch'
import Tab from '@mui/material/Tab'
import Tabs from '@mui/material/Tabs'
import Tooltip from '@mui/material/Tooltip'
import useMediaQuery from '@mui/material/useMediaQuery'
import ContentCutIcon from '@mui/icons-material/ContentCut'
import SensorsIcon from '@mui/icons-material/Sensors'
import SettingsIcon from '@mui/icons-material/Settings'
import TuneIcon from '@mui/icons-material/Tune'
import ChatBubbleOutlineIcon from '@mui/icons-material/ChatBubbleOutline'
import LinkIcon from '@mui/icons-material/Link'
import PlayArrowIcon from '@mui/icons-material/PlayArrow'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import LockIcon from '@mui/icons-material/Lock'
import WarningAmberIcon from '@mui/icons-material/WarningAmber'
import FiberManualRecordIcon from '@mui/icons-material/FiberManualRecord'
import VisibilityOutlinedIcon from '@mui/icons-material/VisibilityOutlined'
import VisibilityOffOutlinedIcon from '@mui/icons-material/VisibilityOffOutlined'
import { LiveStreamService } from '../services'
import { copyToClipboard } from '../common/utils'
import { announceLiveStatus } from '../common/liveStatus'
import LivePlayer from '../components/live/LivePlayer'
import ChatPanel, { ChatPoppedOut } from '../components/live/ChatPanel'
import { useChatPopout } from '../components/live/chatPopout'
import PastStreams from '../components/live/PastStreams'
import ClipDialog from '../components/live/clips/ClipDialog'
import RoomClips, { useRoomClips } from '../components/live/clips/RoomClips'
import StreamSetup from '../components/live/StreamSetup'
import StreamHeader from '../components/live/StreamHeader'
import {
  Avatar,
  PanelButton,
  ago,
  clock,
  roomUrl,
  useRoomToken,
  linkToken,
  roomPath,
  LIVE_COLORS as C,
} from '../components/live/liveUi'

// A streamer's live room, /live/<username>: the stream with its chat beside it,
// or, between streams, the room's offline card. Its past streams (VODs) are
// listed under either.

const STATUS_POLL_MS = 5000
const CHAT_WIDTH = 400
// The streamer's choice not to be sent their own stream, kept for this browser so
// a reload mid-stream doesn't start it playing again.
const HIDE_OWN_KEY = 'live_hide_own_stream'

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
        bgcolor: 'rgb(var(--fs-panel))',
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
          sx={{ width: 32, height: 32, borderRadius: '7px', color: C.muted, '&:hover': { color: 'rgb(var(--fs-text))' } }}
        >
          <ContentCopyIcon sx={{ fontSize: 18 }} />
        </ButtonBase>
      </Tooltip>
    </Box>
  )
}

function SaveToggle({ save, live, onChange }) {
  return (
    <Tooltip
      title={
        live
          ? 'Keep this stream as a VOD when it ends, with its chat.'
          : 'Keep your stream as a VOD when it ends, with its chat. Settings › Live streaming sets the default.'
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
          border: '1px solid rgb(var(--fs-line) / 0.22)',
          fontSize: 14,
          fontWeight: 600,
          cursor: 'pointer',
          whiteSpace: 'nowrap',
        }}
      >
        <FiberManualRecordIcon sx={{ fontSize: 14, color: save ? '#FF3B4E' : C.faint }} />
        Save stream
        <Switch size="small" checked={!!save} onChange={(e) => onChange(e.target.checked)} />
      </Box>
    </Tooltip>
  )
}

/** For whoever runs the room: the server stopped recording the stream because it has no storage
 * left. `seconds` of it are kept, or 0 when there was none from the start. */
function SavingStopped({ seconds }) {
  return (
    <Box
      role="status"
      sx={{
        display: 'flex',
        alignItems: 'flex-start',
        gap: '10px',
        px: '14px',
        py: '10px',
        borderRadius: '9px',
        border: '1px solid rgba(255, 183, 77, 0.45)',
        bgcolor: 'rgba(255, 183, 77, 0.1)',
        fontSize: 14,
      }}
    >
      <WarningAmberIcon sx={{ fontSize: 20, color: 'var(--fs-warn, #FFB74D)' }} />
      <Box>
        {seconds
          ? `We had to stop saving your stream because the server is out of storage space. You’re still live, and the first ${clock(seconds)} will be kept.`
          : 'This stream isn’t being saved because the server is out of storage space. You’re still live.'}
      </Box>
    </Box>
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
      className="on-media"
      sx={{
        width: '100%',
        aspectRatio: { xs: '4 / 3', sm: '16 / 9' },
        maxHeight: 'calc(100vh - 170px)',
        background: 'radial-gradient(ellipse at 50% 35%, rgb(var(--fs-lift)) 0%, rgb(var(--fs-well)) 55%, #000 100%)',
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

/** In place of the player for a streamer who hid their own stream. There is no
 * player behind it: nothing of the stream is fetched until they show it again. */
function StreamHidden({ onShow }) {
  return (
    <Box
      className="on-media"
      sx={{
        width: '100%',
        aspectRatio: { xs: '4 / 3', sm: '16 / 9' },
        maxHeight: 'calc(100vh - 170px)',
        background: 'radial-gradient(ellipse at 50% 35%, rgb(var(--fs-lift)) 0%, rgb(var(--fs-well)) 55%, #000 100%)',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        textAlign: 'center',
        px: 2,
        gap: '10px',
      }}
    >
      <VisibilityOffOutlinedIcon sx={{ fontSize: 34, color: C.muted }} />
      <Box sx={{ fontSize: { xs: 20, sm: 26 }, fontWeight: 900 }}>Your stream is hidden</Box>
      <Box sx={{ fontSize: 14, color: C.muted, maxWidth: 440 }}>
        You’re still live and viewers see it as usual. It just isn’t being played back to you, and the chat works as
        before.
      </Box>
      <PanelButton icon={<VisibilityOutlinedIcon />} onClick={onShow} sx={{ mt: '8px' }}>
        Show stream
      </PanelButton>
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
        background: 'radial-gradient(ellipse at 50% 35%, rgb(var(--fs-lift)) 0%, rgb(var(--fs-well)) 55%, #000 100%)',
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
      <Avatar name={name} src={streamer?.avatar_url} size={72} sx={{ fontSize: 30 }} />
      <Box
        sx={{
          px: '9px',
          py: '2px',
          borderRadius: '5px',
          border: `1px solid ${C.border}`,
          bgcolor: 'rgb(var(--fs-line) / 0.06)',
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
          background: 'radial-gradient(ellipse at 50% 45%, rgb(var(--fs-well) / 0.55) 0%, rgba(0,0,0,0.92) 100%)',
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
  // The token on the links shared from here: a private room's link, and nothing
  // for a public room. The streamer and administrators get into a private room
  // without one, so theirs comes with the status.
  const shareToken = linkToken(status?.private, status?.room_token, token)
  const [vods, setVods] = React.useState(null)
  const [processing, setProcessing] = React.useState(0)
  const [theater, setTheater] = React.useState(false)
  // On a phone or narrow window the chat sits under the stream and would push the
  // past streams out of sight, so it stays closed until opened.
  const [chatOpen, setChatOpen] = React.useState(false)
  const [setupOpen, setSetupOpen] = React.useState(false)
  const [hideOwn, setHideOwn] = React.useState(() => localStorage.getItem(HIDE_OWN_KEY) === '1')
  const popout = useChatPopout(room, token)
  // No pop-out on phones and tablets, where it would only be another tab.
  const touch = useMediaQuery('(hover: none) and (pointer: coarse)')
  const [tab, setTab] = React.useState('streams')
  // The clip being made: what the server is putting by, and what it is of.
  const [clipping, setClipping] = React.useState(null)
  const live = Boolean(status?.live)
  const clips = useRoomClips(room, token, Boolean(status?.access))
  const elapsed = useElapsed(live ? status?.broadcast?.started_at : null)

  // The viewer ticket of the playlist this page was last given. Sent back with each
  // poll: a viewer who is in stays in when the room fills up (they are one of the
  // viewers it counts).
  const ticketRef = React.useRef(null)
  const loadStatus = React.useCallback(async () => {
    try {
      const r = await LiveStreamService.getStatus(room, token, ticketRef.current)
      ticketRef.current = r.data.playlist ? new URLSearchParams(r.data.playlist.split('?')[1] || '').get('ticket') : null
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
    ticketRef.current = null
    setTab('streams')
    setClipping(null)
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
    // A long stream is saved in parts, each a broadcast of its own.
  }, [status?.access, live, status?.broadcast?.id, loadVods])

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
  const chatEnabled = status.chat_enabled !== false
  const showChat = chatEnabled && (wide ? !theater : chatOpen)
  // Only the room's own streamer hides it: they are the one sending it. Anyone
  // else here, an administrator included, came to watch.
  const streamHidden = Boolean(status.is_host) && hideOwn
  const setHidden = (hidden) => {
    if (hidden) localStorage.setItem(HIDE_OWN_KEY, '1')
    else localStorage.removeItem(HIDE_OWN_KEY)
    setHideOwn(hidden)
    // Theater mode is left from the player's bar, which goes with the player.
    if (hidden) setTheater(false)
  }
  const chat = (sx) =>
    popout.popped ? (
      <ChatPoppedOut onBringBack={popout.close} sx={sx} />
    ) : (
      <ChatPanel
        room={room}
        token={token}
        live={live}
        streamerName={streamer?.name}
        onPopOut={touch ? undefined : popout.open}
        sx={sx}
      />
    )
  // The stream's title, live or not: set in Stream setup, it is what the room is
  // about until it changes. A room with none set is named for its streamer.
  const title =
    status.title ||
    (live ? `${streamer?.name || 'The'} stream` : `${streamer?.name ? `${streamer.name}’s` : 'The'} stream room`)

  const info = (
    <StreamHeader
      title={title}
      streamer={streamer}
      live={live}
      facts={
        live
          ? [`${status.viewers} watching`, `Live for ${clock(elapsed)}`]
          : [`${vods?.length ?? 0} past stream${vods?.length === 1 ? '' : 's'}`]
      }
      gameName={status.game}
      game={status.game_info}
      gameLabel={live ? 'Playing' : 'Game'}
      actions={
        !wide &&
        chatEnabled && (
          <PanelButton icon={<ChatBubbleOutlineIcon />} onClick={() => setChatOpen((o) => !o)}>
            {chatOpen ? 'Hide chat' : 'Chat'}
          </PanelButton>
        )
      }
      toolbar={
        status.can_manage && (
          <>
            {status.vods_allowed !== false && (
              <SaveToggle live={live} save={live ? status.broadcast?.save : status.next?.save} onChange={setSave} />
            )}
            <PanelButton icon={<TuneIcon />} onClick={() => setSetupOpen(true)}>
              Stream setup
            </PanelButton>
            {status.is_admin && (
              <PanelButton icon={<SettingsIcon />} onClick={() => navigate('/settings?tab=live')}>
                Live settings
              </PanelButton>
            )}
          </>
        )
      }
    >
      {live && status.broadcast?.save && status.broadcast.recorded_seconds != null && (
        <SavingStopped seconds={status.broadcast.recorded_seconds} />
      )}
      {live && <ShareRow url={roomUrl(room, shareToken)} />}
    </StreamHeader>
  )
  const startClip = (moment) =>
    setClipping({
      open: true,
      capture: LiveStreamService.capture(room, token, moment),
      stream: {
        title,
        game: { name: status.game, id: status.game_info?.id },
        streamer,
        private: Boolean(status.private),
        mine: Boolean(status.is_host),
      },
    })
  const dialogs = (
    <>
      {clipping && (
        <ClipDialog
          {...clipping}
          onMade={() => clips.load()}
          onClose={() => setClipping((c) => c && { ...c, open: false })}
        />
      )}
      {status.can_manage && (
        <StreamSetup
          open={setupOpen}
          onClose={() => setSetupOpen(false)}
          room={room}
          status={status}
          onChanged={loadStatus}
        />
      )}
    </>
  )

  const main = (
    <Box sx={{ display: 'flex', flexDirection: 'column', minWidth: 0, flex: 1 }}>
      {live && status.full ? (
        <RoomFull max={status.max_viewers} />
      ) : live && streamHidden ? (
        <StreamHidden onShow={() => setHidden(false)} />
      ) : live ? (
        <LivePlayer
          playlist={status.playlist}
          lowLatency={status.delivery !== 'bucket'}
          viewers={status.viewers}
          theater={theater}
          onTheater={wide ? () => setTheater((t) => !t) : undefined}
          onHide={status.is_host ? () => setHidden(true) : undefined}
          qualities={status.qualities}
          onAskQuality={(height, ticket) =>
            LiveStreamService.askQuality(room, token, height, ticket).then((r) => r.data)
          }
          clip={{ allowed: status.clip, onClip: startClip }}
          mark={status.can_mark ? (moment) => LiveStreamService.markLive(room, token, moment) : undefined}
          quiet={Boolean(clipping?.open)}
        />
      ) : (
        <OfflineHero
          room={room}
          streamer={streamer}
          game={status.game_info}
          lastVod={lastVod}
          token={shareToken}
          onWatchLast={() =>
            navigate(`/live/vod/${lastVod.id}${shareToken ? `?t=${encodeURIComponent(shareToken)}` : ''}`)
          }
        />
      )}
      {info}
      {dialogs}
      {!wide && showChat && chat({ height: popout.popped ? 260 : 480, borderTop: `1px solid ${C.rowBorder}` })}
      <Box sx={{ bgcolor: C.page, px: { xs: 2, md: 3 }, pt: 1.5, pb: 3, flex: 1 }}>
        <Box sx={{ borderBottom: `1px solid ${C.rowBorder}`, mb: 2.5 }}>
          <Tabs
            value={tab}
            onChange={(_, v) => setTab(v)}
            variant="scrollable"
            scrollButtons={false}
            sx={{
              minHeight: 0,
              '& .MuiTab-root': { textTransform: 'none', fontWeight: 600, minHeight: 44, minWidth: 0, px: 0, mr: 3.25 },
            }}
          >
            <Tab
              value="streams"
              icon={<SensorsIcon sx={{ fontSize: 17 }} />}
              iconPosition="start"
              label={`Past streams${vods ? ` (${vods.length})` : ''}`}
            />
            <Tab
              value="clips"
              icon={<ContentCutIcon sx={{ fontSize: 16 }} />}
              iconPosition="start"
              label={`Clips${clips.total == null ? '' : ` (${clips.total})`}`}
            />
          </Tabs>
        </Box>
        {tab === 'clips' ? (
          <RoomClips list={clips} streamer={streamer} />
        ) : (
            <PastStreams
              bare
              vods={vods}
              processing={processing}
              // With ENABLE_LIVE_VODS=false nothing new is ever kept, so the usual
              // "kept here when it ends" would be a promise the server can't keep.
              emptyText={
                status.vods_allowed === false
                  ? 'Saving streams is turned off on this server, so streams aren’t kept when they end.'
                  : undefined
              }
              token={shareToken}
              streamer={streamer}
              canManage={status.can_manage}
              onChange={setVods}
            />
        )}
      </Box>
    </Box>
  )

  if (!wide) return <Box sx={{ bgcolor: C.page, minHeight: '100vh' }}>{main}</Box>

  return (
    <Box sx={{ display: 'flex', height: '100vh', bgcolor: C.page }}>
      <Box sx={{ flex: 1, minWidth: 0, overflowY: 'auto', display: 'flex', flexDirection: 'column' }}>{main}</Box>
      {showChat && chat({ width: CHAT_WIDTH, flexShrink: 0, borderLeft: `1px solid ${C.rowBorder}`, height: '100vh' })}
    </Box>
  )
}
