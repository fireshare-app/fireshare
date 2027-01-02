import React from 'react'
import { useParams, Link as RouterLink } from 'react-router-dom'
import {
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  Stack,
  Switch,
  Tab,
  Tabs,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material'
import ShareIcon from '@mui/icons-material/Share'
import EditIcon from '@mui/icons-material/Edit'
import PhotoCameraIcon from '@mui/icons-material/PhotoCamera'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import VideoLibraryIcon from '@mui/icons-material/VideoLibrary'
import PhotoLibraryIcon from '@mui/icons-material/PhotoLibrary'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import PersonOffIcon from '@mui/icons-material/PersonOff'
import SportsEsportsIcon from '@mui/icons-material/SportsEsports'
import SensorsIcon from '@mui/icons-material/Sensors'
import FileUploadOutlinedIcon from '@mui/icons-material/FileUploadOutlined'
import { CopyToClipboard } from 'react-copy-to-clipboard'

import { LiveStreamService, UserService } from '../services'
import PastStreams from '../components/live/PastStreams'
import { CARD_WIDTH } from '../components/cards/Waterfall'
import VideoCards from '../components/cards/VideoCards'
import ImageCards from '../components/cards/ImageCards'
import SnackbarAlert from '../components/alert/SnackbarAlert'
import EmptyState from '../components/ui/EmptyState'
import NotFound from './NotFound'
import { useUploadPicker } from '../components/ui/LibraryEmptyState'
import MediaViewer from '../components/modal/MediaViewer'
import UserAvatar, { gradientFor } from '../components/user/UserAvatar'
import { BIO_MAX, DISPLAY_NAME_MAX, displayNameError } from '../common/constants'
import { dialogTitleSx, inputSx, helperTextSx } from '../common/modalStyles'
import { applyImageUpdate, uploadsAllowed, useMobileFullScreenDialog } from '../common/utils'
import { useRestoredTick } from '../common/trash'
import useStep, { imageIdOf } from '../common/useStep'

/** Short "how long ago" label for the profile subtext. */
const relativeTime = (iso) => {
  const then = new Date(iso)
  if (Number.isNaN(then.getTime())) return null
  const seconds = Math.max(0, Math.round((Date.now() - then.getTime()) / 1000))
  const units = [
    ['year', 31536000],
    ['month', 2592000],
    ['week', 604800],
    ['day', 86400],
    ['hour', 3600],
    ['minute', 60],
  ]
  for (const [unit, size] of units) {
    const n = Math.floor(seconds / size)
    if (n >= 1) return `${n} ${unit}${n === 1 ? '' : 's'} ago`
  }
  return 'just now'
}

const BANNER_W = 1920
const BANNER_H = 620

const StatBlock = ({ value, label, tone }) => (
  <Box>
    <Typography
      sx={{
        fontFamily: 'monospace',
        fontSize: 21,
        fontWeight: 700,
        lineHeight: 1.2,
        fontVariantNumeric: 'tabular-nums',
        color: tone || 'rgb(var(--fs-text))',
      }}
    >
      {value}
    </Typography>
    <Typography
      sx={{
        fontSize: 10.5,
        fontWeight: 700,
        letterSpacing: '0.09em',
        textTransform: 'uppercase',
        color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))',
      }}
    >
      {label}
    </Typography>
  </Box>
)

const Profile = ({ authenticated, can }) => {
  const { username } = useParams()
  const mobileFullScreen = useMobileFullScreenDialog()
  const openPicker = useUploadPicker()
  const canUpload = uploadsAllowed(Boolean(authenticated && typeof can === 'function' && can('upload')))

  const [profile, setProfile] = React.useState(null)
  const [loading, setLoading] = React.useState(true)
  const [notFound, setNotFound] = React.useState(false)
  const [tab, setTab] = React.useState(0)
  const [videos, setVideos] = React.useState(null)
  const [images, setImages] = React.useState(null)
  // The streams this account saved from its live room, when the visitor may see that
  // room: the server applies the room's own access (a private room's stay hidden).
  const [streams, setStreams] = React.useState(null)
  const [games, setGames] = React.useState(null)
  // logo_url is always populated when a game has a steamgriddb id, even if the
  // asset was never downloaded. Track failures so the card can fall back to the
  // game's name instead of rendering an unlabelled tile.
  const [brokenLogos, setBrokenLogos] = React.useState(() => new Set())
  const [alert, setAlert] = React.useState({ open: false })
  // ImageCards has no modal of its own (unlike VideoCards), so the viewer is
  // owned here, the same way ImageFeed owns it.
  const [modalImage, setModalImage] = React.useState(null)
  const [modalImageEdit, setModalImageEdit] = React.useState(false)
  // Game art is served from the SteamGridDB asset cache, which may not have been
  // downloaded (no API key, or a game with no art). Track load failure so the
  // gradient underneath stays visible instead of showing a broken image.
  const [bannerBroken, setBannerBroken] = React.useState(false)

  const [editOpen, setEditOpen] = React.useState(false)
  const [displayNameDraft, setDisplayNameDraft] = React.useState('')
  const [bioDraft, setBioDraft] = React.useState('')
  const [publicDraft, setPublicDraft] = React.useState(true)
  const [saving, setSaving] = React.useState(false)
  const [uploading, setUploading] = React.useState(false)
  const fileInputRef = React.useRef(null)
  const bannerInputRef = React.useRef(null)

  const load = React.useCallback(async () => {
    setLoading(true)
    setNotFound(false)
    try {
      const { data } = await UserService.getProfile(username)
      setProfile(data)
    } catch (err) {
      if (err.response?.status === 404) setNotFound(true)
      else setAlert({ open: true, type: 'error', message: 'Could not load this profile.' })
    }
    setLoading(false)
  }, [username])

  React.useEffect(() => {
    load()
  }, [load])

  React.useEffect(() => {
    setBannerBroken(false)
  }, [username])

  // Streams are fetched with the profile: whether there are any decides the tab.
  React.useEffect(() => {
    if (!profile) return undefined
    let gone = false
    setStreams(null)
    LiveStreamService.listVods(username)
      .then((res) => !gone && setStreams(res.data))
      .catch(() => !gone && setStreams({ vods: [], processing: 0 }))
    return () => {
      gone = true
    }
  }, [profile?.username, username])
  const hasStreams = Boolean(streams?.vods?.length || streams?.processing)
  // Another profile with no streams can't stay on the Streams tab.
  React.useEffect(() => {
    if (streams && !hasStreams && tab === 3) setTab(0)
  }, [streams, hasStreams, tab])

  // Media is fetched per tab, on first visit only.
  React.useEffect(() => {
    if (!profile) return
    if (tab === 0 && videos === null) {
      UserService.getProfileVideos(username)
        .then((res) => setVideos(res.data.videos || []))
        .catch(() => setVideos([]))
    }
    if (tab === 1 && images === null) {
      UserService.getProfileImages(username)
        .then((res) => setImages(res.data.images || []))
        .catch(() => setImages([]))
    }
    if (tab === 2 && games === null) {
      UserService.getProfileGames(username)
        .then((res) => setGames(res.data || []))
        .catch(() => setGames([]))
    }
  }, [tab, profile, username, videos, images, games])

  // Something of theirs came back from the trash.
  const restoredTick = useRestoredTick()
  React.useEffect(() => {
    if (restoredTick === 0) return
    setVideos(null)
    setImages(null)
  }, [restoredTick])

  const handleImageOpen = React.useCallback((image, options) => {
    setModalImage(image)
    setModalImageEdit(Boolean(options?.edit))
  }, [])

  const imageAt = useStep(images, imageIdOf, modalImage?.image_id)
  const stepImage = (by) => setModalImage(imageAt(by) || modalImage)

  const handleImageUpdate = (id, change) => {
    setImages((prev) => (prev || []).map((img) => (img.image_id === id ? applyImageUpdate(img, change) : img)))
  }

  const openEdit = () => {
    setDisplayNameDraft(profile.display_name || '')
    setBioDraft(profile.bio || '')
    setPublicDraft(profile.profile_public !== false)
    setEditOpen(true)
  }

  const saveProfile = async () => {
    setSaving(true)
    try {
      await UserService.updateProfile({
        display_name: displayNameDraft,
        bio: bioDraft,
        profile_public: publicDraft,
      })
      setEditOpen(false)
      setAlert({ open: true, type: 'success', message: 'Profile updated.' })
      await load()
    } catch (err) {
      setAlert({
        open: true,
        type: 'error',
        message: err.response?.data?.error || 'Could not save your profile.',
      })
    }
    setSaving(false)
  }

  const handleAvatarPicked = async (event) => {
    const file = event.target.files?.[0]
    // Reset immediately so picking the same file twice still fires a change event.
    event.target.value = ''
    if (!file) return

    setUploading(true)
    try {
      await UserService.uploadAvatar(file)
      setAlert({ open: true, type: 'success', message: 'Profile picture updated.' })
      await load()
    } catch (err) {
      setAlert({
        open: true,
        type: 'error',
        message: err.response?.data?.error || 'Could not upload that image.',
      })
    }
    setUploading(false)
  }

  const handleBannerPicked = async (event) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return

    setUploading(true)
    try {
      await UserService.uploadBanner(file)
      setBannerBroken(false)
      setAlert({ open: true, type: 'success', message: 'Banner updated.' })
      await load()
    } catch (err) {
      setAlert({
        open: true,
        type: 'error',
        message: err.response?.data?.error || 'Could not upload that image.',
      })
    }
    setUploading(false)
  }

  const removeBanner = async () => {
    setUploading(true)
    try {
      await UserService.deleteBanner()
      setBannerBroken(false)
      setAlert({ open: true, type: 'info', message: 'Banner removed.' })
      await load()
    } catch (err) {
      setAlert({ open: true, type: 'error', message: 'Could not remove your banner.' })
    }
    setUploading(false)
  }

  const removeAvatar = async () => {
    setUploading(true)
    try {
      await UserService.deleteAvatar()
      setAlert({ open: true, type: 'info', message: 'Profile picture removed.' })
      await load()
    } catch (err) {
      setAlert({ open: true, type: 'error', message: 'Could not remove your picture.' })
    }
    setUploading(false)
  }

  if (loading) {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', py: 10 }}>
        <CircularProgress />
      </Box>
    )
  }

  if (notFound || !profile) {
    return (
      <NotFound
        icon={PersonOffIcon}
        title="Profile not available"
        body="This user doesn’t exist, or their profile isn’t shared."
      />
    )
  }

  const { stats } = profile
  const isSelf = profile.is_self
  const [gFrom, gTo] = gradientFor(profile.username)
  const shareUrl = `${window.location.origin}/u/${profile.username}`
  const hasNoAvatar = !profile.has_avatar
  const bannerGame = profile.banner_game
  // Precedence: an uploaded banner, then the most-uploaded game's art, then the
  // generated gradient underneath.
  const bannerArt = bannerBroken ? null : profile.banner_url || bannerGame?.banner_url || bannerGame?.hero_url || null
  const displayNameProblem = displayNameError(displayNameDraft, profile.display_name || '')
  const bannerIsGameArt = !profile.banner_url && Boolean(bannerArt)
  const lastUpload = profile.last_upload_at ? relativeTime(profile.last_upload_at) : null

  return (
    <Box sx={{ pb: 5 }}>
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert({ ...alert, open })}>
        {alert.message}
      </SnackbarAlert>

      <MediaViewer
        image={modalImage}
        startInEditMode={modalImageEdit}
        authenticated={authenticated}
        onClose={() => setModalImage(null)}
        onStep={stepImage}
        onImageUpdate={handleImageUpdate}
      />

      <input
        ref={fileInputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp,image/gif,image/apng"
        onChange={handleAvatarPicked}
        style={{ display: 'none' }}
      />
      <input
        ref={bannerInputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp,image/gif"
        onChange={handleBannerPicked}
        style={{ display: 'none' }}
      />

      {/* Banner: the most-uploaded game's art where it exists, over a per-user
          gradient that doubles as the fallback. */}
      <Box sx={{ position: 'relative', height: 200, overflow: 'hidden' }}>
        <Box
          sx={{
            position: 'absolute',
            inset: 0,
            opacity: 0.7,
            background: `
              radial-gradient(120% 150% at 12% 0%, ${gFrom}CC 0%, transparent 55%),
              radial-gradient(90% 130% at 82% 20%, ${gTo}99 0%, transparent 60%),
              linear-gradient(105deg, rgb(var(--fs-card)) 0%, rgb(var(--fs-raised-hover)) 45%, rgb(var(--fs-outline)) 70%, rgb(var(--fs-card)) 100%)
            `,
          }}
        />
        {bannerArt && (
          <Box
            component="img"
            src={bannerArt}
            alt=""
            onError={() => setBannerBroken(true)}
            sx={{
              position: 'absolute',
              inset: 0,
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              objectPosition: 'center',
              // Matches the treatment GameVideosHeader gives the same artwork.
              opacity: 0.7,
              pointerEvents: 'none',
            }}
          />
        )}
        <Box
          sx={{
            position: 'absolute',
            inset: 0,
            background: 'linear-gradient(to bottom, rgb(var(--fs-page) / 0.15) 0%, rgb(var(--fs-page) / 0.6) 55%, rgb(var(--fs-page)) 100%)',
          }}
        />
        {bannerIsGameArt && (
          <Box
            component={RouterLink}
            to={`/games/${bannerGame.steamgriddb_id}`}
            sx={{
              position: 'absolute',
              left: 24,
              top: 20,
              display: 'inline-flex',
              alignItems: 'center',
              gap: 0.75,
              fontSize: 11,
              fontWeight: 700,
              letterSpacing: '0.07em',
              textTransform: 'uppercase',
              color: 'rgb(var(--fs-text) / max(0.62, var(--fs-least, 0)))',
              textDecoration: 'none',
              '&:hover': { color: 'rgb(var(--fs-text))' },
            }}
          >
            <SportsEsportsIcon sx={{ fontSize: 13 }} />
            {bannerGame.name}
          </Box>
        )}
        {/* The theme gives every size="small" Button a -8px left margin, which
            would cancel this row's gap exactly. Reset it so the gap applies. */}
        <Box
          sx={{
            position: 'absolute',
            top: 16,
            right: 20,
            display: 'flex',
            gap: 1,
            '& .MuiButton-root': { ml: 0 },
          }}
        >
          <CopyToClipboard text={shareUrl}>
            <Button
              size="small"
              startIcon={<ShareIcon />}
              onClick={() => setAlert({ open: true, type: 'info', message: 'Profile link copied' })}
              sx={{
                bgcolor: 'rgb(var(--fs-card) / 0.78)',
                border: '1px solid rgb(var(--fs-outline))',
                color: 'rgb(var(--fs-text))',
                backdropFilter: 'blur(6px)',
                '&:hover': { bgcolor: 'rgb(var(--fs-raised))' },
              }}
            >
              Share profile
            </Button>
          </CopyToClipboard>
          {profile.can_edit && (
            <Button
              size="small"
              startIcon={<EditIcon />}
              onClick={openEdit}
              sx={{
                background: 'linear-gradient(90deg, #BC00E6, #FF3729)',
                color: '#fff',
                '&:hover': { background: 'linear-gradient(90deg, #CC10F6, #FF4739)' },
              }}
            >
              Edit profile
            </Button>
          )}
        </Box>
      </Box>

      {/* Identity */}
      <Box
        sx={{
          display: 'flex',
          alignItems: { xs: 'flex-start', sm: 'flex-end' },
          flexDirection: { xs: 'column', sm: 'row' },
          gap: { xs: 1.5, sm: 2.5 },
          px: 3,
          mt: '-52px',
          position: 'relative',
        }}
      >
        <Box sx={{ position: 'relative', flexShrink: 0 }}>
          <UserAvatar
            user={profile}
            size={104}
            play
            radius="20px"
            sx={{ border: '3px solid rgb(var(--fs-page))', boxShadow: '0 8px 28px rgba(0,0,0,0.45)' }}
          />
          {isSelf && (
            <Tooltip title={hasNoAvatar ? 'Add a profile picture' : 'Change profile picture'}>
              <IconButton
                onClick={() => fileInputRef.current?.click()}
                disabled={uploading}
                sx={{
                  position: 'absolute',
                  bottom: -4,
                  right: -4,
                  width: 34,
                  height: 34,
                  bgcolor: 'rgb(var(--fs-raised))',
                  border: '2px solid rgb(var(--fs-page))',
                  color: 'rgb(var(--fs-link))',
                  '&:hover': { bgcolor: 'rgb(var(--fs-raised-hover))' },
                }}
              >
                {uploading ? <CircularProgress size={16} /> : <PhotoCameraIcon sx={{ fontSize: 17 }} />}
              </IconButton>
            </Tooltip>
          )}
        </Box>

        <Box sx={{ minWidth: 0, pb: 0.5 }}>
          <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1.25, flexWrap: 'wrap' }}>
            <Typography sx={{ fontSize: 27, fontWeight: 800, letterSpacing: '-0.02em', textWrap: 'balance' }}>
              {profile.name}
            </Typography>
            <Typography sx={{ fontFamily: 'monospace', fontSize: 14, color: 'rgb(var(--fs-link))' }}>
              @{profile.username}
            </Typography>
            {profile.profile_public === false && (
              <Chip
                size="small"
                icon={<VisibilityOffIcon sx={{ fontSize: 14 }} />}
                label="Not shared"
                sx={{
                  height: 22,
                  fontSize: 10,
                  fontWeight: 800,
                  letterSpacing: '0.06em',
                  textTransform: 'uppercase',
                  bgcolor: 'rgb(var(--fs-raised))',
                  border: '1px solid rgb(var(--fs-outline))',
                  color: 'rgb(var(--fs-muted))',
                }}
              />
            )}
          </Box>
          {profile.bio && (
            <Typography sx={{ mt: 0.9, color: 'rgb(var(--fs-muted))', fontSize: 13.5, maxWidth: '62ch' }}>{profile.bio}</Typography>
          )}
          {(profile.created_at || lastUpload) && (
            <Typography sx={{ mt: 0.75, fontSize: 12, color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' }}>
              {profile.created_at && (
                <>
                  Joined{' '}
                  {new Date(profile.created_at).toLocaleDateString('en-US', {
                    month: 'long',
                    year: 'numeric',
                  })}
                </>
              )}
              {profile.created_at && lastUpload && ' · '}
              {lastUpload && `Last upload ${lastUpload}`}
            </Typography>
          )}
        </Box>
      </Box>

      {/* First-run prompt: only for your own avatar-less profile. */}
      {isSelf && hasNoAvatar && (
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: 1.5,
            mx: 3,
            mt: 2.5,
            p: '11px 14px',
            border: '1px solid rgb(var(--fs-outline))',
            borderLeft: '3px solid rgb(var(--fs-accent))',
            borderRadius: '8px',
            background: 'rgb(var(--fs-raised) / 0.5)',
            flexWrap: 'wrap',
          }}
        >
          <Typography sx={{ fontSize: 13, color: 'rgb(var(--fs-muted))', flex: 1, minWidth: 200 }}>
            <b style={{ color: 'rgb(var(--fs-text))', fontWeight: 600 }}>Add a profile picture.</b> Right now your uploads show a
            lettered placeholder next to them.
          </Typography>
          <Button
            size="small"
            variant="outlined"
            startIcon={<PhotoCameraIcon />}
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading}
            // Cancels the theme's -8px on small buttons, which would otherwise
            // eat most of this row's gap.
            sx={{ ml: 0 }}
          >
            Choose image
          </Button>
        </Box>
      )}

      {/* Stats */}
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 3.25, px: 3, pt: 2.75 }}>
        <StatBlock value={stats.videos} label="Videos" />
        <StatBlock value={stats.images} label="Images" />
        <StatBlock value={stats.total_views.toLocaleString()} label="Total views" />
        <StatBlock value={stats.games} label="Games" />
        {profile.showing_private && stats.private_videos + stats.private_images > 0 && (
          <StatBlock value={stats.private_videos + stats.private_images} label="Private" tone="var(--fs-bad, #FF6B6B)" />
        )}
      </Box>

      {/* Tabs */}
      <Box sx={{ px: 3, mt: 2.5, borderBottom: '1px solid rgb(var(--fs-line) / 0.08)' }}>
        <Tabs
          value={tab}
          onChange={(_, v) => setTab(v)}
          // Four tabs outgrow a phone: they scroll sideways rather than clip.
          variant="scrollable"
          scrollButtons={false}
          sx={{
            minHeight: 0,
            '& .MuiTab-root': { textTransform: 'none', fontWeight: 600, minHeight: 44, px: 0, mr: 3.25 },
          }}
        >
          <Tab
            icon={<VideoLibraryIcon sx={{ fontSize: 17 }} />}
            iconPosition="start"
            label={`Videos (${stats.videos})`}
          />
          <Tab
            icon={<PhotoLibraryIcon sx={{ fontSize: 17 }} />}
            iconPosition="start"
            label={`Images (${stats.images})`}
          />
          <Tab
            icon={<SportsEsportsIcon sx={{ fontSize: 17 }} />}
            iconPosition="start"
            label={`Games (${stats.games})`}
          />
          {hasStreams && (
            <Tab
              icon={<SensorsIcon sx={{ fontSize: 17 }} />}
              iconPosition="start"
              label={`Streams (${streams.vods.length})`}
            />
          )}
        </Tabs>
      </Box>

      {/* Media — the existing feed components, filtered to this uploader. */}
      <Box sx={{ px: 3, pt: 2 }}>
        {tab === 0 &&
          (videos === null ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}>
              <CircularProgress />
            </Box>
          ) : (
            <VideoCards
              videos={videos}
              authenticated={authenticated}
              size={CARD_WIDTH}
              hideUploader
              emptyState={
                <EmptyState
                  icon={VideoLibraryIcon}
                  title="No videos yet"
                  description={
                    isSelf
                      ? 'Videos you upload show up on your profile.'
                      : `@${profile.username} hasn’t shared any videos yet.`
                  }
                  primaryAction={
                    isSelf &&
                    canUpload && {
                      label: 'Upload videos',
                      icon: FileUploadOutlinedIcon,
                      onClick: () => openPicker('video'),
                    }
                  }
                />
              }
            />
          ))}
        {tab === 1 &&
          (images === null ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}>
              <CircularProgress />
            </Box>
          ) : (
            <ImageCards
              images={images}
              authenticated={authenticated}
              feedView={!authenticated}
              size={CARD_WIDTH}
              onImageOpen={handleImageOpen}
              hideUploader
              emptyState={
                <EmptyState
                  icon={PhotoLibraryIcon}
                  title="No images yet"
                  description={
                    isSelf
                      ? 'Images you upload show up on your profile.'
                      : `@${profile.username} hasn’t shared any images yet.`
                  }
                  primaryAction={
                    isSelf &&
                    canUpload && {
                      label: 'Upload images',
                      icon: FileUploadOutlinedIcon,
                      onClick: () => openPicker('image'),
                    }
                  }
                />
              }
            />
          ))}
        {tab === 3 && hasStreams && (
          <PastStreams
            bare
            vods={streams.vods}
            processing={streams.processing}
            onChange={(update) => setStreams((st) => ({ ...st, vods: update(st.vods) }))}
          />
        )}
        {tab === 2 &&
          (games === null ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}>
              <CircularProgress />
            </Box>
          ) : games.length === 0 ? (
            <EmptyState
              icon={SportsEsportsIcon}
              title="No games yet"
              description={
                isSelf
                  ? 'Tag an upload with a game and it shows up here.'
                  : `Games show up here once @${profile.username} tags an upload with one.`
              }
            />
          ) : (
            <Box
              sx={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 300px), 1fr))',
                gap: 2,
              }}
            >
              {games.map((game) => (
                <Box
                  key={game.id}
                  component={RouterLink}
                  to={`/games/${game.steamgriddb_id}`}
                  sx={{
                    position: 'relative',
                    height: 170,
                    borderRadius: 2,
                    overflow: 'hidden',
                    display: 'block',
                    textDecoration: 'none',
                    bgcolor: '#00000066',
                    transition: 'transform 0.2s ease, box-shadow 0.2s ease',
                    '&:hover': { transform: 'scale(1.04)', boxShadow: '0 8px 24px #00000080' },
                    '&:focus-visible': { outline: '2px solid rgb(var(--fs-accent))', outlineOffset: 2 },
                  }}
                >
                  {game.hero_url && (
                    <Box
                      component="img"
                      src={game.hero_url}
                      alt=""
                      onError={(e) => {
                        e.currentTarget.style.display = 'none'
                      }}
                      sx={{
                        position: 'absolute',
                        inset: 0,
                        width: '100%',
                        height: '100%',
                        objectFit: 'cover',
                        filter: 'brightness(0.7)',
                      }}
                    />
                  )}
                  {game.logo_url && !brokenLogos.has(game.id) ? (
                    <Box
                      component="img"
                      src={game.logo_url}
                      alt={game.name}
                      onError={() => setBrokenLogos((prev) => new Set(prev).add(game.id))}
                      sx={{
                        position: 'absolute',
                        top: '50%',
                        left: '50%',
                        transform: 'translate(-50%, -50%)',
                        maxWidth: '65%',
                        maxHeight: '65%',
                        objectFit: 'contain',
                        zIndex: 1,
                      }}
                    />
                  ) : (
                    <Typography
                      sx={{
                        position: 'absolute',
                        inset: 0,
                        display: 'grid',
                        placeItems: 'center',
                        px: 2,
                        textAlign: 'center',
                        fontWeight: 800,
                        fontSize: 18,
                        color: 'rgb(var(--fs-text))',
                        textShadow: '0 2px 8px rgba(0,0,0,0.8)',
                      }}
                    >
                      {game.name}
                    </Typography>
                  )}
                  <Box
                    sx={{
                      position: 'absolute',
                      left: 10,
                      bottom: 10,
                      zIndex: 2,
                      display: 'flex',
                      gap: 0.75,
                      fontFamily: 'monospace',
                      fontSize: 12,
                      fontWeight: 600,
                    }}
                  >
                    {game.video_count > 0 && (
                      <Box sx={{ bgcolor: '#000000BF', borderRadius: '4px', px: 0.75, color: '#fff' }}>
                        {game.video_count} video{game.video_count === 1 ? '' : 's'}
                      </Box>
                    )}
                    {game.image_count > 0 && (
                      <Box sx={{ bgcolor: '#000000BF', borderRadius: '4px', px: 0.75, color: '#fff' }}>
                        {game.image_count} image{game.image_count === 1 ? '' : 's'}
                      </Box>
                    )}
                  </Box>
                </Box>
              ))}
            </Box>
          ))}
      </Box>

      {/* Edit dialog */}
      <Dialog open={editOpen} onClose={() => setEditOpen(false)} fullWidth maxWidth="sm" {...mobileFullScreen}>
        <DialogTitle sx={dialogTitleSx}>Edit profile</DialogTitle>
        <DialogContent>
          <Stack spacing={2.5} sx={{ mt: 1 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
              <UserAvatar user={profile} size={64} radius="14px" play />
              <Stack direction="row" spacing={1}>
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={<PhotoCameraIcon />}
                  onClick={() => fileInputRef.current?.click()}
                  disabled={uploading}
                >
                  {profile.has_avatar ? 'Replace' : 'Upload'}
                </Button>
                {profile.has_avatar && (
                  <Button
                    size="small"
                    color="error"
                    startIcon={<DeleteOutlineIcon />}
                    onClick={removeAvatar}
                    disabled={uploading}
                  >
                    Remove
                  </Button>
                )}
              </Stack>
            </Box>

            <Box>
              <Typography sx={{ fontSize: 12.5, fontWeight: 700, color: 'rgb(var(--fs-muted))', mb: 1 }}>BANNER</Typography>
              <Box
                sx={{
                  position: 'relative',
                  height: 84,
                  borderRadius: '8px',
                  overflow: 'hidden',
                  border: '1px solid rgb(var(--fs-outline))',
                  background: `
                    radial-gradient(120% 150% at 12% 0%, ${gFrom}CC 0%, transparent 55%),
                    linear-gradient(105deg, rgb(var(--fs-card)) 0%, rgb(var(--fs-raised-hover)) 45%, rgb(var(--fs-outline)) 70%, rgb(var(--fs-card)) 100%)
                  `,
                }}
              >
                {bannerArt && (
                  <Box
                    component="img"
                    src={bannerArt}
                    alt=""
                    sx={{
                      position: 'absolute',
                      inset: 0,
                      width: '100%',
                      height: '100%',
                      objectFit: 'cover',
                      opacity: 0.7,
                    }}
                  />
                )}
                <Typography
                  sx={{
                    position: 'absolute',
                    left: 10,
                    bottom: 8,
                    fontSize: 10.5,
                    fontWeight: 700,
                    letterSpacing: '0.06em',
                    textTransform: 'uppercase',
                    color: 'rgb(var(--fs-text) / max(0.7, var(--fs-least, 0)))',
                  }}
                >
                  {profile.banner_url ? 'Your image' : bannerIsGameArt ? `From ${bannerGame.name}` : 'No banner'}
                </Typography>
              </Box>
              <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={<PhotoCameraIcon />}
                  onClick={() => bannerInputRef.current?.click()}
                  disabled={uploading}
                >
                  {profile.has_banner ? 'Replace' : 'Upload'}
                </Button>
                {profile.has_banner && (
                  <Button
                    size="small"
                    color="error"
                    startIcon={<DeleteOutlineIcon />}
                    onClick={removeBanner}
                    disabled={uploading}
                  >
                    Remove
                  </Button>
                )}
              </Stack>
              <Typography sx={{ mt: 0.75, fontSize: 11.5, color: 'rgb(var(--fs-text) / max(0.45, var(--fs-least, 0)))' }}>
                Wide images work best — around {BANNER_W} &times; {BANNER_H} (roughly 3:1). Anything else is
                centre-cropped to fit, so keep the important part in the middle.
                {bannerIsGameArt || !profile.has_banner
                  ? ' Leave this empty to use art from the game you upload most.'
                  : ''}
              </Typography>
            </Box>

            <TextField
              label="Display name"
              placeholder={profile.username}
              value={displayNameDraft}
              onChange={(e) =>
                setDisplayNameDraft(e.target.value.slice(0, Math.max(DISPLAY_NAME_MAX, (profile.display_name || '').length)))
              }
              error={Boolean(displayNameProblem)}
              fullWidth
              sx={inputSx}
              helperText={
                displayNameProblem || `Shown instead of @${profile.username}. Leave empty to use your username.`
              }
              FormHelperTextProps={{ sx: helperTextSx }}
            />

            <TextField
              label="Bio"
              value={bioDraft}
              onChange={(e) => setBioDraft(e.target.value.slice(0, BIO_MAX))}
              fullWidth
              multiline
              minRows={2}
              maxRows={4}
              sx={inputSx}
              helperText={`${bioDraft.length} / ${BIO_MAX}`}
              FormHelperTextProps={{ sx: helperTextSx }}
            />

            <Box
              sx={{
                display: 'flex',
                alignItems: 'center',
                gap: 1.5,
                p: 1.5,
                border: '1px solid rgb(var(--fs-outline))',
                borderRadius: '8px',
              }}
            >
              <Switch checked={publicDraft} onChange={(e) => setPublicDraft(e.target.checked)} />
              <Box>
                <Typography sx={{ fontSize: 13.5, fontWeight: 600 }}>Share my profile page</Typography>
                <Typography sx={{ fontSize: 12, color: 'rgb(var(--fs-muted))' }}>
                  {publicDraft
                    ? `Anyone with the link can see your public uploads at /u/${profile.username}.`
                    : 'Your profile page is hidden. Individual share links keep working.'}
                </Typography>
              </Box>
            </Box>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setEditOpen(false)} sx={{ color: 'rgb(var(--fs-muted))' }}>
            Cancel
          </Button>
          <Button onClick={saveProfile} variant="contained" disabled={saving || Boolean(displayNameProblem)}>
            {saving ? 'Saving…' : 'Save'}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}

export default Profile
