import React from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import IconButton from '@mui/material/IconButton'
import Tooltip from '@mui/material/Tooltip'
import useMediaQuery from '@mui/material/useMediaQuery'
import EditIcon from '@mui/icons-material/Edit'
import DeleteIcon from '@mui/icons-material/Delete'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import VisibilityIcon from '@mui/icons-material/Visibility'
import ChatBubbleOutlineIcon from '@mui/icons-material/ChatBubbleOutline'
import TimerOutlinedIcon from '@mui/icons-material/TimerOutlined'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import { LiveStreamService } from '../services'
import { Hover } from '../common/movingPicture'
import { getUrl, copyToClipboard } from '../common/utils'
import VodPlayer from '../components/live/VodPlayer'
import PastStreams, { VodEditDialog, VodDeleteDialog } from '../components/live/PastStreams'
import ClipDialog from '../components/live/clips/ClipDialog'
import Moments from '../components/live/Moments'
import MarkPins from '../components/live/MarkPins'
import Poll from '../components/live/chat/Poll'
import { useVideoFrames } from '../components/live/videoFrames'
import StreamHeader from '../components/live/StreamHeader'
import { MessageText } from '../components/live/emotes'
import {
  Avatar,
  RoleBadge,
  OverlayPill,
  PanelButton,
  nameColors,
  clock,
  longDate,
  vodTitle,
  vodUrl,
  useRoomToken,
  linkToken,
  roomPath,
  LIVE_COLORS as C,
} from '../components/live/liveUi'

// A saved stream with its chat replayed beside it: each message shows up when
// the video reaches the moment it was sent, and its time jumps the video there.

const CHAT_WIDTH = 400

function ReplayChat({ messages: said, polls, time, onSeek, onHide, sx }) {
  const listRef = React.useRef(null)
  const stick = React.useRef(true)
  const ms = time * 1000
  // Polls stand among the messages, where they were asked.
  const messages = React.useMemo(
    () =>
      said && polls?.length
        ? [...said, ...polls.map((poll) => ({ id: `poll-${poll.id}`, at: poll.at, poll }))].sort((a, b) => a.at - b.at)
        : said,
    [said, polls],
  )
  // Messages are sorted by `at`; show those already sent at this point.
  const shown = React.useMemo(() => {
    if (!messages) return []
    let lo = 0
    let hi = messages.length
    while (lo < hi) {
      const mid = (lo + hi) >> 1
      if (messages[mid].at <= ms) lo = mid + 1
      else hi = mid
    }
    return messages.slice(Math.max(0, lo - 200), lo)
  }, [messages, ms])

  React.useEffect(() => {
    const el = listRef.current
    if (el && stick.current) el.scrollTop = el.scrollHeight
  }, [shown])

  // Times as wide as the longest one in this chat (3:02, 1:03:02), not wider.
  const timeWidth = `${messages?.length ? clock(messages[messages.length - 1].at / 1000).length : 4}ch`

  return (
    <Box
      component="aside"
      aria-label="Chat replay"
      sx={{ display: 'flex', flexDirection: 'column', bgcolor: C.panel, ...sx }}
    >
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: '8px',
          height: 56,
          px: '16px',
          borderBottom: `1px solid ${C.rowBorder}`,
        }}
      >
        <Box sx={{ fontWeight: 700, fontSize: 16, flex: 1 }}>Chat replay</Box>
        {messages && (
          <Box
            sx={{
              px: '9px',
              py: '2px',
              borderRadius: '999px',
              border: `1px solid ${C.border}`,
              fontSize: 11.5,
              fontWeight: 600,
              color: C.muted,
            }}
          >
            {said.length.toLocaleString()} messages
          </Box>
        )}
        {onHide && (
          <Tooltip title="Hide chat">
            <IconButton size="small" aria-label="Hide chat" onClick={onHide} sx={{ color: C.muted }}>
              <VisibilityOffIcon sx={{ fontSize: 19 }} />
            </IconButton>
          </Tooltip>
        )}
      </Box>
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: '8px',
          px: '16px',
          py: '10px',
          fontSize: 12.5,
          color: C.muted,
          bgcolor: 'rgb(var(--fs-line) / 0.03)',
          borderBottom: `1px solid ${C.rowBorder}`,
        }}
      >
        <TimerOutlinedIcon sx={{ fontSize: 16 }} /> In step with the video. Click a time to jump there.
      </Box>
      <Box
        ref={listRef}
        onScroll={(e) => {
          const el = e.currentTarget
          stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40
        }}
        sx={{ flex: 1, minHeight: 0, overflowY: 'auto', display: 'flex', flexDirection: 'column', py: '8px' }}
      >
        <Box sx={{ flex: 1 }} />
        {messages?.length === 0 && (
          <Box sx={{ textAlign: 'center', fontSize: 13, color: C.faint, p: 2 }}>No one chatted during this stream.</Box>
        )}
        {shown.map((m) =>
          m.poll ? (
            <Poll key={m.id} poll={m.poll} replay />
          ) : (
          <Hover key={m.id}>
          {(overName, name) => (
          <Box sx={{ display: 'flex', gap: '8px', px: '10px', py: '5px', alignItems: 'flex-start' }}>
            <ButtonBase
              onClick={() => onSeek(m.at / 1000)}
              aria-label={`Jump to ${clock(m.at / 1000)}`}
              sx={{
                flexShrink: 0,
                width: timeWidth,
                justifyContent: 'flex-end',
                fontSize: 12.5,
                color: C.link,
                fontVariantNumeric: 'tabular-nums',
                mt: '3px',
                '&:hover': { textDecoration: 'underline' },
              }}
            >
              {clock(m.at / 1000)}
            </ButtonBase>
            <Avatar name={m.name} src={m.avatar} sx={{ mt: '1px' }} play={overName} />
            <Box
              sx={{
                flex: 1,
                minWidth: 0,
                fontSize: 14.5,
                lineHeight: 1.45,
                color: 'rgb(var(--fs-bright))',
                overflowWrap: 'anywhere',
              }}
            >
              {m.role !== 'user' && <RoleBadge role={m.role} />}
              <Box component="span" {...name} sx={{ fontWeight: 700, color: nameColors(m.name).color, mr: '6px' }}>
                {m.name}
              </Box>
              <MessageText text={m.text} />
            </Box>
          </Box>
          )}
          </Hover>
          ),
        )}
      </Box>
      <Box sx={{ p: '14px 16px', borderTop: `1px solid ${C.rowBorder}`, textAlign: 'center' }}>
        <Box sx={{ fontWeight: 700, fontSize: 14 }}>Chat is read-only on a past stream</Box>
        <Box sx={{ fontSize: 12.5, color: C.muted, mt: '2px' }}>
          Messages a moderator deleted during the stream stay deleted here.
        </Box>
      </Box>
    </Box>
  )
}

export default function LiveVod() {
  const { id } = useParams()
  const navigate = useNavigate()
  const token = useRoomToken()
  const wide = useMediaQuery('(min-width: 1000px)')
  const playerRef = React.useRef(null)
  const [vod, setVod] = React.useState(null)
  const [error, setError] = React.useState(null)
  const [messages, setMessages] = React.useState(null)
  const [others, setOthers] = React.useState(null)
  const [time, setTime] = React.useState(0)
  const [theater, setTheater] = React.useState(false)
  const [chatHidden, setChatHidden] = React.useState(false)
  // Narrow, the replay sits under the video above the other streams: closed until opened.
  const [replayOpen, setReplayOpen] = React.useState(false)
  const [editing, setEditing] = React.useState(false)
  const [deleting, setDeleting] = React.useState(false)
  const [copied, setCopied] = React.useState(false)
  // The clip being made: {open, at}.
  const [clipping, setClipping] = React.useState(null)
  const chatTimes = React.useMemo(() => messages?.map((m) => m.at / 1000), [messages])

  // Pictures of the marked moments: drawn once the list is on screen, or a mark is pointed at.
  const [wantFrames, setWantFrames] = React.useState(false)
  const showFrames = React.useCallback(() => setWantFrames(true), [])
  const markTimes = React.useMemo(() => vod?.markers?.map((m) => m.at) || [], [vod?.markers])
  const frames = useVideoFrames(
    vod && `${getUrl()}${vod.video_url}${vod.video_url.includes('?') ? '&' : '?'}for=clip`,
    markTimes,
    wantFrames,
  )

  React.useEffect(() => {
    setVod(null)
    setWantFrames(false)
    setMessages(null)
    setTime(0)
    setClipping(null)
    LiveStreamService.getVod(id, token)
      .then((r) => setVod(r.data))
      .catch((e) => setError(e.response?.status === 403 ? 'private' : 'missing'))
    LiveStreamService.getVodChat(id, token)
      .then((r) => setMessages(r.data))
      .catch(() => setMessages([]))
  }, [id, token])

  // The token for this VOD's room and the links copied here: its private room's
  // link, and nothing when the room is public, whatever the address carried. The
  // streamer and administrators watch a private room's VODs without the link, so
  // theirs comes with the VOD.
  const shareToken = linkToken(vod?.private, vod?.room_token, token)

  // The rest of the same room's past streams, once the VOD says whose it is.
  const room = vod?.streamer?.username
  React.useEffect(() => {
    if (!room) return
    LiveStreamService.listVods(room, shareToken)
      .then((r) => setOthers(r.data.vods.filter((v) => v.id !== id).slice(0, 6)))
      .catch(() => setOthers([]))
  }, [room, id, shareToken])

  // Throttled: the replay doesn't need every timeupdate.
  const lastTime = React.useRef(0)
  const onTime = React.useCallback((t) => {
    if (Math.abs(t - lastTime.current) >= 0.25) {
      lastTime.current = t
      setTime(t)
    }
  }, [])

  if (error) {
    return (
      <Box sx={{ p: 4 }}>
        <Box sx={{ fontSize: 20, fontWeight: 800 }}>
          {error === 'private' ? 'This stream is in a private room' : 'This stream isn’t here'}
        </Box>
        <Box sx={{ color: C.muted, mt: 1 }}>
          {error === 'private'
            ? 'Open it with the link the streamer shared.'
            : 'It may have been deleted. The room’s other past streams are on the Live page.'}
        </Box>
        <ButtonBase onClick={() => navigate('/live')} sx={{ mt: 2, color: C.link, fontWeight: 600 }}>
          Go to Live
        </ButtonBase>
      </Box>
    )
  }
  if (!vod) return <Box sx={{ minHeight: '100vh', bgcolor: C.page }} />

  const showChat = wide ? !chatHidden && !theater : replayOpen
  const url = vodUrl(vod.id, shareToken)
  const startClip = (at) => setClipping({ open: true, at })
  const seek = (t) => playerRef.current?.seek(t)

  const info = (
    <StreamHeader
      title={vodTitle(vod)}
      streamer={vod.streamer}
      badge={<OverlayPill sx={{ bgcolor: 'rgb(var(--fs-line) / 0.12)', height: 22, fontSize: 11.5 }}>VOD</OverlayPill>}
      facts={[`${vod.views} view${vod.views === 1 ? '' : 's'}`, longDate(vod.started_at), clock(vod.duration)]}
      gameName={vod.game}
      game={vod.game_info}
      gameLabel="Streamed"
      actions={
        ((wide && chatHidden) || !wide || vod.can_manage) && (
          <>
            {wide && chatHidden && (
              <PanelButton icon={<VisibilityIcon />} onClick={() => setChatHidden(false)}>
                Show chat
              </PanelButton>
            )}
            {!wide && (
              <PanelButton icon={<ChatBubbleOutlineIcon />} onClick={() => setReplayOpen((o) => !o)}>
                {replayOpen ? 'Hide chat' : 'Chat replay'}
              </PanelButton>
            )}
            {vod.can_manage && (
              <>
                <PanelButton icon={<EditIcon />} onClick={() => setEditing(true)}>
                  Edit details
                </PanelButton>
                <PanelButton icon={<DeleteIcon />} tone="danger" onClick={() => setDeleting(true)}>
                  Delete
                </PanelButton>
              </>
            )}
          </>
        )
      }
    >
      <Box sx={{ display: 'flex', gap: '10px' }}>
        <Box
          sx={{
            flex: 1,
            minWidth: 0,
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
              sx={{ width: 32, height: 32, borderRadius: '7px', color: C.muted }}
            >
              <ContentCopyIcon sx={{ fontSize: 18 }} />
            </ButtonBase>
          </Tooltip>
        </Box>
        <Tooltip title="Copy link at the current time">
          <ButtonBase
            aria-label="Copy link at the current time"
            onClick={() => copyToClipboard(`${url}${url.includes('?') ? '&' : '?'}at=${Math.floor(time)}`)}
            sx={{ width: 42, height: 42, borderRadius: '9px', border: `1px solid ${C.border}`, color: C.muted }}
          >
            <TimerOutlinedIcon sx={{ fontSize: 20 }} />
          </ButtonBase>
        </Tooltip>
      </Box>
    </StreamHeader>
  )
  const dialogs = (
    <>
      {clipping && (
        <ClipDialog
          {...clipping}
          vod={vod}
          token={shareToken}
          messages={chatTimes}
          stream={{
            title: vod.title,
            game: { name: vod.game, id: vod.game_info?.id },
            streamer: vod.streamer,
            private: vod.private,
            mine: vod.is_mine,
          }}
          onClose={() => setClipping((c) => c && { ...c, open: false })}
        />
      )}
      <VodEditDialog
        vod={vod}
        open={editing}
        onClose={() => setEditing(false)}
        onSaved={(v) => setVod((x) => ({ ...x, ...v }))}
      />
      <VodDeleteDialog
        vod={vod}
        open={deleting}
        onClose={() => setDeleting(false)}
        onDeleted={() => navigate(room ? roomPath(room, shareToken) : '/live')}
      />
    </>
  )

  const startAt = parseInt(new URLSearchParams(window.location.search).get('at'), 10)
  const main = (
    <Box sx={{ display: 'flex', flexDirection: 'column', minWidth: 0, flex: 1 }}>
      <VodPlayer
        ref={playerRef}
        src={`${getUrl()}${vod.video_url}${Number.isFinite(startAt) ? `#t=${startAt}` : ''}`}
        poster={`${getUrl()}${vod.poster_url}`}
        duration={vod.duration}
        startedAt={vod.started_at}
        messages={messages}
        theater={theater}
        onTheater={wide ? () => setTheater((t) => !t) : undefined}
        onTime={onTime}
        clip={{ allowed: vod.clip, onClip: startClip }}
        marks={
          vod.markers.length > 0
            ? (bar) => <MarkPins {...bar} markers={vod.markers} frames={frames} onWant={showFrames} />
            : undefined
        }
      />
      {info}
      {dialogs}
      {!wide && showChat && <ReplayChat messages={messages} polls={vod.polls} time={time} onSeek={seek} sx={{ height: 440 }} />}
      <Box sx={{ bgcolor: C.page, px: { xs: 2, md: 3 }, py: 3, flex: 1 }}>
        <Moments
          vodId={vod.id}
          token={shareToken}
          markers={vod.markers}
          onChange={(change) => setVod((v) => ({ ...v, markers: change(v.markers) }))}
          time={time}
          owner={vod.can_manage}
          frames={frames}
          onSeen={showFrames}
          onSeek={seek}
          onClip={vod.clip === 'yes' ? startClip : undefined}
        />
        <PastStreams
          inset
          title={vod.streamer ? `More from ${vod.streamer.name}’s room` : 'More past streams'}
          vods={others}
          emptyText="This is the only saved stream so far."
          token={shareToken}
          streamer={vod.streamer}
          canManage={vod.can_manage}
          onChange={setOthers}
          action={
            <ButtonBase
              onClick={() => navigate(room ? roomPath(room, shareToken) : '/live')}
              sx={{ color: C.link, fontSize: 14, fontWeight: 600 }}
            >
              {room ? 'Go to the room' : 'All past streams'}
            </ButtonBase>
          }
        />
      </Box>
    </Box>
  )

  if (!wide) return <Box sx={{ bgcolor: C.page, minHeight: '100vh' }}>{main}</Box>
  return (
    <Box sx={{ display: 'flex', height: '100vh', bgcolor: C.page }}>
      <Box sx={{ flex: 1, minWidth: 0, overflowY: 'auto', display: 'flex', flexDirection: 'column' }}>{main}</Box>
      {showChat && (
        <ReplayChat
          messages={messages}
          polls={vod.polls}
          time={time}
          onSeek={seek}
          onHide={() => setChatHidden(true)}
          sx={{ width: CHAT_WIDTH, flexShrink: 0, borderLeft: `1px solid ${C.rowBorder}`, height: '100vh' }}
        />
      )}
    </Box>
  )
}
