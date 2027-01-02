import React from 'react'
import { useNavigate } from 'react-router-dom'
import Box from '@mui/material/Box'
import Menu from '@mui/material/Menu'
import MenuItem from '@mui/material/MenuItem'
import CheckIcon from '@mui/icons-material/Check'
import ContentCutIcon from '@mui/icons-material/ContentCut'
import DeleteIcon from '@mui/icons-material/Delete'
import EditIcon from '@mui/icons-material/Edit'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import LinkIcon from '@mui/icons-material/Link'
import LockIcon from '@mui/icons-material/Lock'
import MovieOutlinedIcon from '@mui/icons-material/MovieOutlined'
import { LiveStreamService } from '../../../services'
import { copyToClipboard, getPosterUrl, getPublicWatchUrl } from '../../../common/utils'
import { deleteMedia, useRestoredTick } from '../../../common/trash'
import { SButton, menuItemSx, menuPaperSx } from '../../settings/SettingsUI'
import StreamCard, { cardGridSx } from '../StreamCard'
import { LIVE_COLORS as C, ago, shortDay } from '../liveUi'

// The clips people made of a room's streams, under the room beside its past streams.
// They are library videos and open on their own Watch page.

const SORTS = [
  ['newest', 'Newest'],
  ['views', 'Most viewed'],
]
const DAY = 24 * 3600 * 1000

const when = (value) => (Date.now() - new Date(value).getTime() < DAY ? ago(value) : shortDay(value))

function Placeholder() {
  const line = (width, height, mt) => (
    <Box sx={{ height, width, mt, borderRadius: '4px', bgcolor: 'rgb(var(--fs-raised))' }} />
  )
  return (
    <Box sx={{ borderRadius: '10px', bgcolor: C.chat, border: `1px solid ${C.rowBorder}` }}>
      <Box sx={{ aspectRatio: '16 / 9', bgcolor: 'rgb(var(--fs-lift))', borderRadius: '9px 9px 0 0' }} />
      <Box sx={{ p: '14px 12px 16px' }}>
        {line('62%', 12)}
        {line('36%', 10, '10px')}
      </Box>
    </Box>
  )
}

function ClipCard({ clip, onDelete }) {
  const navigate = useNavigate()
  const id = clip.video_id
  const stream = clip.source?.url
  const items = [
    { icon: <LinkIcon />, text: 'Copy link', onClick: () => copyToClipboard(`${getPublicWatchUrl()}${id}`) },
    stream && { icon: <MovieOutlinedIcon />, text: 'Open in the stream', onClick: () => navigate(stream) },
    clip.can_edit && { icon: <EditIcon />, text: 'Edit', onClick: () => navigate(`/edit/${id}`) },
    clip.can_delete && { divider: true },
    clip.can_delete && { icon: <DeleteIcon />, text: 'Delete clip', danger: true, onClick: () => onDelete(clip) },
  ].filter(Boolean)
  return (
    <StreamCard
      title={clip.info.title}
      poster={getPosterUrl(id)}
      views={clip.view_count}
      duration={clip.info.duration}
      date={
        <>
          {when(clip.created_at)}
          {clip.info.private && (
            <LockIcon titleAccess="Private" sx={{ fontSize: 14, ml: '6px', verticalAlign: '-2px' }} />
          )}
        </>
      }
      person={clip.uploader && { name: clip.uploader.name, avatar_url: clip.uploader.avatar_url }}
      onOpen={() => navigate(`/watch/${id}`)}
      items={items}
    />
  )
}

export function useRoomClips(room, token, ready) {
  const [sort, setSort] = React.useState('newest')
  const [state, setState] = React.useState({ clips: null, total: null })
  const asked = React.useRef(0)
  const load = React.useCallback(
    async (offset = 0) => {
      const mine = (asked.current += 1)
      try {
        const { clips, total } = (await LiveStreamService.listClips(room, token, sort, offset)).data
        if (mine === asked.current)
          setState((s) => ({ clips: offset ? [...(s.clips || []), ...clips] : clips, total }))
      } catch {
        if (mine === asked.current) setState((s) => ({ clips: s.clips || [], total: s.total ?? 0, failed: !s.clips }))
      }
    },
    [room, token, sort],
  )
  React.useEffect(() => {
    setState((s) => ({ clips: null, total: s.total }))
  }, [room, sort])
  const restored = useRestoredTick()
  React.useEffect(() => {
    if (ready) load()
  }, [ready, load, restored])
  const remove = (id) =>
    setState((s) => ({ clips: s.clips.filter((c) => c.video_id !== id), total: Math.max(0, s.total - 1) }))
  return { ...state, sort, setSort, load, remove }
}

export default function RoomClips({ list, streamer }) {
  const [anchor, setAnchor] = React.useState(null)
  const { clips, total, sort, setSort } = list
  const remove = async (clip) => {
    const gone = await deleteMedia([{ type: 'video', id: clip.video_id, title: clip.info.title }])
    if (gone.length) list.remove(clip.video_id)
  }
  if (clips?.length === 0)
    return (
      <Box sx={{ display: 'grid', placeItems: 'center', textAlign: 'center', py: '44px' }}>
        <Box
          sx={{
            width: 52,
            height: 52,
            borderRadius: '14px',
            bgcolor: C.raised,
            color: C.link,
            display: 'grid',
            placeItems: 'center',
          }}
        >
          <ContentCutIcon />
        </Box>
        <Box sx={{ fontSize: 16, fontWeight: 700, mt: '14px' }}>
          {list.failed ? 'The clips couldn’t be loaded' : 'No clips yet'}
        </Box>
        <Box sx={{ fontSize: 14, color: C.muted, mt: '4px', maxWidth: 340, lineHeight: 1.5 }}>
          {list.failed
            ? 'Reload the page to try again.'
            : 'Press Clip while you watch to save a moment from the stream. It shows here for everyone.'}
        </Box>
      </Box>
    )
  return (
    <>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2 }}>
        <Box sx={{ flex: 1, fontSize: 13.5, color: C.muted }}>
          Moments people saved from {streamer?.name ? `${streamer.name}’s` : 'these'} streams
        </Box>
        <SButton
          size="sm"
          endIcon={<ExpandMoreIcon />}
          aria-haspopup="menu"
          aria-expanded={Boolean(anchor)}
          onClick={(e) => setAnchor(e.currentTarget)}
        >
          {SORTS.find(([key]) => key === sort)[1]}
        </SButton>
        <Menu
          anchorEl={anchor}
          open={Boolean(anchor)}
          onClose={() => setAnchor(null)}
          anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
          transformOrigin={{ vertical: 'top', horizontal: 'right' }}
          slotProps={{ paper: { sx: { ...menuPaperSx, minWidth: 170, mt: '4px' } } }}
        >
          {SORTS.map(([key, label]) => (
            <MenuItem
              key={key}
              selected={key === sort}
              sx={{ ...menuItemSx(), justifyContent: 'space-between' }}
              onClick={() => {
                setAnchor(null)
                setSort(key)
              }}
            >
              {label}
              {key === sort && <CheckIcon sx={{ mr: '0 !important' }} />}
            </MenuItem>
          ))}
        </Menu>
      </Box>
      <Box sx={cardGridSx}>
        {clips
          ? clips.map((c) => <ClipCard key={c.video_id} clip={c} onDelete={remove} />)
          : Array.from({ length: 6 }, (_, i) => <Placeholder key={i} />)}
      </Box>
      {clips && clips.length < total && (
        <Box sx={{ display: 'grid', placeItems: 'center', mt: 2.5 }}>
          <SButton onClick={() => list.load(clips.length)}>Show more</SButton>
        </Box>
      )}
    </>
  )
}
