import React from 'react'
import { useNavigate } from 'react-router-dom'
import { saveProgress, getResumeTime, markFinished } from '../../common/videoProgress'
import { useWatchReporter } from '../../common/watchSync'
import {
  applyVideoUpdate,
  copyLink,
  downloadFile,
  downloadLabel,
  downloadName,
  getPublicWatchUrl,
  getVideoSources,
  getVideoUrl,
} from '../../common/utils'
import { createPlayClock, usePlayClock } from '../../common/playClock'
import { loadUiConfig } from '../../common/uiConfig'
import { EditorService, VideoService } from '../../services'
import { cardPictureUrl } from '../cards/CardPicture'
import VideoJSPlayer from '../player/VideoJSPlayer'
import Comments from '../comments/Comments'
import Reactions from '../comments/Reactions'
import useComments from '../comments/useComments'
import { announceRender, refreshRenders, useVideoRender } from '../renders/rendersStore'
import ShareDialog from '../share/ShareDialog'
import { startText } from '../share/shareText'
import { CutIcon, DownloadIcon, EyeIcon, EyeOffIcon, LinkIcon, PenIcon, ShareIcon } from './icons'
import { isTall } from './mediaFacts'
import {
  Chips,
  GameCard,
  IconButton,
  MediaFrame,
  MediaHeading,
  MediaPanel,
  SessionStrip,
  Waiting,
  useStepKeys,
} from './MediaModalShell'
import MomentsSection from './MomentsSection'
import UpdateDetailsModal from './UpdateDetailsModal'
import useMoments from './useMoments'
import { EditSummary, FileFacts, RenderingCard, RevertDialog } from './VideoEditCards'

/** "From 3:48": whether the copied link starts where the player is. */
function FromHere({ clock, on, onToggle }) {
  const second = usePlayClock(clock, Math.floor)
  if (second < 1) return null
  return (
    <button
      type="button"
      className={on ? 'alt on' : 'alt'}
      aria-pressed={on}
      title="Start the link here"
      onClick={onToggle}
    >
      From {startText(second)}
    </button>
  )
}

/**
 * A video in the window: the player, and beside it what the video is about, its moments,
 * its comments, and what can be done with it. MediaViewer gives `item`, { id, start, details,
 * context, tags }: first as the page lists it, then another with all there is. A `brief` one
 * has only what its session says of it; the player and the actions wait for the rest.
 */
const VideoModal = ({ item, authenticated, alertHandler, onClose, onStep, onVisit, onUpdate }) => {
  const navigate = useNavigate()
  const { id, start } = item
  const [vid, setVideo] = React.useState(item.details)
  const [brief, setBrief] = React.useState(Boolean(item.brief))
  const [context, setContext] = React.useState(item.context)
  const [tags, setTags] = React.useState(item.tags)
  const [privateView, setPrivateView] = React.useState(Boolean(vid.info?.private))
  const [linksOnly, setLinksOnly] = React.useState(Boolean(vid.info?.links_only))
  // The public config; the player waits for it, since it holds autoplay and the
  // default quality and both are taken when the player mounts.
  const [uiConfig, setUiConfig] = React.useState(null)
  const [playerVersion, setPlayerVersion] = React.useState(0)
  // What the editor knows of the video, for those who may edit it: null while it loads
  // or when they may not.
  const [editState, setEditState] = React.useState(null)
  const [canEdit, setCanEdit] = React.useState(Boolean(authenticated))
  const [revertOpen, setRevertOpen] = React.useState(false)
  const [detailsOpen, setDetailsOpen] = React.useState(false)
  const [tab, setTab] = React.useState('details')
  const [fromHere, setFromHere] = React.useState(false)
  // Where the player was when Share was pressed, while its dialog is open.
  const [sharing, setSharing] = React.useState(null)
  const [clock] = React.useState(createPlayClock)

  const shownItem = React.useRef(item)
  React.useEffect(() => {
    if (shownItem.current === item) return
    shownItem.current = item
    setVideo(item.details)
    setBrief(Boolean(item.brief))
    setContext(item.context)
    setTags(item.tags)
    setPrivateView(Boolean(item.details.info?.private))
    setLinksOnly(Boolean(item.details.info?.links_only))
  }, [item])

  const duration = vid.info?.duration
  const title = vid.info?.title
  const render = useVideoRender(id)
  const comments = useComments(id)
  const moments = useMoments(id, comments)
  const { reload: reloadMoments } = moments
  // Signed-in accounts also keep their place on the server, so collections show
  // what they have watched on any device.
  const watchReporter = useWatchReporter(id, duration, Boolean(authenticated))

  const playerRef = React.useRef(null)
  const lastSavedRef = React.useRef(0)
  const viewAdded = React.useRef(false)

  useStepKeys(!detailsOpen && sharing === null, onStep)

  React.useEffect(() => {
    let cancelled = false
    loadUiConfig()
      .catch((error) => {
        console.error('Error fetching config:', error)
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
      uiConfig && !brief
        ? getVideoSources(id, vid.info, vid.extension, {
            defaultQuality: uiConfig.default_quality,
            live: uiConfig.live_transcode,
          })
        : null,
    // By id and version, not by the video itself, whose title and tags change under a
    // playing video when its details are edited.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [id, playerVersion, uiConfig, brief],
  )

  const loadEditState = React.useCallback(() => {
    if (!authenticated) return
    EditorService.getState(id).then(
      (res) => {
        setEditState(res.data)
        setCanEdit(true)
      },
      (err) => {
        setEditState(null)
        // Anything but a refusal leaves the Edit button: the editor says what went wrong.
        setCanEdit(![401, 403, 404].includes(err.response?.status))
      },
    )
  }, [id, authenticated])
  React.useEffect(() => loadEditState(), [loadEditState])

  const loadContext = React.useCallback(
    () =>
      VideoService.getContext(id).then(
        (res) => setContext(res.data),
        () => {},
      ),
    [id],
  )

  // When a render of this video finishes, play what it made.
  const renderingId = render?.id
  const wasRendering = React.useRef(null)
  React.useEffect(() => {
    const before = wasRendering.current
    wasRendering.current = renderingId ?? null
    if (!before || renderingId) return
    VideoService.getDetails(id)
      .then((res) => {
        setVideo(res.data)
        setPlayerVersion((v) => v + 1)
      })
      .catch(() => {})
    loadEditState()
    loadContext()
    reloadMoments()
  }, [renderingId, id, loadEditState, loadContext, reloadMoments])

  const handlePrivacyChange = async () => {
    try {
      await VideoService.updatePrivacy(id, !privateView)
      onUpdate?.({ id, private: !privateView })
      alertHandler({
        type: privateView ? 'info' : 'warning',
        message: privateView ? 'Added to your public feed' : 'Removed from your public feed',
        open: true,
      })
      setPrivateView(!privateView)
      // Public again is open to anyone.
      if (privateView) setLinksOnly(false)
    } catch (err) {
      alertHandler({ type: 'error', message: 'Failed to update privacy.', open: true })
    }
  }

  const revert = async () => {
    setRevertOpen(false)
    try {
      const res = await EditorService.revert(id)
      if (res.data.render) {
        announceRender()
        refreshRenders()
      } else alertHandler({ type: 'info', message: 'This video already plays the whole original.', open: true })
    } catch (err) {
      alertHandler({
        type: 'error',
        message: err.response?.data?.message || 'The video could not be reverted.',
        open: true,
      })
    }
  }

  // What Edit changed, or null when it was cancelled. The sources are kept as they are,
  // so the player carries on where it was.
  const handleDetailsClosed = (update) => {
    setDetailsOpen(false)
    if (!update) return
    setTags(update.tags)
    setContext((c) => ({ ...c, game: update.game }))
    setVideo((v) => applyVideoUpdate(v, update))
    onUpdate?.({ id, details: update })
    // Its game's counts, and the evening it is from.
    loadContext()
  }

  const seek = (seconds) => {
    playerRef.current?.seek?.(seconds)
    playerRef.current?.play?.()
  }

  const handleTimeUpdate = (e) => {
    const currentTime = e.playedSeconds || 0
    clock.set(currentTime)

    if (!viewAdded.current && (!duration || duration < 10 || currentTime >= 10)) {
      viewAdded.current = true
      VideoService.addView(id).catch((err) => console.error(err))
    }

    const now = Date.now()
    if (now - lastSavedRef.current > 5000) {
      lastSavedRef.current = now
      saveProgress(id, currentTime, duration)
    }
    watchReporter.onTime(currentTime)
  }

  const copy = () => {
    const seconds = Math.floor(clock.get())
    // One that only opens through links its owner makes has no plain link to copy.
    if (linksOnly) setSharing(seconds)
    else copyLink(`${getPublicWatchUrl()}${id}${fromHere && seconds >= 1 ? `?t=${seconds}` : ''}`, alertHandler)
  }

  const playerMoments = React.useMemo(
    () => (moments.moments.length ? { moments: moments.moments, clock, duration } : null),
    [moments.moments, clock, duration],
  )

  const commentable = comments.state !== 'disabled'
  const session = context.session
  // Only someone who may edit it sees what the video is made of.
  const showEdit = authenticated && canEdit

  const poster = cardPictureUrl('video', id)
  const player = sources && (
    <VideoJSPlayer
      key={playerVersion}
      sources={sources}
      audio={{ videoId: id, tracks: vid.info?.audio_tracks }}
      moments={playerMoments}
      hardwareFallback={uiConfig?.hardware_decode_fallback !== false}
      poster={poster}
      autoplay={uiConfig?.autoplay || start !== undefined}
      controls={true}
      onTimeUpdate={handleTimeUpdate}
      onReady={(player) => {
        playerRef.current = player
        const el = player.el?.()
        el?.addEventListener('pause', () => watchReporter.onPause())
        el?.addEventListener('ended', () => {
          markFinished(id, el.duration || duration)
          watchReporter.onEnded(el.duration || duration)
        })
      }}
      exactStart={start !== undefined}
      startTime={start ?? getResumeTime(id, duration)}
      fill={true}
      fluid={false}
      playsinline={true}
    />
  )
  // Under the player: the picture is there before it is.
  const stage = (
    <>
      <img className="still" src={poster} alt="" decoding="sync" />
      {player}
    </>
  )

  const actions = (
    <>
      <button type="button" className="go" onClick={copy}>
        <LinkIcon />
        {linksOnly ? 'Share link' : 'Copy link'}
      </button>
      {!linksOnly && <FromHere clock={clock} on={fromHere} onToggle={() => setFromHere((on) => !on)} />}
      <span className="sp" />
      {authenticated && (
        <IconButton label={privateView ? 'Private. Make public' : 'Public. Make private'} onClick={handlePrivacyChange}>
          {privateView ? <EyeOffIcon /> : <EyeIcon />}
        </IconButton>
      )}
      <IconButton
        label={downloadLabel(vid.extension)}
        onClick={() => downloadFile(getVideoUrl(id, 'original', vid.extension), downloadName(title, vid.extension))}
      >
        <DownloadIcon />
      </IconButton>
      {showEdit && (
        <>
          <IconButton label="Cut video" onClick={() => navigate(`/edit/${id}`)}>
            <CutIcon />
          </IconButton>
          <IconButton label="Edit details" onClick={() => setDetailsOpen(true)}>
            <PenIcon />
          </IconButton>
        </>
      )}
    </>
  )

  return (
    <>
      <RevertDialog
        open={revertOpen}
        duration={editState?.source?.duration}
        onCancel={() => setRevertOpen(false)}
        onRevert={revert}
      />
      {detailsOpen && (
        <UpdateDetailsModal
          open
          close={handleDetailsClosed}
          videoId={id}
          currentTitle={title}
          currentDescription={vid.info?.description}
          currentRecordedAt={vid.recorded_at}
          currentGame={context.game}
          currentHasPassword={vid.info?.has_password}
          currentUploader={vid.uploader}
          alertHandler={alertHandler}
        />
      )}
      <ShareDialog
        open={sharing !== null}
        onClose={() => setSharing(null)}
        videoId={id}
        title={title || 'Untitled'}
        start={sharing ?? 0}
        owner={Boolean(vid.can_edit)}
        linksOnly={linksOnly}
        onAccess={(access) => {
          setLinksOnly(access.links_only)
          setPrivateView(access.private)
          onUpdate?.({ id, private: access.private })
        }}
      />
      <MediaFrame
        label={title || 'Video'}
        info={vid.info}
        id={id}
        session={session}
        onVisit={onVisit}
        stage={stage}
        panel={
          <MediaPanel
            tabs={[['details', 'Details'], ...(commentable ? [['comments', 'Comments', comments.total]] : [])]}
            tab={commentable ? tab : 'details'}
            onTab={setTab}
            onClose={onClose}
            extra={
              <IconButton
                className="ib sp"
                label="More ways to share"
                aria-haspopup="dialog"
                disabled={brief}
                onClick={() => setSharing(clock.get())}
              >
                <ShareIcon />
              </IconButton>
            }
            actions={actions}
            waiting={brief}
          >
            {tab === 'comments' && commentable ? (
              <Comments data={comments} small clock={clock} duration={duration} onSeek={seek} />
            ) : (
              <div className="scroll">
                <MediaHeading
                  title={title}
                  media={vid}
                  date={vid.recorded_at}
                  views={vid.view_count}
                  description={vid.info?.description}
                  waiting={brief}
                />
                <Reactions data={comments} signedIn={authenticated} small />
                {showEdit && render && <RenderingCard job={render} videoId={id} />}
                <MomentsSection data={moments} clock={clock} duration={duration} onSeek={seek} expected={showEdit} />
                {session && isTall(vid.info) && <SessionStrip session={session} id={id} onVisit={onVisit} />}
                {context.pending && context.game === undefined ? (
                  <Waiting height={68} borderRadius={10} />
                ) : (
                  <GameCard game={context.game} />
                )}
                <Chips tags={tags} collections={context.collections} />
                {showEdit && vid.info?.has_crop && (
                  <EditSummary
                    info={vid.info}
                    state={editState}
                    rendering={Boolean(render)}
                    onRevert={() => setRevertOpen(true)}
                  />
                )}
                {brief ? (
                  <Waiting height={44} borderRadius={10} />
                ) : (
                  <FileFacts
                    info={vid.info}
                    extension={vid.extension}
                    file={context.file}
                    state={showEdit ? editState : null}
                  />
                )}
              </div>
            )}
          </MediaPanel>
        }
      />
    </>
  )
}

export default VideoModal
