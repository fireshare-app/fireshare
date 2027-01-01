import React from 'react'
import { CollectionService } from '../../services'
import { collectionVideoUrls, getCollectionPosterUrl, getVideoSources } from '../../common/utils'
import { getResumePosition, markFinished, saveProgress } from '../../common/videoProgress'
import { useWatchReporter } from '../../common/watchSync'
import VideoJSPlayer from '../player/VideoJSPlayer'
import { SButton, TextInput } from '../settings/SettingsUI'
import './collection.css'

// Where this browser keeps a video's place (videoProgress): by the video's own id
// when the page is told it, so the place is the same one its own page keeps, and
// otherwise by its id in the collection.
export const progressKey = (video) => video.video_id || video.id

/** The shape the player is given: the video's own when it is wider than 16:9, so there are no
 * bars over and under it, and 16:9 for all others. */
export const stageShape = (info) => {
  const shape = info?.has_crop || !info?.width || !info?.height ? 0 : info.width / info.height
  return Math.min(2.4, Math.max(16 / 9, shape))
}

/**
 * The player for the video picked from the collection. Remounted for every video
 * (keyed by id), so the start position and the view count are per video. Give it nothing
 * made anew for every render: it is drawn again only when something it is given changes.
 *
 * Everything goes by the video's `id` in the collection (`uuid`), never by its own
 * id: its files, live streams, poster, view, watch record and password.
 *
 * Progress is kept in this browser for everyone and, for a signed-in account,
 * on the server too (`serverWatch` is the account's record when it opened).
 *
 * `handle` is given the player while there is one, and `theater` is VideoJSPlayer's.
 */
const CollectionPlayer = React.memo(function CollectionPlayer({
  uuid,
  video,
  uiConfig,
  unlocked,
  authenticated,
  serverWatch,
  onUnlocked,
  onEnded,
  handle,
  theater,
}) {
  const id = video.id
  const key = progressKey(video)
  const duration = video.info?.duration
  const playerRef = React.useRef(null)
  const lastSavedRef = React.useRef(0)
  const viewAddedRef = React.useRef(false)
  const onEndedRef = React.useRef(onEnded)
  onEndedRef.current = onEnded
  const [startTime] = React.useState(() => getResumePosition(key, duration, serverWatch))
  const reporter = useWatchReporter(id, duration, authenticated && unlocked, CollectionService.watchPath(uuid, id))
  const posterUrl = getCollectionPosterUrl(uuid, id)
  const [password, setPassword] = React.useState('')
  const [passwordError, setPasswordError] = React.useState(null)
  const [busy, setBusy] = React.useState(false)

  const sources = React.useMemo(
    () =>
      uiConfig
        ? getVideoSources(id, video.info, video.extension || '.mp4', {
            defaultQuality: uiConfig.default_quality,
            live: uiConfig.live_transcode,
            urls: collectionVideoUrls(uuid, id),
          })
        : null,
    [uuid, id, video.info, video.extension, uiConfig],
  )

  // Views count as on the watch page: after ten seconds, or at once for a clip
  // shorter than that.
  React.useEffect(() => {
    if (unlocked && !viewAddedRef.current && (!duration || duration < 10)) {
      viewAddedRef.current = true
      CollectionService.addView(uuid, id).catch(() => {})
    }
  }, [unlocked, uuid, id, duration])

  const savePosition = React.useCallback(() => {
    const t = playerRef.current?.currentTime?.()
    // 0 is what a torn-down element reports, not a real position.
    if (t && t > 0) saveProgress(key, t, duration)
  }, [key, duration])

  const handlePause = React.useCallback(() => {
    savePosition()
    reporter.onPause()
  }, [savePosition, reporter])

  React.useEffect(() => {
    const onHide = () => savePosition()
    window.addEventListener('pagehide', onHide)
    document.addEventListener('visibilitychange', onHide)
    return () => {
      savePosition()
      window.removeEventListener('pagehide', onHide)
      document.removeEventListener('visibilitychange', onHide)
    }
  }, [savePosition])

  React.useEffect(
    () => () => {
      handle.current = null
    },
    [handle],
  )

  const handleReady = (player) => {
    playerRef.current = player
    handle.current = player
    const el = player.el?.()
    if (!el) return
    el.addEventListener('pause', handlePause)
    el.addEventListener('ended', () => {
      const total = el.duration || duration
      markFinished(key, total)
      reporter.onEnded(total)
      onEndedRef.current?.()
    })
  }

  const handleTimeUpdate = (e) => {
    if (!viewAddedRef.current && e.playedSeconds >= 10) {
      viewAddedRef.current = true
      CollectionService.addView(uuid, id).catch(() => {})
    }
    const now = Date.now()
    if (now - lastSavedRef.current > 5000 && e.playedSeconds > 0) {
      lastSavedRef.current = now
      saveProgress(key, e.playedSeconds, duration)
    }
    reporter.onTime(e.playedSeconds)
  }

  const unlock = async () => {
    if (!password || busy) return
    setBusy(true)
    setPasswordError(null)
    try {
      await CollectionService.unlockVideo(uuid, id, password)
      onUnlocked(id)
    } catch (err) {
      const status = err.response?.status
      const messages = { 403: 'Incorrect password.', 429: 'Too many attempts. Try again later.' }
      setPasswordError(messages[status] || 'An error occurred.')
      setBusy(false)
    }
  }

  return (
    <div className="cl-stage" style={{ '--ar': stageShape(video.info) }}>
      {unlocked ? (
        sources && (
          <VideoJSPlayer
            sources={sources}
            hardwareFallback={uiConfig?.hardware_decode_fallback !== false}
            poster={posterUrl}
            autoplay
            controls
            onTimeUpdate={handleTimeUpdate}
            onReady={handleReady}
            startTime={startTime}
            style={{ position: 'absolute', top: 0, left: 0, width: '100%', height: '100%' }}
            fluid={false}
            fill
            // Keeps an iPhone playing it here, above the list, not fullscreen.
            playsinline
            theater={theater}
          />
        )
      ) : (
        <div className="cl-locked" style={{ backgroundImage: `url(${posterUrl})` }}>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              unlock()
            }}
          >
            <b>This video has its own password</b>
            <TextInput
              type="password"
              placeholder="Password"
              aria-label="The video’s password"
              value={password}
              error={Boolean(passwordError)}
              onChange={(e) => setPassword(e.target.value)}
            />
            {passwordError && (
              <div className="bad" role="alert">
                {passwordError}
              </div>
            )}
            <SButton type="submit" variant="primary" disabled={busy || !password} sx={{ width: '100%' }}>
              {busy ? 'Checking…' : 'Unlock'}
            </SButton>
          </form>
        </div>
      )}
    </div>
  )
})

export default CollectionPlayer
