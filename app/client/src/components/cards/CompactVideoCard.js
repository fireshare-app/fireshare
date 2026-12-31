import React from 'react'
import { useNavigate } from 'react-router-dom'
import LockIcon from '@mui/icons-material/Lock'
import LinkIcon from '@mui/icons-material/Link'
import VisibilityIcon from '@mui/icons-material/Visibility'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import EditIcon from '@mui/icons-material/Edit'
import ContentCutIcon from '@mui/icons-material/ContentCut'
import DriveFileRenameOutlineIcon from '@mui/icons-material/DriveFileRenameOutline'
import UpdateDetailsModal from '../modal/UpdateDetailsModal'
import SlowMotionVideoIcon from '@mui/icons-material/SlowMotionVideo'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import FolderIcon from '@mui/icons-material/Folder'
import DownloadIcon from '@mui/icons-material/Download'
import {
  copyLink,
  downloadFile,
  downloadLabel,
  applyVideoUpdate,
  downloadName,
  getPublicWatchUrl,
  toHHMMSS,
  getVideoUrl,
  getMediaVersion,
  getSetting,
  getPosterUrl,
  getGameAssetUrl,
  mediaTitle,
  uploadErrorReason,
} from '../../common/utils'
import { deleteMedia } from '../../common/trash'
import { GameService, VideoService, ConfigService } from '../../services'
import MoveMediaModal from '../modal/MoveMediaModal'
import PasswordModal from '../modal/PasswordModal'
import MediaCard, { CardChip } from './MediaCard'
import { cardRatio, clampRatio } from './Waterfall'
import RenderBadge from '../renders/RenderBadge'
import BlockIcon from '@mui/icons-material/Block'
import _ from 'lodash'

const PURL = getPublicWatchUrl()
const POSTER_VERSION = Date.now()
const fillStyle = { position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', display: 'block' }

// What a video is called while it has no title: its file's name.
const filenameOf = (video) => mediaTitle({ path: video.path })

/** A video's card: its poster at the video's own shape, playing while it is hovered. */
const CompactVideoCard = ({
  video,
  openVideoHandler,
  alertHandler,
  authenticated,
  editMode = false,
  selected = false,
  onSelect,
  onRemoveFromView,
  // Told what was edited here, as the video modal's updateCallback is, so the list has it too.
  onUpdate,
  removeOnMove = false,
  hideUploader = false,
}) => {
  const [intVideo, setIntVideo] = React.useState(video)
  const [hover, setHover] = React.useState(false)
  const [game, setGame] = React.useState(video.game || null)
  const [privateView, setPrivateView] = React.useState(video.info?.private)
  const [title, setTitle] = React.useState(mediaTitle(video))
  const [description, setDescription] = React.useState(video.info?.description || '')
  const navigate = useNavigate()
  const [moveModalOpen, setMoveModalOpen] = React.useState(false)
  const [detailsOpen, setDetailsOpen] = React.useState(false)
  const [gameSuggestion, setGameSuggestion] = React.useState(null)
  const [suggestionLoading, setSuggestionLoading] = React.useState(false)
  const [suggestionIcon, setSuggestionIcon] = React.useState(null)
  const [imgLoaded, setImgLoaded] = React.useState(false)
  const [imgRetryKey, setImgRetryKey] = React.useState(0)
  const retryTimeoutRef = React.useRef(null)
  const retryCountRef = React.useRef(0)
  const MAX_THUMBNAIL_RETRIES = 20
  // The poster's shape, when that isn't the one the video is listed with.
  const [posterRatio, setPosterRatio] = React.useState(null)
  const [passwordModalOpen, setPasswordModalOpen] = React.useState(false)
  const [unlockedLocally, setUnlockedLocally] = React.useState(video.info?.session_unlocked || false)

  const uiConfig = getSetting('ui_config')
  const canTagGames = authenticated || uiConfig?.allow_public_game_tag

  const videoRef = React.useRef(null)

  const isLocked = !authenticated && !unlockedLocally && video.info?.has_password

  React.useEffect(() => {
    const v = videoRef.current
    if (!v) return
    if (hover && !isLocked) {
      const info = intVideo?.info || video.info || {}
      const version = getMediaVersion(info)
      v.src = info.has_480p
        ? getVideoUrl(video.video_id, '480p', video.extension, version)
        : info.has_720p
          ? getVideoUrl(video.video_id, '720p', video.extension, version)
          : info.has_1080p
            ? getVideoUrl(video.video_id, '1080p', video.extension, version)
            : getVideoUrl(video.video_id, 'original', video.extension, version)
      v.muted = true
      v.play().catch(() => {})
    } else {
      v.pause()
      v.removeAttribute('src')
      v.load()
    }
  }, [hover, video.video_id, video.extension, video.info, intVideo?.info])

  const cardRef = React.useRef(null)
  const isTouchDevice = React.useRef(
    typeof window !== 'undefined' && window.matchMedia('(hover: none) and (pointer: coarse)').matches,
  )

  React.useEffect(() => {
    if (!isTouchDevice.current) return
    const el = cardRef.current
    if (!el) return
    const debouncedPlay = _.debounce(() => setHover(true), 300)
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          debouncedPlay()
        } else {
          debouncedPlay.cancel()
          setHover(false)
        }
      },
      { rootMargin: '-30% 0px -50% 0px', threshold: 0 },
    )
    observer.observe(el)
    return () => {
      observer.disconnect()
      debouncedPlay.cancel()
    }
  }, [])

  const previousVideoRef = React.useRef()
  const previousVideo = previousVideoRef.current
  if (!_.isEqual(video, previousVideo) && !_.isEqual(video, intVideo)) {
    setIntVideo(video)
    setTitle(mediaTitle(video))
    setDescription(video.info?.description || '')
    if (video.game !== undefined) setGame(video.game || null)
    if (video.video_id !== previousVideo?.video_id) {
      setImgLoaded(false)
      setPosterRatio(null)
      setImgRetryKey(0)
      retryCountRef.current = 0
      clearTimeout(retryTimeoutRef.current)
    }
  }
  React.useEffect(() => {
    previousVideoRef.current = video
  })

  React.useEffect(() => {
    return () => clearTimeout(retryTimeoutRef.current)
  }, [])

  const handleThumbnailLoad = (e) => {
    // A video filmed on an upright phone can be stored sideways, with a note to turn it.
    // It is listed as wide, but its poster, like the video, comes out tall.
    const { naturalWidth, naturalHeight } = e.currentTarget
    const info = video.info || {}
    const known = info.width && info.height
    if (naturalWidth && naturalHeight && (!known || naturalWidth > naturalHeight !== info.width > info.height)) {
      setPosterRatio(clampRatio(naturalWidth / naturalHeight))
    }
    setImgLoaded(true)
    clearTimeout(retryTimeoutRef.current)
    retryCountRef.current = 0
  }

  const handleThumbnailError = () => {
    if (retryCountRef.current >= MAX_THUMBNAIL_RETRIES) return
    retryCountRef.current += 1
    retryTimeoutRef.current = setTimeout(() => {
      setImgRetryKey((k) => k + 1)
    }, 4000)
  }

  React.useEffect(() => {
    if (video.game) return
    GameService.getVideoGame(video.video_id)
      .then((response) => {
        if (response.data) setGame(response.data)
      })
      .catch(() => {})
  }, [video.video_id, video.game])

  const gameRef = React.useRef(game)
  React.useEffect(() => {
    gameRef.current = game
  }, [game])
  React.useEffect(() => {
    const handler = (e) => {
      const { steamgriddbId, bust } = e.detail
      if (gameRef.current?.steamgriddb_id === steamgriddbId) {
        setGame((prev) => (prev ? { ...prev, icon_url: getGameAssetUrl(steamgriddbId, 'icon_1', bust) } : prev))
      }
    }
    window.addEventListener('gameAssetsUpdated', handler)
    return () => window.removeEventListener('gameAssetsUpdated', handler)
  }, [video.video_id])

  const suggestionFetchedRef = React.useRef(false)
  React.useEffect(() => {
    const el = cardRef.current
    if (!el) return
    if (suggestionFetchedRef.current) return

    const fetchSuggestion = () => {
      if (suggestionFetchedRef.current) return
      suggestionFetchedRef.current = true
      VideoService.getGameSuggestion(video.video_id)
        .then((response) => {
          if (response.data) {
            setGameSuggestion(response.data)
            if (response.data.steamgriddb_id) {
              GameService.getGameAssets(response.data.steamgriddb_id)
                .then((assets) => {
                  if (assets.data?.icon_url) setSuggestionIcon(assets.data.icon_url)
                })
                .catch(() => {})
            }
          }
        })
        .catch(() => {})
    }

    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          observer.disconnect()
          fetchSuggestion()
        }
      },
      { rootMargin: '200px' },
    )
    observer.observe(el)
    return () => observer.disconnect()
  }, [video.video_id])

  const handleSuggestionAccept = async () => {
    setSuggestionLoading(true)
    try {
      let gameId = gameSuggestion.game_id
      if (!gameId && gameSuggestion.steamgriddb_id) {
        const createdGame = (
          await GameService.addSteamGridGame(gameSuggestion.steamgriddb_id, gameSuggestion.game_name)
        ).data
        gameId = createdGame.id
      }
      await GameService.linkVideoToGame(video.video_id, gameId)
      await VideoService.rejectGameSuggestion(video.video_id)
      const gameResponse = await GameService.getVideoGame(video.video_id)
      if (gameResponse.data) setGame(gameResponse.data)
      setGameSuggestion(null)
    } catch (err) {
      console.error('Failed to accept game suggestion:', err)
      setSuggestionLoading(false)
      alertHandler?.({
        type: 'error',
        message: uploadErrorReason(err) || `Couldn't add ${gameSuggestion.game_name}. Try again in a moment.`,
        open: true,
      })
    }
  }

  const handleSuggestionReject = async () => {
    setSuggestionLoading(true)
    try {
      await VideoService.rejectGameSuggestion(video.video_id)
      setGameSuggestion(null)
    } catch (err) {
      console.error('Failed to reject game suggestion:', err)
      setSuggestionLoading(false)
    }
  }

  // Never suggest this game again, for any video, and drop this one's suggestion.
  const handleSuggestionIgnore = async () => {
    setSuggestionLoading(true)
    try {
      await GameService.ignoreSuggestedGame(gameSuggestion.game_name)
      await VideoService.rejectGameSuggestion(video.video_id)
      setGameSuggestion(null)
      alertHandler?.({
        type: 'info',
        message: `${gameSuggestion.game_name} won't be suggested again. Settings → Integrations lists the games left out.`,
        open: true,
      })
    } catch (err) {
      setSuggestionLoading(false)
      alertHandler?.({
        type: 'error',
        message:
          err.response?.status === 403
            ? 'Only someone who can manage games can stop a game being suggested.'
            : uploadErrorReason(err) || `Couldn't stop suggesting ${gameSuggestion.game_name}.`,
        open: true,
      })
    }
  }

  const debouncedMouseEnter = React.useRef(
    _.debounce(() => {
      setHover(true)
    }, 750),
  ).current

  const handleMouseLeave = () => {
    debouncedMouseEnter.cancel()
    setHover(false)
  }

  const handlePrivacyChange = async (e) => {
    e?.stopPropagation()
    try {
      await VideoService.updatePrivacy(video.video_id, !privateView)
      alertHandler?.({
        type: privateView ? 'info' : 'warning',
        message: privateView ? 'Added to your public feed' : 'Removed from your public feed',
        open: true,
      })
      setPrivateView(!privateView)
    } catch (err) {
      console.log(err)
    }
  }

  const refreshVideoDetails = async () => {
    try {
      const refreshed = (await VideoService.getDetails(video.video_id)).data
      setIntVideo(refreshed)
      setPrivateView(refreshed.info?.private)
      setTitle(mediaTitle(refreshed))
      setDescription(refreshed.info?.description || '')
    } catch (_) {}
  }

  const handleTranscode = async () => {
    try {
      const response = await ConfigService.startTranscodingVideo(video.video_id)
      const status = response?.data?.status
      alertHandler?.({
        type: 'info',
        message: status === 'queued' ? 'Transcode queued.' : 'Transcode started.',
        open: true,
      })
      refreshVideoDetails()
      setTimeout(refreshVideoDetails, 1000)
    } catch (err) {
      alertHandler?.({
        type: 'error',
        message: err.response?.data?.includes('not enabled')
          ? 'Transcoding is disabled. Add ENABLE_TRANSCODING=true to your Docker environment variables.'
          : 'Failed to start transcoding.',
        open: true,
      })
    }
  }

  // What Edit details changed, or null when it was cancelled.
  const handleDetailsClosed = (update) => {
    setDetailsOpen(false)
    if (!update) return
    setTitle(update.title)
    setDescription(update.description)
    setGame(update.game)
    setIntVideo((v) => applyVideoUpdate(v, update))
    onUpdate?.({ id: video.video_id, details: update })
  }

  const handleRename = async (name) => {
    const trimmed = name.trim() || filenameOf(video)
    if (trimmed === title) return
    setTitle(trimmed)
    try {
      await VideoService.updateTitle(video.video_id, trimmed)
      onUpdate?.({ id: video.video_id, title: trimmed })
    } catch (err) {
      console.error('Failed to save title:', err)
      setTitle(title)
    }
  }

  const shareUrl = `${PURL}${video.video_id}`
  const copy = () => copyLink(shareUrl, alertHandler)
  const suggesting = Boolean(canTagGames && gameSuggestion && !game)

  const menuItems = [
    { label: 'Edit details', Icon: EditIcon, requiresAuth: true, onClick: () => setDetailsOpen(true) },
    { label: 'Rename', Icon: DriveFileRenameOutlineIcon, requiresAuth: true, rename: true },
    {
      label: 'Edit video',
      Icon: ContentCutIcon,
      requiresAuth: true,
      onClick: () => navigate(`/edit/${video.video_id}`),
    },
    {
      label: 'Transcode',
      Icon: SlowMotionVideoIcon,
      requiresAuth: true,
      hidden: !getSetting('ui_config')?.transcoding_enabled,
      onClick: handleTranscode,
    },
    { label: 'Copy Link', Icon: LinkIcon, onClick: copy },
    { label: 'Move...', Icon: FolderIcon, requiresAuth: true, onClick: () => setMoveModalOpen(true) },
    {
      label: privateView ? 'Make public' : 'Make private',
      Icon: privateView ? VisibilityIcon : VisibilityOffIcon,
      requiresAuth: true,
      onClick: handlePrivacyChange,
    },
    {
      label: downloadLabel(video.extension),
      Icon: DownloadIcon,
      // A password-protected video downloads only once it is unlocked.
      hidden: isLocked,
      onClick: () =>
        downloadFile(getVideoUrl(video.video_id, 'original', video.extension), downloadName(title, video.extension)),
    },
    {
      label: `Never suggest ${gameSuggestion?.game_name}`,
      Icon: BlockIcon,
      requiresAuth: true,
      hidden: !suggesting || suggestionLoading,
      onClick: handleSuggestionIgnore,
    },
    {
      label: 'Move to trash',
      Icon: DeleteOutlineIcon,
      danger: true,
      requiresAuth: true,
      onClick: async () => {
        const gone = await deleteMedia([{ type: 'video', id: video.video_id, title, chatOnly: video.info?.chat_only }])
        if (gone.length > 0) onRemoveFromView?.(video.video_id)
      },
    },
  ]

  return (
    <>
      <PasswordModal
        open={passwordModalOpen}
        onClose={() => setPasswordModalOpen(false)}
        videoId={video.video_id}
        onUnlocked={() => {
          setUnlockedLocally(true)
          setPasswordModalOpen(false)
          openVideoHandler(video.video_id)
        }}
      />
      {detailsOpen && (
        <UpdateDetailsModal
          open
          close={handleDetailsClosed}
          videoId={video.video_id}
          currentTitle={title}
          currentDescription={description}
          currentRecordedAt={intVideo.recorded_at}
          currentGame={game}
          currentHasPassword={intVideo.info?.has_password}
          currentUploader={intVideo.uploader}
          alertHandler={alertHandler}
        />
      )}
      <MoveMediaModal
        open={moveModalOpen}
        mediaType="video"
        onClose={(result, newFolder) => {
          setMoveModalOpen(false)
          if (result === 'move') {
            if (removeOnMove) {
              onRemoveFromView?.(video.video_id)
            } else {
              const filename = intVideo.path.split('/').pop()
              setIntVideo((v) => ({ ...v, path: `${newFolder}/${filename}` }))
            }
          }
        }}
        media={intVideo}
        alertHandler={alertHandler}
      />

      <MediaCard
        cardRef={cardRef}
        title={title}
        ratio={posterRatio || cardRatio(video.info)}
        loaded={imgLoaded}
        game={game}
        suggestion={
          suggesting && {
            name: gameSuggestion.game_name,
            iconUrl: suggestionIcon,
            busy: suggestionLoading,
            onAccept: handleSuggestionAccept,
            onReject: handleSuggestionReject,
          }
        }
        viewCount={video.view_count || 0}
        date={intVideo.recorded_at}
        uploader={hideUploader ? null : intVideo.uploader}
        privateView={privateView}
        authenticated={authenticated}
        chips={
          <>
            {video.info?.has_password && <CardChip Icon={LockIcon}>Password</CardChip>}
            <CardChip>{toHHMMSS(video.info?.duration)}</CardChip>
          </>
        }
        // While an edit of it renders
        badge={<RenderBadge videoId={video.video_id} />}
        onOpen={() => (isLocked ? setPasswordModalOpen(true) : openVideoHandler(video.video_id))}
        shareUrl={shareUrl}
        onCopy={copy}
        onTogglePrivacy={handlePrivacyChange}
        onEdit={() => setDetailsOpen(true)}
        onRename={handleRename}
        menuItems={menuItems}
        editMode={editMode}
        selected={selected}
        onSelect={onSelect && ((shiftKey) => onSelect(video.video_id, shiftKey))}
        onMouseEnter={debouncedMouseEnter}
        onMouseLeave={handleMouseLeave}
      >
        <img
          src={getPosterUrl(video.video_id, imgRetryKey > 0 ? `${POSTER_VERSION}-${imgRetryKey}` : POSTER_VERSION)}
          alt=""
          onLoad={handleThumbnailLoad}
          onError={handleThumbnailError}
          style={{ ...fillStyle, opacity: imgLoaded ? 1 : 0, transition: 'opacity 0.8s ease' }}
        />
        <video
          ref={videoRef}
          style={{
            ...fillStyle,
            opacity: hover ? 1 : 0,
            transition: hover ? 'opacity 1.5s ease-in' : 'none',
            pointerEvents: 'none',
          }}
          playsInline
          disablePictureInPicture
        />
      </MediaCard>
    </>
  )
}

export default CompactVideoCard
