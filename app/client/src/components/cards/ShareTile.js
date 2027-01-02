import React from 'react'
import { Box, ButtonBase, IconButton } from '@mui/material'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import DownloadIcon from '@mui/icons-material/Download'
import ImageOutlinedIcon from '@mui/icons-material/ImageOutlined'
import LibraryAddIcon from '@mui/icons-material/LibraryAdd'
import LinkIcon from '@mui/icons-material/Link'
import MoreHorizIcon from '@mui/icons-material/MoreHoriz'
import PlayArrowRoundedIcon from '@mui/icons-material/PlayArrowRounded'
import VideocamOutlinedIcon from '@mui/icons-material/VideocamOutlined'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import CardMenu from './CardMenu'
import SelectionCheckbox from './SelectionCheckbox'
import LightTooltip from '../ui/LightTooltip'
import UploaderMention from '../user/UploaderMention'
import { SETTINGS_COLORS as C, parseUtc } from '../settings/SettingsUI'
import { ImageService } from '../../services'
import {
  copyLink,
  downloadFile,
  downloadLabel,
  downloadName,
  getImageThumbnailUrl,
  getPosterUrl,
  getPublicImageUrl,
  getPublicWatchUrl,
  getUrl,
  getVideoUrl,
  mediaTitle,
  toHHMMSS,
} from '../../common/utils'

const chipSx = {
  display: 'flex',
  alignItems: 'center',
  gap: '2px',
  height: 20,
  borderRadius: '6px',
  bgcolor: 'rgb(var(--fs-void) / 0.72)',
  color: 'rgb(var(--fs-text))',
  fontSize: 11.5,
  fontWeight: 600,
  fontVariantNumeric: 'tabular-nums',
}

/** Plays a video's short preview over its picture. Nothing shows where there is none. */
const Preview = ({ id }) => {
  const [ready, setReady] = React.useState(false)
  return (
    <Box
      component="video"
      src={`${getUrl()}/api/video/poster?id=${id}&animated=true`}
      autoPlay
      muted
      loop
      playsInline
      onPlaying={() => setReady(true)}
      sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', opacity: ready ? 1 : 0, transition: 'opacity .2s' }}
    />
  )
}

/**
 * A small video or image tile: the picture, its title, and who shared it when. What can be
 * done with it shows with the pointer over it, and is in its menu everywhere.
 *
 * media: { type, item }, as useMediaSelection takes them.
 */
const ShareTile = ({ media: { type, item }, onOpen, onShowInLibrary, onDelete, onSelect, selecting, selected, alertHandler }) => {
  const [anchor, setAnchor] = React.useState(null)
  const [hover, setHover] = React.useState(false)
  const [loaded, setLoaded] = React.useState(false)
  const [broken, setBroken] = React.useState(false)
  const video = type === 'video'
  const id = video ? item.video_id : item.image_id
  const title = mediaTitle(item)
  const shared = parseUtc(item.created_at)
  const Kind = video ? VideocamOutlinedIcon : ImageOutlinedIcon

  const menu = [
    { label: 'Show in Library', Icon: LibraryAddIcon, onClick: onShowInLibrary },
    {
      label: 'Copy Link',
      Icon: LinkIcon,
      onClick: () => copyLink(`${video ? getPublicWatchUrl() : getPublicImageUrl()}${id}`, alertHandler),
    },
    {
      label: downloadLabel(item.extension),
      Icon: DownloadIcon,
      onClick: () =>
        downloadFile(
          video ? getVideoUrl(id, 'original', item.extension) : ImageService.getOriginalUrl(id),
          downloadName(title, item.extension),
        ),
    },
    { label: 'Delete', Icon: DeleteOutlineIcon, danger: true, onClick: onDelete },
  ]

  return (
    <Box
      sx={{
        minWidth: 0,
        // The menu button is there at once on a touch screen, which has no hover.
        '@media (hover: hover)': {
          '& .tile-more': { opacity: anchor ? 1 : 0 },
          '&:hover .tile-more, & .tile-more:focus-visible': { opacity: 1 },
        },
      }}
    >
      <Box
        onMouseEnter={() => setHover(true)}
        onMouseLeave={() => setHover(false)}
        className="on-media"
        sx={{
          position: 'relative',
          aspectRatio: '16 / 9',
          borderRadius: '10px',
          overflow: 'hidden',
          bgcolor: C.card,
          // Over the picture, so its edge shows on a dark one.
          '&::after': {
            content: '""',
            position: 'absolute',
            inset: 0,
            borderRadius: 'inherit',
            pointerEvents: 'none',
            boxShadow: `inset 0 0 0 ${selected ? 2 : 1}px ${selected ? C.accent : 'rgb(var(--fs-line) / 0.12)'}`,
            transition: 'box-shadow .15s',
          },
          '&:hover::after': { boxShadow: `inset 0 0 0 ${selected ? 2 : 1}px ${selected ? C.accent : 'rgb(var(--fs-line) / 0.38)'}` },
        }}
      >
        <ButtonBase
          disableRipple
          aria-label={selecting ? `Select ${title}` : `Open ${title}`}
          onMouseDown={(e) => selecting && e.shiftKey && e.preventDefault()}
          onClick={(e) => (selecting ? onSelect(e.shiftKey) : onOpen())}
          sx={{ position: 'absolute', inset: 0, borderRadius: 'inherit', '&.Mui-focusVisible': { outline: `2px solid ${C.link}`, outlineOffset: -2 } }}
        >
          <Kind sx={{ fontSize: 26, color: 'rgb(var(--fs-line) / 0.22)' }} />
          {!broken && (
            <Box
              component="img"
              src={video ? getPosterUrl(id) : getImageThumbnailUrl(id)}
              alt=""
              loading="lazy"
              onLoad={() => setLoaded(true)}
              onError={() => setBroken(true)}
              sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', opacity: loaded ? 1 : 0, transition: 'opacity .3s' }}
            />
          )}
          {video && hover && !selecting && <Preview id={id} />}
        </ButtonBase>
        <Box sx={{ position: 'absolute', left: 6, bottom: 6, display: 'flex', gap: '4px', pointerEvents: 'none' }}>
          {video && (
            <Box sx={{ ...chipSx, pl: '2px', pr: '6px' }}>
              <PlayArrowRoundedIcon sx={{ fontSize: 15 }} />
              {toHHMMSS(item.info?.duration || 0).replace(/^0(?=\d:)/, '')}
            </Box>
          )}
          {item.info?.private && (
            <Box role="img" aria-label="Private" sx={{ ...chipSx, px: '4px', color: 'var(--fs-bad, #FFB3B8)' }}>
              <VisibilityOffIcon sx={{ fontSize: 13 }} />
            </Box>
          )}
        </Box>
        {!selecting && hover && (
          <LightTooltip arrow title="Show in Library" placement="top">
            <IconButton
              aria-label={`Show ${title} in the library`}
              onClick={onShowInLibrary}
              sx={{
                position: 'absolute',
                right: 6,
                bottom: 6,
                width: 28,
                height: 28,
                borderRadius: '8px',
                color: 'rgb(var(--fs-text))',
                bgcolor: 'rgb(var(--fs-void) / 0.72)',
                '&:hover, &.Mui-focusVisible': { bgcolor: C.primary },
              }}
            >
              <LibraryAddIcon sx={{ fontSize: 16 }} />
            </IconButton>
          </LightTooltip>
        )}
        <SelectionCheckbox size={24} editMode={selecting} selected={selected} onToggle={onSelect} />
      </Box>
      <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: '4px', pt: '8px', px: '2px' }}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Box title={title} sx={{ fontSize: 13.5, fontWeight: 600, lineHeight: 1.35, color: C.soft, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
            {title}
          </Box>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: '6px', mt: '2px', minWidth: 0, fontSize: 12, color: C.faint, whiteSpace: 'nowrap' }}>
            <UploaderMention uploader={item.uploader} size={16} sx={{ ml: '-2px', flexShrink: 1 }} />
            {shared && (
              <Box component="time" dateTime={shared.toISOString()} title={shared.toLocaleString()} sx={{ flexShrink: 0 }}>
                {shared.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}
              </Box>
            )}
          </Box>
        </Box>
        {!selecting && (
          <IconButton
            className="tile-more"
            size="small"
            aria-label={`More for ${title}`}
            aria-haspopup="menu"
            onClick={(e) => setAnchor(e.currentTarget)}
            sx={{ width: 26, height: 26, borderRadius: '7px', color: C.muted, transition: 'opacity .15s', '&:hover': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.08)', color: 'rgb(var(--fs-text))' } }}
          >
            <MoreHorizIcon sx={{ fontSize: 18 }} />
          </IconButton>
        )}
      </Box>
      <CardMenu anchorEl={anchor} onClose={() => setAnchor(null)} items={menu} authenticated />
    </Box>
  )
}

export default ShareTile
