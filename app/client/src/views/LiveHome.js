import React from 'react'
import { useNavigate } from 'react-router-dom'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import VisibilityIcon from '@mui/icons-material/Visibility'
import LockIcon from '@mui/icons-material/Lock'
import VideocamIcon from '@mui/icons-material/Videocam'
import SensorsIcon from '@mui/icons-material/Sensors'
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline'
import EmptyState from '../components/ui/EmptyState'
import { LiveStreamService } from '../services'
import { useHover } from '../common/movingPicture'
import { getSetting } from '../common/utils'
import { loadUiConfig } from '../common/uiConfig'
import LiveOff from '../components/live/LiveOff'
import PastStreams from '../components/live/PastStreams'
import { Avatar, GamePill, OverlayPill, ago, clock, roomPath, LIVE_COLORS as C } from '../components/live/liveUi'

// /live: who is streaming. With more than one stream live it is a stream browser;
// with exactly one, it opens that room. While nobody is live it lists the rooms
// and their latest saved streams, unless there is only one room, which it opens.

const POLL_MS = 15000

function useNow(enabled) {
  const [, tick] = React.useState(0)
  React.useEffect(() => {
    if (!enabled) return undefined
    const t = setInterval(() => tick((n) => n + 1), 1000)
    return () => clearInterval(t)
  }, [enabled])
  return Date.now()
}

/** A live stream's tile: the game's SteamGridDB art (a gradient without one), with
 * its logo, the LIVE badge and the viewer count on the art, never on video. */
function StreamTile({ stream, now, onOpen }) {
  const [heroOk, setHeroOk] = React.useState(true)
  const [logoOk, setLogoOk] = React.useState(true)
  const [overName, hover] = useHover()
  const game = stream.game
  const hero = heroOk && (game?.hero_url || game?.banner_url)
  const logo = logoOk && game?.logo_url
  const since = stream.started_at ? (now - new Date(stream.started_at).getTime()) / 1000 : 0
  const name = stream.streamer?.name || stream.streamer?.username
  return (
    <Box
      sx={{
        borderRadius: '12px',
        overflow: 'hidden',
        bgcolor: C.chat,
        border: `1px solid ${C.rowBorder}`,
        transition: 'transform .15s, box-shadow .15s',
        '&:hover': { transform: 'translateY(-2px)', boxShadow: '0 10px 28px rgba(0,0,0,0.4)' },
      }}
    >
      <ButtonBase
        onClick={onOpen}
        aria-label={`Watch ${name}`}
        className="on-media"
        sx={{
          display: 'block',
          width: '100%',
          position: 'relative',
          aspectRatio: '16 / 9',
          background:
            'radial-gradient(ellipse at 30% 20%, rgb(var(--fs-outline)) 0%, rgb(var(--fs-lift)) 45%, rgb(var(--fs-well)) 100%)',
        }}
      >
        {hero && (
          <Box
            component="img"
            src={hero}
            alt=""
            loading="lazy"
            onError={() => setHeroOk(false)}
            sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' }}
          />
        )}
        <Box
          sx={{
            position: 'absolute',
            inset: 0,
            background: 'linear-gradient(180deg, rgba(0,0,0,0.15) 0%, rgba(0,0,0,0.05) 45%, rgba(0,0,0,0.7) 100%)',
          }}
        />
        {logo ? (
          <Box
            component="img"
            src={logo}
            alt=""
            loading="lazy"
            onError={() => setLogoOk(false)}
            sx={{
              position: 'absolute',
              left: '50%',
              top: '46%',
              transform: 'translate(-50%, -50%)',
              maxWidth: '58%',
              maxHeight: '42%',
              objectFit: 'contain',
              filter: 'drop-shadow(0 4px 14px rgba(0,0,0,0.6))',
            }}
          />
        ) : (
          !hero && (
            <Box sx={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center' }}>
              <Avatar name={name} src={stream.streamer?.avatar_url} size={64} sx={{ fontSize: 26 }} />
            </Box>
          )
        )}
        <Box sx={{ position: 'absolute', top: 10, left: 10, display: 'flex', gap: '6px' }}>
          <OverlayPill tone="red">
            <Box component="span" sx={{ width: 6, height: 6, borderRadius: '50%', bgcolor: '#fff' }} />
            LIVE
          </OverlayPill>
          {stream.private && (
            <OverlayPill sx={{ bgcolor: 'rgb(var(--fs-well) / 0.78)' }}>
              <LockIcon sx={{ fontSize: 13 }} />
              Private
            </OverlayPill>
          )}
        </Box>
        <Box sx={{ position: 'absolute', left: 10, bottom: 10, display: 'flex', gap: '6px' }}>
          <OverlayPill sx={{ bgcolor: 'rgb(var(--fs-well) / 0.78)' }}>
            <VisibilityIcon sx={{ fontSize: 14 }} />
            {stream.viewers}
          </OverlayPill>
        </Box>
        <Box sx={{ position: 'absolute', right: 10, bottom: 10 }}>
          <OverlayPill sx={{ bgcolor: 'rgb(var(--fs-well) / 0.78)', fontVariantNumeric: 'tabular-nums' }}>
            {clock(since)}
          </OverlayPill>
        </Box>
      </ButtonBase>
      <Box sx={{ display: 'flex', gap: '10px', p: '12px' }}>
        <Avatar name={name} src={stream.streamer?.avatar_url} size={36} play={overName} />
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Box
            onClick={onOpen}
            sx={{
              fontWeight: 700,
              fontSize: 15,
              lineHeight: 1.35,
              cursor: 'pointer',
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
            }}
          >
            {stream.title || `${name}’s stream`}
          </Box>
          <Box sx={{ fontSize: 13.5, color: C.muted, mt: '2px' }}>
            <span {...hover}>{name}</span>
          </Box>
          {game?.name && (
            <Box sx={{ mt: '8px' }}>
              <GamePill name={game.name} game={game} />
            </Box>
          )}
        </Box>
      </Box>
    </Box>
  )
}

function RoomRow({ room, onOpen }) {
  const [overName, hover] = useHover()
  const name = room.streamer?.name || room.streamer?.username
  return (
    <ButtonBase
      onClick={onOpen}
      sx={{
        display: 'flex',
        alignItems: 'center',
        gap: '12px',
        width: '100%',
        textAlign: 'left',
        p: '12px 14px',
        borderRadius: '10px',
        border: `1px solid ${C.rowBorder}`,
        bgcolor: C.chat,
        '&:hover': { bgcolor: C.raised },
      }}
    >
      <Avatar name={name} src={room.streamer?.avatar_url} size={40} play={overName} />
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: '6px', fontWeight: 700, fontSize: 15 }}>
          <span {...hover}>{name}</span>
          {room.private && <LockIcon sx={{ fontSize: 14, color: C.muted }} />}
        </Box>
        <Box
          sx={{
            fontSize: 13,
            color: C.muted,
            mt: '2px',
            whiteSpace: 'nowrap',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
          }}
        >
          {room.last_live ? `Last live ${ago(room.last_live)}` : 'Hasn’t streamed yet'}
          {room.title ? ` · Next: ${room.title}` : ''}
        </Box>
      </Box>
      <Box
        sx={{
          px: '8px',
          py: '2px',
          borderRadius: '5px',
          border: `1px solid ${C.border}`,
          fontSize: 11.5,
          fontWeight: 800,
          letterSpacing: '0.08em',
          color: C.muted,
        }}
      >
        OFFLINE
      </Box>
    </ButtonBase>
  )
}

/** Which page /live is: this one, or why there is none on a server without live streaming. */
export default function LiveHome({ isAdmin }) {
  const [config, setConfig] = React.useState(() => getSetting('ui_config'))
  React.useEffect(() => {
    let current = true
    loadUiConfig()
      .then((c) => current && setConfig(c))
      .catch(() => current && setConfig((c) => c || {}))
    return () => {
      current = false
    }
  }, [])
  if (!config) return <Box sx={{ minHeight: '100vh', bgcolor: C.page }} />
  if (config.live_streaming_enabled === false) {
    return <LiveOff isAdmin={isAdmin} message={config.live_streaming_off_message} />
  }
  return <LiveBrowser />
}

function LiveBrowser() {
  const navigate = useNavigate()
  const [data, setData] = React.useState(null)
  const [vods, setVods] = React.useState(null)
  // Set once /live has decided, on arrival, between opening the one room and
  // showing the browser. Once showing, it stays: a stream ending while someone
  // looks at it changes the tiles, never sends them away or empties the page.
  const [browsing, setBrowsing] = React.useState(false)
  const decided = React.useRef(false)
  const now = useNow((data?.live?.length || 0) > 0)

  const load = React.useCallback(async () => {
    try {
      setData((await LiveStreamService.listStreams()).data)
    } catch {
      setData((d) => d || { error: true })
    }
  }, [])

  React.useEffect(() => {
    load()
    const t = setInterval(load, POLL_MS)
    return () => clearInterval(t)
  }, [load])

  const live = data?.live || []
  const offline = data?.offline || []
  const open = (username) => navigate(roomPath(username))

  React.useEffect(() => {
    if (!data || data.error || decided.current) return
    decided.current = true
    const only = live.length === 1 ? live[0] : live.length === 0 && offline.length === 1 ? offline[0] : null
    if (only?.streamer?.username) navigate(roomPath(only.streamer.username), { replace: true })
    else setBrowsing(true)
  }, [data]) // eslint-disable-line react-hooks/exhaustive-deps

  React.useEffect(() => {
    if (!browsing || vods) return
    LiveStreamService.listVods()
      .then((r) => setVods(r.data.vods.slice(0, 12)))
      .catch(() => setVods([]))
  }, [browsing, vods])

  if (!data || !browsing) {
    if (data?.error) {
      return (
        <Box sx={{ bgcolor: C.page, minHeight: '100vh', p: { xs: 2, md: 3 } }}>
          <EmptyState
            icon={ErrorOutlineIcon}
            title="Live can’t be reached"
            description="The live service isn’t answering right now. It comes back on its own; try again in a moment."
            primaryAction={{ label: 'Try again', onClick: () => window.location.reload() }}
          />
        </Box>
      )
    }
    return <Box sx={{ minHeight: '100vh', bgcolor: C.page }} />
  }

  const me = data.me
  const yourRoom = me ? { label: 'Your room', icon: VideocamIcon, onClick: () => open(me.username) } : undefined
  return (
    <Box sx={{ bgcolor: C.page, minHeight: '100vh', display: 'flex', flexDirection: 'column' }}>
      {live.length > 0 ? (
        <Box
          sx={{ px: { xs: 2, md: 3 }, pt: 3, pb: 1, display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}
        >
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Box component="h1" sx={{ m: 0, fontSize: 24, fontWeight: 900 }}>
              Live now
            </Box>
            <Box sx={{ fontSize: 14, color: C.muted, mt: '4px' }}>
              {`${live.length} ${live.length === 1 ? 'stream' : 'streams'} · ${live.reduce((n, s) => n + (s.viewers || 0), 0)} watching`}
            </Box>
          </Box>
          {me && (
            <ButtonBase
              onClick={() => open(me.username)}
              sx={{
                gap: '8px',
                height: 38,
                px: '16px',
                borderRadius: '8px',
                border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.18)',
                fontWeight: 600,
                fontSize: 14,
                '&:hover': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.349)', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.039)' },
              }}
            >
              <VideocamIcon sx={{ fontSize: 20 }} /> Your room
            </ButtonBase>
          )}
        </Box>
      ) : (
        <Box sx={{ px: { xs: 2, md: 3 }, pt: 3 }}>
          <EmptyState
            icon={SensorsIcon}
            title="Nobody’s live right now"
            description={
              me
                ? 'Streams show up here as soon as someone goes live. To go live yourself, open your room for the OBS settings.'
                : offline.length
                  ? 'Streams show up here as soon as someone goes live.'
                  : 'No one on this server streams yet. An administrator can give an account the Go live permission under Users.'
            }
            primaryAction={yourRoom}
          />
        </Box>
      )}

      {live.length > 0 && (
        <Box
          sx={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))',
            gap: 2,
            px: { xs: 2, md: 3 },
            pt: 2,
          }}
        >
          {live.map((s) => (
            <StreamTile key={s.streamer?.username} stream={s} now={now} onOpen={() => open(s.streamer.username)} />
          ))}
        </Box>
      )}

      {offline.length > 0 && (
        <Box sx={{ px: { xs: 2, md: 3 }, pt: 3 }}>
          <Box sx={{ fontWeight: 700, fontSize: 17, mb: 1.5 }}>{live.length ? 'Offline' : 'Rooms'}</Box>
          <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))', gap: 1.5 }}>
            {offline.map((r) => (
              <RoomRow key={r.streamer?.username} room={r} onOpen={() => open(r.streamer.username)} />
            ))}
          </Box>
        </Box>
      )}

      {/* Only once there is something to show: an empty list under the empty state says nothing new. */}
      {vods?.length > 0 && <PastStreams title="Recent streams" vods={vods} onChange={setVods} />}
    </Box>
  )
}
