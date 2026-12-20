import React from 'react'
import Hls from 'hls.js'
import { Box, Button, Chip, IconButton, Stack, Tooltip, Typography } from '@mui/material'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import VisibilityIcon from '@mui/icons-material/Visibility'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import RefreshIcon from '@mui/icons-material/Refresh'
import VideocamOffIcon from '@mui/icons-material/VideocamOff'
import { LiveStreamService } from '../services'
import { copyToClipboard } from '../common/utils'

// Live streaming spike: one stream, played with hls.js in low-latency mode, with
// the numbers that say how far behind live it is. The page polls the status and
// attaches when the stream comes online.

const STATUS_POLL_MS = 3000
const STATS_MS = 250

const clock = (ms) => {
  const d = new Date(ms)
  const pad = (n, w = 2) => String(n).padStart(w, '0')
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}.${pad(d.getMilliseconds(), 3)}`
}
const secs = (v) => (v == null || Number.isNaN(v) ? '—' : `${v.toFixed(2)} s`)

const Stat = ({ label, value, hint }) => (
  <Tooltip title={hint || ''} placement="top" disableHoverListener={!hint}>
    <Box sx={{ minWidth: 120 }}>
      <Typography
        sx={{ fontSize: 11, color: 'rgba(255,255,255,0.55)', textTransform: 'uppercase', letterSpacing: 0.6 }}
      >
        {label}
      </Typography>
      <Typography sx={{ fontSize: 18, fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>{value}</Typography>
    </Box>
  </Tooltip>
)

const CopyRow = ({ label, value, secret }) => {
  const [shown, setShown] = React.useState(!secret)
  return (
    <Box>
      <Typography sx={{ fontSize: 12, color: 'rgba(255,255,255,0.6)', mb: 0.5 }}>{label}</Typography>
      <Stack direction="row" alignItems="center" spacing={1}>
        <Box
          component="code"
          sx={{
            flex: 1,
            px: 1.5,
            py: 1,
            borderRadius: 1,
            bgcolor: 'rgba(255,255,255,0.06)',
            fontSize: 13,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
          }}
        >
          {shown ? value : '•'.repeat(24)}
        </Box>
        {secret && (
          <IconButton size="small" onClick={() => setShown((s) => !s)} aria-label={shown ? 'Hide' : 'Show'}>
            {shown ? <VisibilityOffIcon fontSize="small" /> : <VisibilityIcon fontSize="small" />}
          </IconButton>
        )}
        <IconButton size="small" onClick={() => copyToClipboard(value)} aria-label={`Copy ${label}`}>
          <ContentCopyIcon fontSize="small" />
        </IconButton>
      </Stack>
    </Box>
  )
}

const StreamSetup = () => {
  const [key, setKey] = React.useState(null)
  React.useEffect(() => {
    LiveStreamService.getKey()
      .then((r) => setKey(r.data))
      .catch(() => setKey(null))
  }, [])
  if (!key) return null
  const regenerate = async () => {
    if (!window.confirm('Make a new stream key? OBS will need the new one the next time it connects.')) return
    setKey((await LiveStreamService.regenerateKey()).data)
  }
  return (
    <Box sx={{ p: 2.5, borderRadius: 2, border: '1px solid rgba(255,255,255,0.1)', bgcolor: 'rgba(255,255,255,0.02)' }}>
      <Typography sx={{ fontWeight: 600, mb: 0.5 }}>Stream from OBS</Typography>
      <Typography sx={{ fontSize: 13, color: 'rgba(255,255,255,0.6)', mb: 2 }}>
        Settings → Stream → Service “Custom…”. In Settings → Output (Advanced), set the keyframe interval to 1 s:
        latency rises with it.
      </Typography>
      <Stack spacing={1.5}>
        <CopyRow label="Server" value={key.obs_server} />
        <CopyRow label="Stream Key" value={key.obs_stream_key} secret />
      </Stack>
      <Button size="small" startIcon={<RefreshIcon />} onClick={regenerate} sx={{ mt: 1.5 }}>
        New stream key
      </Button>
    </Box>
  )
}

const LiveStream = ({ isAdmin }) => {
  const videoRef = React.useRef(null)
  const hlsRef = React.useRef(null)
  const [status, setStatus] = React.useState(null)
  const [stats, setStats] = React.useState({})
  const [now, setNow] = React.useState(Date.now())
  const live = Boolean(status?.live)

  React.useEffect(() => {
    let stop = false
    const poll = async () => {
      try {
        const r = await LiveStreamService.getStatus()
        if (!stop) setStatus(r.data)
      } catch {
        if (!stop) setStatus({ live: false, unavailable: true })
      }
    }
    poll()
    const t = setInterval(poll, STATUS_POLL_MS)
    return () => {
      stop = true
      clearInterval(t)
    }
  }, [])

  React.useEffect(() => {
    const video = videoRef.current
    if (!live || !video) return undefined
    const src = status.playlist
    if (Hls.isSupported()) {
      const hls = new Hls({
        lowLatencyMode: true,
        backBufferLength: 30,
        // Speed up a little when behind the target instead of jumping.
        maxLiveSyncPlaybackRate: 1.5,
      })
      hlsRef.current = hls
      hls.on(Hls.Events.ERROR, (_e, data) => {
        if (!data.fatal) return
        if (data.type === Hls.ErrorTypes.NETWORK_ERROR) hls.startLoad()
        else if (data.type === Hls.ErrorTypes.MEDIA_ERROR) hls.recoverMediaError()
      })
      hls.loadSource(src)
      hls.attachMedia(video)
      return () => {
        hls.destroy()
        hlsRef.current = null
      }
    }
    // Safari on iPhone without Managed Media Source: its own player does LL-HLS.
    video.src = src
    return () => {
      video.removeAttribute('src')
      video.load()
    }
  }, [live, status?.playlist])

  React.useEffect(() => {
    const t = setInterval(() => {
      const t0 = Date.now()
      setNow(t0)
      const hls = hlsRef.current
      const video = videoRef.current
      if (!hls || !video) return
      const buffered = video.buffered.length ? video.buffered.end(video.buffered.length - 1) - video.currentTime : null
      const quality = video.getVideoPlaybackQuality?.()
      const level = hls.levels?.[hls.currentLevel] || hls.levels?.[0]
      const next = {
        latency: hls.latency,
        targetLatency: hls.targetLatency,
        // Wall clock of the frame on screen, from EXT-X-PROGRAM-DATE-TIME, which
        // MediaMTX stamps as each frame arrives: so this is ingest -> screen.
        ingestToScreen: hls.playingDate ? (t0 - hls.playingDate.getTime()) / 1000 : null,
        buffered,
        rate: video.playbackRate,
        dropped: quality ? `${quality.droppedVideoFrames}/${quality.totalVideoFrames}` : '—',
        resolution: video.videoWidth ? `${video.videoWidth}×${video.videoHeight}` : '—',
        bitrate: level?.bitrate ? `${(level.bitrate / 1e6).toFixed(1)} Mb/s` : '—',
        lowLatency: Boolean(hls.lowLatencyMode && hls.latestLevelDetails?.partList),
        partTarget: hls.latestLevelDetails?.partTarget,
      }
      window.__liveStats = { ...next, at: t0 }
      setStats(next)
    }, STATS_MS)
    return () => clearInterval(t)
  }, [])

  return (
    <Box sx={{ maxWidth: 1280, mx: 'auto', p: { xs: 1.5, md: 3 } }}>
      <Stack direction="row" alignItems="center" spacing={1.5} sx={{ mb: 2 }}>
        <Typography variant="h5" sx={{ fontWeight: 700 }}>
          Live
        </Typography>
        {live ? (
          <Chip size="small" label="LIVE" sx={{ bgcolor: '#e53935', color: '#fff', fontWeight: 700 }} />
        ) : (
          <Chip size="small" label="OFFLINE" variant="outlined" />
        )}
        <Box sx={{ flex: 1 }} />
        <Typography sx={{ fontVariantNumeric: 'tabular-nums', fontSize: 22, fontWeight: 600 }} data-testid="wall-clock">
          {clock(now)}
        </Typography>
      </Stack>

      <Box
        sx={{
          position: 'relative',
          aspectRatio: '16 / 9',
          bgcolor: '#000',
          borderRadius: 2,
          overflow: 'hidden',
        }}
      >
        <video
          ref={videoRef}
          autoPlay
          muted
          playsInline
          controls
          style={{ width: '100%', height: '100%', display: live ? 'block' : 'none' }}
        />
        {!live && (
          <Stack alignItems="center" justifyContent="center" spacing={1} sx={{ position: 'absolute', inset: 0 }}>
            <VideocamOffIcon sx={{ fontSize: 48, opacity: 0.5 }} />
            <Typography sx={{ opacity: 0.7 }}>
              {status?.unavailable || status?.server_up === false
                ? 'The stream server isn’t running'
                : 'Not live right now'}
            </Typography>
          </Stack>
        )}
      </Box>

      {live && (
        <Stack direction="row" flexWrap="wrap" useFlexGap spacing={3} sx={{ mt: 2 }}>
          <Stat
            label="Behind live edge"
            value={secs(stats.latency)}
            hint="hls.js: how far playback is behind the newest media in the playlist"
          />
          <Stat
            label="Ingest → screen"
            value={secs(stats.ingestToScreen)}
            hint="Now minus the frame's program date-time, which MediaMTX stamps on arrival. Add the encoder and upload delay for glass-to-glass."
          />
          <Stat label="Viewers" value={status?.viewers ?? '—'} />
          <Stat label="Target" value={secs(stats.targetLatency)} />
          <Stat label="Buffer" value={secs(stats.buffered)} />
          <Stat label="Rate" value={stats.rate ? `${stats.rate.toFixed(2)}×` : '—'} />
          <Stat label="Resolution" value={stats.resolution || '—'} />
          <Stat label="Bitrate" value={stats.bitrate || '—'} />
          <Stat label="Dropped" value={stats.dropped || '—'} />
          <Stat
            label="LL-HLS parts"
            value={stats.lowLatency ? `on (${stats.partTarget?.toFixed(2)} s)` : 'off'}
            hint="Whether hls.js is loading partial segments"
          />
        </Stack>
      )}

      {isAdmin && (
        <Box sx={{ mt: 3, maxWidth: 640 }}>
          <StreamSetup />
        </Box>
      )}
    </Box>
  )
}

export default LiveStream
