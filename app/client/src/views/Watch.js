import React, { useRef } from 'react'
import { saveProgress, getResumeTime, markFinished } from '../common/videoProgress'
import { useWatchReporter } from '../common/watchSync'
import { useLocation, useParams } from 'react-router-dom'
import { Button, CircularProgress, Divider, TextField, Typography, Box } from '@mui/material'
import { Helmet } from 'react-helmet'
import LockIcon from '@mui/icons-material/Lock'
import VideocamOffIcon from '@mui/icons-material/VideocamOff'
import NotFound from './NotFound'
import LinkEnded from './LinkEnded'
import ShareButton from '../components/share/ShareButton'
import ShareDialog from '../components/share/ShareDialog'
import { VideoService, GameService } from '../services'
import { plural } from '../common/trash'
import { LIVE_COLORS as C } from '../components/live/liveUi'
import { getServedBy, getUrl, getVideoSources } from '../common/utils'
import { loadUiConfig } from '../common/uiConfig'
import VideoJSPlayer from '../components/player/VideoJSPlayer'
import UploaderMention from '../components/user/UploaderMention'
import ClipSource from '../components/live/clips/ClipSource'
import ChatBubbleOutlineIcon from '@mui/icons-material/ChatBubbleOutline'
import ButtonBase from '@mui/material/ButtonBase'
import useMediaQuery from '@mui/material/useMediaQuery'
import Comments from '../components/comments/Comments'
import Reactions, { pillSx } from '../components/comments/Reactions'
import useComments from '../components/comments/useComments'

const URL = getUrl()
const SERVED_BY = getServedBy()
const APP_ORIGIN = window.location.origin

// The player fills what the first screen has left; on a phone it is as tall as the video.
const stageSx = (info) => ({
  position: 'relative',
  width: '100%',
  bgcolor: '#000',
  flex: { xs: 'none', sm: '1 1 auto' },
  minHeight: 0,
  aspectRatio: { xs: `${info?.width || 16} / ${info?.height || 9}`, sm: 'auto' },
  maxHeight: { xs: '75vh', sm: 'none' },
})

function useQuery() {
  const { search } = useLocation()

  return React.useMemo(() => new URLSearchParams(search), [search])
}

const Watch = ({ authenticated }) => {
  const { id } = useParams()
  const query = useQuery()
  const time = query.get('t')
  // Set by a link that expires: the server opens the video, and counts its view, for it.
  const share = query.get('share')
  const [details, setDetails] = React.useState(null)
  const [notFound, setNotFound] = React.useState(false)
  const [views, setViews] = React.useState()
  const [viewAdded, setViewAdded] = React.useState(false)
  const [selectedGame, setSelectedGame] = React.useState(null)
  const [gamePillColor, setGamePillColor] = React.useState(null)
  const [unlocked, setUnlocked] = React.useState(false)
  const phone = useMediaQuery((theme) => theme.breakpoints.down('sm'))
  const comments = useComments(id, unlocked)
  const commentsRef = useRef(null)
  const [passwordInput, setPasswordInput] = React.useState('')
  const [passwordError, setPasswordError] = React.useState(null)
  const [passwordLoading, setPasswordLoading] = React.useState(false)
  // The public config, which holds the default quality. The player waits for it: on a
  // first visit nothing is cached yet, and the starting quality is taken at mount.
  const [uiConfig, setUiConfig] = React.useState(null)

  const videoPlayerRef = useRef(null)
  const lastSavedRef = useRef(0)
  const pageRef = useRef(null)
  // Signed-in accounts also keep their place on the server, so collections show
  // what they have watched on any device.
  const watchReporter = useWatchReporter(id, details?.info?.duration, Boolean(authenticated && unlocked))
  // Where the player was when Share was pressed, while its dialog is open.
  const [sharing, setSharing] = React.useState(null)
  const [linksOnly, setLinksOnly] = React.useState(false)

  React.useEffect(() => {
    async function fetch() {
      try {
        const resp = (await VideoService.getDetails(id, share)).data
        const videoViews = (await VideoService.getViews(id)).data
        setDetails(resp)
        setLinksOnly(Boolean(resp.info?.links_only))
        setViews(videoViews)
        setUnlocked(authenticated || !resp.info?.has_password || resp.info?.session_unlocked === true)
        if (!resp.info?.duration || resp.info?.duration < 10) {
          setViewAdded(true)
          VideoService.addView(id, share).catch((err) => console.error(err))
        }
        try {
          const gameData = (await GameService.getVideoGame(id)).data
          setSelectedGame(gameData || null)
        } catch {
          setSelectedGame(null)
        }
      } catch (err) {
        const reason = err.response?.status === 403 && err.response.data?.reason
        if (reason) {
          setNotFound({ closed: reason })
        } else if (err.response && err.response.status === 404) {
          setNotFound({
            icon: VideocamOffIcon,
            title: 'Video not found',
            body: 'It may have been deleted or made private, or the link is incorrect.',
          })
        } else {
          setNotFound({ error: true })
        }
      }
    }
    if (details == null) fetch()
  }, [details, id])

  React.useEffect(() => {
    let cancelled = false
    loadUiConfig()
      .catch((err) => {
        console.error(err)
        return {}
      })
      .then((config) => {
        if (!cancelled) setUiConfig(config)
      })
    return () => {
      cancelled = true
    }
  }, [])

  // Built once per video rather than on every render. Picking the other Source variant
  // by hand is remembered, and a list rebuilt from that would reorder under the player
  // and send it back to its starting source.
  const sources = React.useMemo(
    () =>
      details && uiConfig
        ? getVideoSources(id, details.info, details.extension || '.mp4', {
            defaultQuality: uiConfig.default_quality,
            live: uiConfig.live_transcode,
          })
        : null,
    [id, details, uiConfig],
  )

  React.useEffect(() => {
    if (!selectedGame?.icon_url) {
      setGamePillColor(null)
      return
    }

    const img = new Image()
    img.crossOrigin = 'anonymous'

    img.onload = () => {
      const SIZE = 64
      const canvas = document.createElement('canvas')
      canvas.width = SIZE
      canvas.height = SIZE
      const ctx = canvas.getContext('2d')
      ctx.drawImage(img, 0, 0, SIZE, SIZE)

      const { data } = ctx.getImageData(0, 0, SIZE, SIZE)
      let bestColor = null
      let bestSaturation = -1

      for (let i = 0; i < data.length; i += 4) {
        const alpha = data[i + 3]
        if (alpha < 128) continue

        const r = data[i] / 255
        const g = data[i + 1] / 255
        const b = data[i + 2] / 255

        const max = Math.max(r, g, b)
        const min = Math.min(r, g, b)
        const lightness = (max + min) / 2

        if (lightness < 0.15 || lightness > 0.92) continue

        const chroma = max - min
        const saturation = chroma === 0 ? 0 : chroma / (1 - Math.abs(2 * lightness - 1))

        if (saturation > bestSaturation) {
          bestSaturation = saturation
          bestColor = [data[i], data[i + 1], data[i + 2]]
        }
      }

      setGamePillColor(bestSaturation > 0.2 ? bestColor : null)
    }

    img.onerror = () => setGamePillColor(null)
    img.src = selectedGame.icon_url
  }, [selectedGame?.icon_url])

  const getCurrentTime = () => {
    if (videoPlayerRef.current && typeof videoPlayerRef.current.currentTime === 'function') {
      const time = videoPlayerRef.current.currentTime()
      return time && !isNaN(time) ? time : 0
    }
    return 0
  }

  // A time in a comment: the player goes there, and back into view.
  const seek = (seconds) => {
    videoPlayerRef.current?.seek?.(seconds)
    videoPlayerRef.current?.play?.()
    pageRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  const handleTimeUpdate = (e) => {
    if (!viewAdded && e.playedSeconds >= 10) {
      setViewAdded(true)
      VideoService.addView(id, share).catch((err) => console.error(err))
    }
    const now = Date.now()
    if (now - lastSavedRef.current > 5000) {
      lastSavedRef.current = now
      saveProgress(id, e.playedSeconds, details?.info?.duration)
    }
    watchReporter.onTime(e.playedSeconds)
  }

  const getPosterUrl = () => {
    if (SERVED_BY === 'nginx') {
      return `${URL}/_content/derived/${id}/thumbnail`
    }
    return `${URL}/api/video/poster?id=${id}`
  }

  const handleUnlock = async () => {
    if (!passwordInput) return
    setPasswordLoading(true)
    setPasswordError(null)
    try {
      await VideoService.unlockVideo(id, passwordInput)
      setUnlocked(true)
    } catch (err) {
      const messages = { 403: 'Incorrect password.', 429: 'Too many attempts. Try again in a few minutes.' }
      setPasswordError(messages[err.response?.status] || 'An error occurred.')
      setPasswordLoading(false)
    }
  }

  if (notFound?.closed) return <LinkEnded expired={notFound.closed === 'expired'} videoId={id} authenticated={authenticated} />
  if (notFound) return <NotFound {...notFound} />
  if (!details) return null

  return (
    <>
      {/*
        Every child here has to be a plain element: react-helmet reads each
        child's `type` as a tag name, and a Fragment's type is a Symbol, which
        threw "Cannot convert a Symbol value to a string" and took the whole
        page down for any video without a password. Repeat the condition per tag
        rather than grouping them.

        Meta values also go in `content`, not `value` — react-helmet only carries
        over the attributes a meta tag actually has, so `value` produced tags
        that said nothing. Crawlers read the server-rendered /w/ page anyway
        (templates/metadata.html), but these should still be right.
      */}
      <Helmet>
        <title>{details?.info?.title}</title>
        <meta name="description" content={details?.info?.description} />
        <meta name="author" content={details?.credited_to || details?.uploader?.name || ''} />
        <meta property="og:type" content="video" />
        <meta property="og:url" content={window.location.href} />
        <meta property="og:title" content={details?.info?.title} />
        {details?.info?.description && <meta property="og:description" content={details?.info?.description} />}
        <meta property="og:image" content={`${URL}/api/video/poster?id=${id}`} />
        {!details?.info?.has_password && (
          <meta
            property="og:video"
            content={
              SERVED_BY === 'nginx'
                ? `${URL}/_content/video/${id}${details?.extension || '.mp4'}`
                : `${URL}/api/video?id=${id}`
            }
          />
        )}
        {!details?.info?.has_password && <meta property="og:video:width" content={details?.info?.width} />}
        {!details?.info?.has_password && <meta property="og:video:height" content={details?.info?.height} />}
        <meta property="og:site_name" content={uiConfig?.share_site_name || 'Fireshare'} />
      </Helmet>
      <Box ref={pageRef} sx={{ display: 'flex', height: { xs: 'auto', sm: '100vh' }, flexDirection: 'column' }}>
        {unlocked ? (
          <Box
            sx={{ ...stageSx(details.info), '& > div': { borderRadius: 0 } }}
          >
            {sources && (
              <VideoJSPlayer
                sources={sources}
                audio={{ videoId: id, tracks: details.info?.audio_tracks }}
                hardwareFallback={uiConfig?.hardware_decode_fallback !== false}
                poster={getPosterUrl()}
                autoplay={true}
                controls={true}
                onTimeUpdate={handleTimeUpdate}
                onReady={(player) => {
                  videoPlayerRef.current = player
                  const el = player.el?.()
                  el?.addEventListener('pause', () => watchReporter.onPause())
                  el?.addEventListener('ended', () => {
                    markFinished(id, el.duration || details?.info?.duration)
                    watchReporter.onEnded(el.duration || details?.info?.duration)
                  })
                }}
                exactStart={Boolean(time)}
                startTime={time ? parseFloat(time) : getResumeTime(id, details?.info?.duration)}
                style={{ position: 'absolute', top: 0, left: 0, width: '100%', height: '100%' }}
                fluid={false}
                fill={true}
              />
            )}
          </Box>
        ) : (
          <Box
            sx={{
              ...stageSx(details.info),
              minHeight: { xs: 320, sm: 0 },
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              backgroundImage: `url(${getPosterUrl()})`,
              backgroundSize: 'cover',
              backgroundPosition: 'center',
              overflow: 'hidden',
            }}
          >
            {/* Dim overlay */}
            <Box sx={{ position: 'absolute', inset: 0, bgcolor: 'rgba(0,0,0,0.72)', backdropFilter: 'blur(6px)' }} />
            {/* Unlock form */}
            <Box
              sx={{
                position: 'relative',
                zIndex: 1,
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                gap: 2,
                width: '100%',
                maxWidth: 360,
                px: 3,
              }}
            >
              <LockIcon sx={{ fontSize: 48, color: 'rgb(var(--fs-text))' }} />
              <Typography variant="h6" sx={{ fontWeight: 700, color: 'rgb(var(--fs-text))', textAlign: 'center' }}>
                Password Protected
              </Typography>
              <Typography sx={{ fontSize: 14, color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))', textAlign: 'center' }}>
                Enter the password to watch this video.
              </Typography>
              <TextField
                fullWidth
                type="password"
                placeholder="Password"
                value={passwordInput}
                onChange={(e) => setPasswordInput(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && handleUnlock()}
                autoFocus
                error={!!passwordError}
                helperText={passwordError || ''}
                sx={{
                  '& .MuiOutlinedInput-root': {
                    color: 'rgb(var(--fs-text))',
                    bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
                    '& fieldset': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.2)' },
                    '&:hover fieldset': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)' },
                    '&.Mui-focused fieldset': { borderColor: 'rgb(var(--fs-pale))' },
                  },
                  '& .MuiFormHelperText-root': { color: 'var(--fs-bad, #EF5350)' },
                }}
              />
              <Button
                fullWidth
                variant="contained"
                onClick={handleUnlock}
                disabled={passwordLoading || !passwordInput}
                sx={{ bgcolor: 'rgb(var(--fs-accent-deep))', '&:hover': { bgcolor: 'rgb(var(--fs-accent-deepest))' }, py: 1.25 }}
              >
                {passwordLoading ? <CircularProgress size={22} sx={{ color: 'rgb(var(--fs-text))' }} /> : 'Unlock'}
              </Button>
            </Box>
          </Box>
        )}
        <Box
          sx={{
            flexShrink: 0,
            bgcolor: 'rgb(var(--fs-panel))',
            borderTop: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
            px: { xs: 2, sm: 3 },
            py: 2,
            display: 'flex',
            flexDirection: 'column',
            gap: 1.5,
          }}
        >
          <Box
            sx={{
              display: 'flex',
              alignItems: 'flex-start',
              justifyContent: 'space-between',
              gap: 2,
              flexWrap: 'wrap',
            }}
          >
            {/* Left: title + views/date */}
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.5, flex: 1, minWidth: { xs: '100%', sm: 200 } }}>
              <Typography
                sx={{
                  fontWeight: 900,
                  fontSize: { xs: 16, sm: 21 },
                  color: 'rgb(var(--fs-text))',
                  lineHeight: 1.3,
                  letterSpacing: '-0.03em',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                }}
              >
                {details?.info?.title || 'Untitled'}
              </Typography>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: { xs: 1, sm: 1.5 }, flexWrap: 'wrap' }}>
                {views != null && (
                  <Typography sx={{ fontSize: 14, color: 'rgb(var(--fs-text) / max(0.333, var(--fs-least, 0)))' }}>
                    {views.toLocaleString()} {views === 1 ? 'view' : 'views'}
                  </Typography>
                )}
                {details?.recorded_at && (
                  <>
                    <Typography sx={{ fontSize: 14, color: 'rgb(var(--fs-text) / max(0.333, var(--fs-least, 0)))' }}>|</Typography>
                    <Typography sx={{ fontSize: 14, color: 'rgb(var(--fs-text) / max(0.333, var(--fs-least, 0)))' }}>
                      {new Date(details.recorded_at).toLocaleDateString('en-US', {
                        month: 'short',
                        day: 'numeric',
                        year: 'numeric',
                      })}
                    </Typography>
                  </>
                )}
                {details?.uploader && (
                  <>
                    <Typography sx={{ fontSize: 14, color: 'rgb(var(--fs-text) / max(0.333, var(--fs-least, 0)))' }}>|</Typography>
                    <UploaderMention uploader={details.uploader} size={20} />
                  </>
                )}
                {details?.credited_to && (
                  <>
                    <Typography sx={{ fontSize: 14, color: 'rgb(var(--fs-text) / max(0.333, var(--fs-least, 0)))' }}>|</Typography>
                    <Typography sx={{ fontSize: 14, color: 'rgb(var(--fs-text) / max(0.333, var(--fs-least, 0)))', minWidth: 0, overflowWrap: 'anywhere' }}>
                      Posted by {details.credited_to}
                    </Typography>
                  </>
                )}
              </Box>
            </Box>

            {/* Right: game pill */}
            {selectedGame && (
              <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 1, flexShrink: 0 }}>
                <Box
                  component={selectedGame.steamgriddb_id ? 'a' : 'div'}
                  href={selectedGame.steamgriddb_id ? `${APP_ORIGIN}/games/${selectedGame.steamgriddb_id}` : undefined}
                  sx={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 0.75,
                    bgcolor: gamePillColor ? `rgba(${gamePillColor.join(',')}, 0.15)` : 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
                    border: `1px solid ${gamePillColor ? `rgba(${gamePillColor.join(',')}, 0.5)` : 'rgb(var(--fs-tint, var(--fs-text)) / 0.149)'}`,
                    borderRadius: '8px',
                    px: 1,
                    py: 0.35,
                    textDecoration: 'none',
                    ...(selectedGame.steamgriddb_id && {
                      cursor: 'pointer',
                      '&:hover': {
                        bgcolor: gamePillColor ? `rgba(${gamePillColor.join(',')}, 0.4)` : 'rgb(var(--fs-tint, var(--fs-text)) / 0.133)',
                      },
                    }),
                  }}
                >
                  {selectedGame.icon_url && (
                    <img
                      src={selectedGame.icon_url}
                      alt=""
                      style={{ width: 20, height: 20, objectFit: 'contain', borderRadius: 3, flexShrink: 0 }}
                    />
                  )}
                  <Typography sx={{ fontSize: 12, color: 'rgb(var(--fs-text))', whiteSpace: 'nowrap' }}>
                    {selectedGame.name}
                  </Typography>
                </Box>
              </Box>
            )}
          </Box>

          {details?.info?.description && (
            <Typography sx={{ fontSize: 14, color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))', lineHeight: 1.6 }}>
              {details.info.description}
            </Typography>
          )}

          {details?.clip_of && <ClipSource source={details.clip_of} videoId={details.video_id} />}

          <Divider sx={{ borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)' }} />

          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Box sx={{ flex: 1, minWidth: 0 }}>
              {unlocked && <Reactions data={comments} signedIn={authenticated} small={phone} />}
            </Box>
            {unlocked && comments.status === 'ready' && comments.state === 'on' && (
              <ButtonBase
                aria-label={plural(comments.total, 'comment')}
                onClick={() => commentsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
                sx={pillSx}
              >
                <ChatBubbleOutlineIcon />
                {phone ? comments.total.toLocaleString() : plural(comments.total, 'comment')}
              </ButtonBase>
            )}
            <ShareButton short={phone} open={sharing !== null} onClick={() => setSharing(getCurrentTime())} />
          </Box>
        </Box>
      </Box>
      <ShareDialog
        open={sharing !== null}
        onClose={() => setSharing(null)}
        videoId={details.video_id}
        title={details.info?.title || 'Untitled'}
        start={sharing ?? 0}
        owner={Boolean(details.can_edit)}
        token={share}
        linksOnly={linksOnly}
        onAccess={(access) => setLinksOnly(access.links_only)}
      />
      {unlocked && comments.state !== 'disabled' && (
        <Box
          ref={commentsRef}
          component="section"
          aria-label="Comments"
          sx={{ bgcolor: C.page, px: { xs: 2, sm: 3 }, py: { xs: 2.5, sm: 4 } }}
        >
          <Box sx={{ maxWidth: 820, mx: 'auto' }}>
            <Comments data={comments} duration={details.info?.duration} onSeek={seek} />
          </Box>
        </Box>
      )}
    </>
  )
}

export default Watch
