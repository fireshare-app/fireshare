import React from 'react'
import { Helmet } from 'react-helmet'
import Box from '@mui/material/Box'
import IconButton from '@mui/material/IconButton'
import LinkOffIcon from '@mui/icons-material/LinkOff'
import LockIcon from '@mui/icons-material/Lock'
import OpenInNewIcon from '@mui/icons-material/OpenInNew'
import logo from '../assets/logo.png'
import { LIVE_COLORS as C } from '../components/live/liveUi'
import VideoJSPlayer from '../components/player/VideoJSPlayer'
import { SButton } from '../components/settings/SettingsUI'
import { getPosterUrl, getVideoSources } from '../common/utils'
import { loadUiConfig } from '../common/uiConfig'
import { VideoService } from '../services'

// The player on its own, for an <iframe> in someone else's page: ?t= where it starts,
// ?autoplay=1 (without sound, or no browser would) and ?loop=1.

const VIEW_SECONDS = 10

/** The title and the way to the video's own page, over the picture until it plays. */
function Brand({ title, href, shown }) {
  return (
    <Box
      sx={{
        position: 'absolute',
        zIndex: 4,
        top: 0,
        left: 0,
        right: 0,
        p: '12px 14px 34px',
        display: 'flex',
        alignItems: 'center',
        gap: '10px',
        color: '#fff',
        background: 'linear-gradient(rgb(var(--fs-panel) / 0.96), rgb(var(--fs-panel) / 0.75) 45%, transparent)',
        opacity: shown ? 1 : 0,
        visibility: shown ? 'visible' : 'hidden',
        transition: 'opacity .3s, visibility .3s',
        pointerEvents: 'none',
      }}
    >
      <Box component="img" src={logo} alt="" sx={{ height: 26 }} />
      <Box
        sx={{
          flex: 1,
          minWidth: 0,
          fontSize: 14,
          fontWeight: 700,
          whiteSpace: 'nowrap',
          overflow: 'hidden',
          textOverflow: 'ellipsis',
        }}
      >
        {title}
      </Box>
      <IconButton
        size="small"
        component="a"
        href={href}
        target="_blank"
        rel="noopener"
        aria-label="Open on Fireshare"
        title="Open on Fireshare"
        sx={{ color: 'rgb(var(--fs-text))', pointerEvents: 'auto' }}
      >
        <OpenInNewIcon sx={{ fontSize: 18 }} />
      </IconButton>
    </Box>
  )
}

/** In place of the player: a password to enter, which can't be done inside another site, or
 * nothing to show. */
function Closed({ locked, poster, href }) {
  const Icon = locked ? LockIcon : LinkOffIcon
  return (
    <Box
      sx={{
        position: 'relative',
        height: '100%',
        bgcolor: C.panel,
        color: 'rgb(var(--fs-text))',
        overflow: 'hidden',
        display: 'grid',
        placeItems: 'center',
      }}
    >
      {locked && (
        <Box
          component="img"
          src={poster}
          alt=""
          sx={{
            position: 'absolute',
            inset: 0,
            width: '100%',
            height: '100%',
            objectFit: 'cover',
            filter: 'blur(18px) brightness(.45)',
            transform: 'scale(1.1)',
          }}
        />
      )}
      <Box sx={{ position: 'relative', textAlign: 'center', px: 2 }}>
        <Icon sx={{ fontSize: { xs: 30, sm: 40 }, ...(!locked && { color: C.muted }) }} />
        <Box sx={{ fontWeight: 700, fontSize: { xs: 15, sm: 18 }, mt: '6px' }}>
          {locked ? 'This video needs a password' : 'This video isn’t available'}
        </Box>
        {locked && (
          <SButton
            variant="primary"
            component="a"
            href={href}
            target="_blank"
            rel="noopener"
            startIcon={<OpenInNewIcon />}
            sx={{ mt: '12px', height: { xs: 30, sm: 36 }, fontSize: { xs: 12.5, sm: 13 } }}
          >
            Unlock it on {window.location.host}
          </SButton>
        )}
      </Box>
    </Box>
  )
}

export default function Embed({ videoId }) {
  const options = React.useMemo(() => {
    const query = new URLSearchParams(window.location.search)
    const on = (name) => ['1', 'true'].includes(query.get(name))
    const start = parseFloat(query.get('t'))
    return { start: start > 0 ? start : 0, autoplay: on('autoplay'), loop: on('loop'), preview: on('preview') }
  }, [])
  const [video, setVideo] = React.useState(null)
  const [gone, setGone] = React.useState(false)
  const [config, setConfig] = React.useState(null)
  const [playing, setPlaying] = React.useState(false)
  const viewed = React.useRef(options.preview)

  React.useEffect(() => {
    let cancelled = false
    VideoService.getDetails(videoId).then(
      // One that opens only by its owner's links has no place in a page anyone can read,
      // whoever is signed in here.
      ({ data }) => !cancelled && (data.info && !data.info.links_only ? setVideo(data) : setGone(true)),
      () => !cancelled && setGone(true),
    )
    loadUiConfig().then(
      (c) => !cancelled && setConfig(c),
      () => !cancelled && setConfig({}),
    )
    return () => {
      cancelled = true
    }
  }, [videoId])

  const sources = React.useMemo(
    () =>
      video && config
        ? getVideoSources(videoId, video.info, video.extension || '.mp4', {
            defaultQuality: config.default_quality,
            live: config.live_transcode,
          })
        : null,
    [videoId, video, config],
  )

  const href = `/w/${videoId}`
  const locked = video?.info.has_password && !video.info.session_unlocked
  const poster = getPosterUrl(videoId)
  let content = null
  if (gone || locked) content = <Closed locked={Boolean(locked)} poster={poster} href={href} />
  else if (sources)
    content = (
      <>
        <VideoJSPlayer
          sources={sources}
          audio={{ videoId, tracks: video.info.audio_tracks }}
          hardwareFallback={config.hardware_decode_fallback !== false}
          poster={poster}
          autoplay={options.autoplay}
          muted={options.autoplay}
          loop={options.loop}
          // A page can hold several of these: none loads its video before it is wanted.
          preload={options.autoplay ? 'auto' : 'metadata'}
          exactStart
          startTime={options.start}
          playsinline
          fill
          style={{ borderRadius: 0 }}
          onReady={(player) => {
            const el = player.el()
            el.addEventListener('play', () => setPlaying(true))
            el.addEventListener('pause', () => setPlaying(false))
            setPlaying(!el.paused)
          }}
          onTimeUpdate={({ playedSeconds }) => {
            const enough = Math.min(VIEW_SECONDS, (video.info.duration || VIEW_SECONDS) / 2)
            if (viewed.current || playedSeconds < options.start + enough) return
            viewed.current = true
            VideoService.addView(videoId).catch(() => {})
          }}
        />
        <Brand title={video.info.title || 'Untitled'} href={href} shown={!playing} />
      </>
    )
  return (
    <Box sx={{ position: 'fixed', inset: 0, bgcolor: '#000', '& > div': { borderRadius: 0 } }}>
      <Helmet>
        <title>{video && !locked ? video.info.title : 'Fireshare'}</title>
        <meta name="robots" content="noindex" />
      </Helmet>
      {content}
    </Box>
  )
}
