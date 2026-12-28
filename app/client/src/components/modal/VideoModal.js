import React, { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { saveProgress, getResumeTime, markFinished } from '../../common/videoProgress'
import { useWatchReporter } from '../../common/watchSync'
import { Box, Button, IconButton, Tooltip, Typography } from '@mui/material'
import TagChip from '../ui/TagChip'
import EditIcon from '@mui/icons-material/Edit'
import ContentCutIcon from '@mui/icons-material/ContentCut'
import DownloadIcon from '@mui/icons-material/Download'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import VisibilityIcon from '@mui/icons-material/Visibility'
import {
  downloadFile,
  downloadLabel,
  applyVideoUpdate,
  downloadName,
  getVideoSources,
  getVideoUrl,
  getSetting,
  getPosterUrl,
} from '../../common/utils'
import { loadUiConfig } from '../../common/uiConfig'
import { EditorService, VideoService, GameService, TagService } from '../../services'
import SnackbarAlert from '../alert/SnackbarAlert'
import VideoJSPlayer from '../player/VideoJSPlayer'
import SuggestionCard from '../cards/SuggestionCard'
import MediaModalShell, {
  GamePill,
  MediaMetaRow,
  MediaPanel,
  MediaTitle,
  ACTION_HEIGHT,
  actionBtnSx,
  aspectRatioOf,
  labelSx,
  panelButtonSx,
} from './MediaModalShell'
import UpdateDetailsModal from './UpdateDetailsModal'
import { RenderingCard, RevertDialog, VideoInfoCard } from './VideoEditCards'
import ShareButton from '../share/ShareButton'
import ShareDialog from '../share/ShareDialog'
import Comments from '../comments/Comments'
import Reactions from '../comments/Reactions'
import useComments from '../comments/useComments'
import { announceRender, refreshRenders, useVideoRender } from '../renders/rendersStore'

const APP_ORIGIN = window.location.origin

// ─── Component ────────────────────────────────────────────────────────────────

const VideoModal = ({ open, onClose, videoId, authenticated, updateCallback, onNext, onPrev, onSuggestionSelect }) => {
  const navigate = useNavigate()
  const [privateView, setPrivateView] = React.useState(false)
  const [vid, setVideo] = React.useState(null)
  const [viewAdded, setViewAdded] = React.useState(false)
  // Signed-in accounts also keep their place on the server, so collections show
  // what they have watched on any device.
  const watchReporter = useWatchReporter(vid?.video_id, vid?.info?.duration, Boolean(authenticated && open && vid))
  const [alert, setAlert] = React.useState({ open: false, type: 'info', message: '' })
  // The public config; the player waits for it, since it holds autoplay and the
  // default quality and both are taken when the player mounts.
  const [uiConfig, setUiConfig] = useState(null)
  const [selectedGame, setSelectedGame] = React.useState(null)
  const [videoTags, setVideoTags] = React.useState([])
  const [suggestions, setSuggestions] = React.useState([])
  const [playerVersion, setPlayerVersion] = React.useState(0)
  // What the editor knows of the video, for those who may edit it: null while it loads
  // or when they may not.
  const [editState, setEditState] = React.useState(null)
  const [canEdit, setCanEdit] = React.useState(false)
  const [revertOpen, setRevertOpen] = React.useState(false)
  const [detailsOpen, setDetailsOpen] = React.useState(false)
  const render = useVideoRender(videoId)
  const [tab, setTab] = React.useState('video')
  // Where the player was when Share was pressed, while its dialog is open.
  const [sharing, setSharing] = React.useState(null)
  const [linksOnly, setLinksOnly] = React.useState(false)
  const comments = useComments(videoId, Boolean(open && videoId))

  const playerRef = React.useRef()
  const lastSavedRef = useRef(0)

  useEffect(() => {
    if (!open || detailsOpen) return
    const handler = (e) => {
      if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return
      if (e.key === 'ArrowRight') onNext?.()
      if (e.key === 'ArrowLeft') onPrev?.()
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [open, detailsOpen, onNext, onPrev])

  useEffect(() => {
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
      vid && uiConfig
        ? getVideoSources(vid.video_id, vid.info, vid.extension, {
            defaultQuality: uiConfig.default_quality,
            live: uiConfig.live_transcode,
          })
        : null,
    // By id and version, not by the video itself, whose title and tags change under a
    // playing video when its details are edited.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [vid?.video_id, playerVersion, uiConfig],
  )

  const loadEditState = React.useCallback(
    (id) => {
      if (!authenticated) return Promise.resolve()
      return EditorService.getState(id).then(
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
    },
    [authenticated],
  )

  React.useEffect(() => {
    let cancelled = false
    async function fetch() {
      try {
        const details = (await VideoService.getDetails(videoId)).data
        if (cancelled) return
        setViewAdded(false)
        setVideo(details)
        setPrivateView(details.info?.private)
        setLinksOnly(Boolean(details.info?.links_only))
        const [game, tags] = await Promise.all([
          GameService.getVideoGame(videoId).then(
            (res) => res.data || null,
            () => null,
          ),
          TagService.getVideoTags(videoId).then(
            (res) => res.data || [],
            () => [],
          ),
        ])
        if (cancelled) return
        setSelectedGame(game)
        setVideoTags(tags)
      } catch (err) {
        if (!cancelled) setAlert({ type: 'error', message: 'Unable to load video details', open: true })
      }
    }
    if (videoId) {
      setSelectedGame(null)
      setVideoTags([])
      setEditState(null)
      // It was about the last video.
      setDetailsOpen(false)
      setCanEdit(Boolean(authenticated))
      fetch()
      loadEditState(videoId)
    }
    return () => {
      cancelled = true
    }
  }, [videoId, authenticated, loadEditState])

  // When a render of this video finishes, play what it made.
  const renderingId = render?.id
  const wasRendering = useRef(null)
  useEffect(() => {
    const before = wasRendering.current
    wasRendering.current = renderingId ?? null
    if (!before || renderingId || !videoId) return
    VideoService.getDetails(videoId)
      .then((res) => {
        setVideo(res.data)
        setPlayerVersion((v) => v + 1)
      })
      .catch(() => {})
    loadEditState(videoId)
  }, [renderingId, videoId, loadEditState])

  React.useEffect(() => {
    let cancelled = false

    if (!open || !videoId) {
      setSuggestions([])
      return () => {
        cancelled = true
      }
    }

    VideoService.getSuggestions(videoId)
      .then((res) => {
        if (!cancelled) setSuggestions(res.data || [])
      })
      .catch(() => {
        if (!cancelled) setSuggestions([])
      })

    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  useEffect(() => {
    if (!open) {
      // Drop the player wrapper so the unmounted <video> element it references
      // can be garbage collected along with its decoder resources.
      playerRef.current = null
      setTab('video')
      setSharing(null)
      setDetailsOpen(false)
    }
  }, [open])

  const handlePrivacyChange = async () => {
    if (authenticated) {
      try {
        await VideoService.updatePrivacy(vid.video_id, !privateView)
        updateCallback?.({ id: vid.video_id, private: !privateView })
        setAlert({
          type: privateView ? 'info' : 'warning',
          message: privateView ? 'Added to your public feed' : 'Removed from your public feed',
          open: true,
        })
        setPrivateView(!privateView)
        // Public again is open to anyone.
        if (privateView) setLinksOnly(false)
      } catch (err) {
        console.log(err)
      }
    }
  }

  const revert = async () => {
    setRevertOpen(false)
    try {
      const res = await EditorService.revert(vid.video_id)
      if (res.data.render) {
        announceRender()
        refreshRenders()
      } else setAlert({ type: 'info', message: 'This video already plays the whole original.', open: true })
    } catch (err) {
      setAlert({ type: 'error', message: err.response?.data?.message || 'The video could not be reverted.', open: true })
    }
  }

  // What Edit changed, or null when it was cancelled. The sources are kept as they are,
  // so the player carries on where it was.
  const handleDetailsClosed = (update) => {
    setDetailsOpen(false)
    if (!update) return
    setSelectedGame(update.game)
    setVideoTags(update.tags)
    setVideo((v) => applyVideoUpdate(v, update))
    updateCallback?.({ id: vid.video_id, details: update })
  }

  const seek = (seconds) => {
    playerRef.current?.currentTime?.(seconds)
    playerRef.current?.play?.()
  }

  const handleTimeUpdate = (e) => {
    const currentTime = e.playedSeconds || 0

    if (!viewAdded) {
      if (!vid.info?.duration || vid.info?.duration < 10) {
        setViewAdded(true)
        VideoService.addView(vid?.video_id || videoId).catch((err) => console.error(err))
      } else if (currentTime >= 10) {
        setViewAdded(true)
        VideoService.addView(vid?.video_id || videoId).catch((err) => console.error(err))
      }
    }

    const now = Date.now()
    if (now - lastSavedRef.current > 5000) {
      lastSavedRef.current = now
      saveProgress(vid.video_id, currentTime, vid.info?.duration)
    }
    watchReporter.onTime(currentTime)
  }

  if (!vid) return null

  // Video aspect ratio — drives the modal size via CSS min().
  const ar = aspectRatioOf(vid?.info)
  const title = vid.info?.title
  const description = vid.info?.description
  // Only someone who may edit it sees what the video is made of.
  const showInfo = authenticated && canEdit

  return (
    <>
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert({ ...alert, open })}>
        {alert.message}
      </SnackbarAlert>
      <RevertDialog
        open={revertOpen}
        duration={editState?.source?.duration}
        onCancel={() => setRevertOpen(false)}
        onRevert={revert}
      />
      {open && detailsOpen && (
        <UpdateDetailsModal
          open
          close={handleDetailsClosed}
          videoId={vid.video_id}
          currentTitle={title}
          currentDescription={description}
          currentRecordedAt={vid.recorded_at}
          currentGame={selectedGame}
          currentHasPassword={vid.info?.has_password}
          currentUploader={vid.uploader}
          alertHandler={setAlert}
        />
      )}
      <ShareDialog
        open={open && sharing !== null}
        onClose={() => setSharing(null)}
        videoId={vid.video_id}
        title={title || 'Untitled'}
        start={sharing ?? 0}
        owner={Boolean(vid.can_edit)}
        linksOnly={linksOnly}
        onAccess={(access) => {
          setLinksOnly(access.links_only)
          setPrivateView(access.private)
          updateCallback?.({ id: vid.video_id, private: access.private })
        }}
      />
      <MediaModalShell
        open={open}
        onClose={onClose}
        aspectRatio={ar}
        stageSx={{
          // Override VideoJS default 8px border-radius responsively
          '& > div': {
            borderRadius: {
              xs: '0 !important',
              md: '8px 0 0 8px !important',
            },
          },
        }}
        stage={
          sources && (
            <VideoJSPlayer
              key={`${vid.video_id}-${playerVersion}`}
              sources={sources}
              audio={{ videoId: vid.video_id, tracks: vid.info?.audio_tracks }}
              hardwareFallback={uiConfig?.hardware_decode_fallback !== false}
              poster={getPosterUrl(vid.video_id)}
              autoplay={uiConfig?.autoplay || false}
              controls={true}
              onTimeUpdate={handleTimeUpdate}
              onReady={(player) => {
                playerRef.current = player
                const el = player.el?.()
                el?.addEventListener('pause', () => watchReporter.onPause())
                el?.addEventListener('ended', () => {
                  markFinished(vid.video_id, el.duration || vid.info?.duration)
                  watchReporter.onEnded(el.duration || vid.info?.duration)
                })
              }}
              startTime={getResumeTime(vid.video_id, vid.info?.duration)}
              fill={true}
              fluid={false}
              playsinline={true}
            />
          )
        }
        panel={
          <MediaPanel
            label="Now Playing"
            tabs={
              comments.state !== 'disabled' && [
                ['video', 'Now playing'],
                ['comments', 'Comments', comments.total],
              ]
            }
            tab={tab}
            onTab={setTab}
            onClose={onClose}
            actions={
              <>
                {authenticated && (
                  <Tooltip title={privateView ? 'Make public' : 'Make private'}>
                    <IconButton
                      size="small"
                      aria-label={privateView ? 'Make public' : 'Make private'}
                      onClick={handlePrivacyChange}
                      sx={{ ...actionBtnSx, color: privateView ? '#FF6B6B' : '#FFFFFFB3' }}
                    >
                      {privateView ? <VisibilityOffIcon sx={{ fontSize: 20 }} /> : <VisibilityIcon sx={{ fontSize: 20 }} />}
                    </IconButton>
                  </Tooltip>
                )}

                <ShareButton
                  open={sharing !== null}
                  onClick={() => setSharing(playerRef.current?.currentTime?.() || 0)}
                  sx={{ height: ACTION_HEIGHT, borderRadius: '8px' }}
                />

                <Tooltip title={downloadLabel(vid.extension)}>
                  <IconButton
                    size="small"
                    aria-label="Download"
                    onClick={() =>
                      downloadFile(
                        getVideoUrl(vid.video_id, 'original', vid.extension),
                        downloadName(title, vid.extension),
                      )
                    }
                    sx={actionBtnSx}
                  >
                    <DownloadIcon sx={{ fontSize: 20 }} />
                  </IconButton>
                </Tooltip>

                {authenticated && canEdit && (
                  <>
                    <Tooltip title="Trim and edit the video">
                      <IconButton
                        size="small"
                        aria-label="Edit video"
                        onClick={() => navigate(`/edit/${vid.video_id}`)}
                        sx={actionBtnSx}
                      >
                        <ContentCutIcon sx={{ fontSize: 20 }} />
                      </IconButton>
                    </Tooltip>
                    <Button
                      size="small"
                      variant="outlined"
                      startIcon={<EditIcon sx={{ fontSize: '16px !important' }} />}
                      // Until its details are here, `vid` is still the last video.
                      disabled={vid.video_id !== videoId}
                      onClick={() => setDetailsOpen(true)}
                      sx={panelButtonSx}
                    >
                      Edit
                    </Button>
                  </>
                )}
              </>
            }
          >
            {tab === 'comments' && comments.state !== 'disabled' ? (
              <Comments data={comments} small duration={vid.info?.duration} onSeek={seek} />
            ) : (
              <>
                {/* Title */}
                <Box>
                  <MediaTitle>{title}</MediaTitle>
                  <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', mt: 0.5, gap: 2 }}>
                    <MediaMetaRow
                      viewCount={vid.view_count}
                      date={vid.recorded_at}
                      uploader={vid.uploader}
                      creditedTo={vid.credited_to}
                    />
                    <GamePill game={selectedGame} />
                    <Reactions data={comments} signedIn={authenticated} small />
                    {videoTags.length > 0 && (
                      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75, mt: 0.5 }}>
                        {videoTags.map((tag) => (
                          <TagChip key={tag.id} name={tag.name} color={tag.color} href={`${APP_ORIGIN}/tags/${tag.id}`} size="small" />
                        ))}
                      </Box>
                    )}
                  </Box>
                </Box>

                {description && (
                  <Typography sx={{ fontSize: 14, color: '#FFFFFF', lineHeight: 1.6 }}>{description}</Typography>
                )}

                {showInfo && render && <RenderingCard job={render} videoId={vid.video_id} />}

                {showInfo && (
                  <VideoInfoCard
                    info={vid.info}
                    extension={vid.extension}
                    state={editState}
                    rendering={Boolean(render)}
                    onRevert={() => setRevertOpen(true)}
                  />
                )}

                {suggestions.some((s) => s.video_id !== videoId) && getSetting('ui_config')?.show_suggestions !== false && (
                  <Box>
                    <Typography sx={labelSx}>Suggested</Typography>
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.5 }}>
                      {suggestions
                        .filter((s) => s.video_id !== videoId)
                        .map((suggestion) => (
                          <SuggestionCard key={suggestion.video_id} video={suggestion} onSelect={onSuggestionSelect} />
                        ))}
                    </Box>
                  </Box>
                )}
              </>
            )}
          </MediaPanel>
        }
      />
    </>
  )
}

export default VideoModal
