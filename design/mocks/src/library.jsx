import React from 'react'
import Box from '@mui/material/Box'
import SearchIcon from '@mui/icons-material/Search'
import VisibilityIcon from '@mui/icons-material/Visibility'
import MoreVertIcon from '@mui/icons-material/MoreVert'
import { Avatar, stamp } from '@app/components/live/liveUi'
import { SettingsNav } from '@app/components/settings/SettingsNav'
import { BroadcastIcon, ChevronLeftIcon, FolderIcon, KeyIcon, LayersIcon, MessageIcon, PanelLeftIcon, PlayCircleIcon, PlugIcon, ShieldIcon, SlidersIcon, UsersIcon, WrenchIcon } from '@app/components/settings/settingsIcons'
import { Shell } from './pages'
import { GAMES, scene } from './scene'

const badge = { position: 'absolute', bottom: 8, bgcolor: '#000000BF', borderRadius: '4px', px: 0.75, py: 0.25, fontWeight: 600, fontSize: 14, fontFamily: 'monospace', color: '#fff', display: 'flex', alignItems: 'center', gap: '4px' }

export const LIBRARY = [
  { title: 'Night run, no map', game: 'ember', n: 131, views: 42, duration: 203, date: 'Dec 14, 2026', by: 'nova' },
  { title: 'Wall ride on lap 7', game: 'drift', n: 14, views: 88, duration: 41, date: 'Dec 16, 2026', by: 'nova' },
  { title: 'The bridge was a trap', game: 'ember', n: 219, views: 61, duration: 75, date: 'Dec 17, 2026', by: 'nova' },
  { title: 'Squad wipe on the bridge', game: 'ember', n: 108, views: 173, duration: 134, date: 'Dec 20, 2026', by: 'nova' },
  { title: 'He never looked up', game: 'ember', n: 113, views: 98, duration: 22, date: 'Dec 19, 2026', by: 'kestrel' },
  { title: 'Photo finish', game: 'drift', n: 8, views: 120, duration: 88, date: 'Dec 19, 2026', by: 'nova' },
  { title: 'Last to first', game: 'drift', n: 21, views: 54, duration: 118, date: 'Dec 12, 2026', by: 'nova' },
  { title: 'Chat called it', game: 'ember', n: 125, views: 77, duration: 30, date: 'Dec 17, 2026', by: 'mika' },
  { title: 'Last ring clutch', game: 'ember', n: 7, views: 260, duration: 194, date: 'Dec 18, 2026', by: 'nova' },
]

/** A library card: the thumbnail with its views and length, then title, date, uploader and game. */
export function VideoCard({ v, thumb, foot, menu, selected, faded }) {
  return (
    <Box sx={{ position: 'relative', bgcolor: '#00000066', borderRadius: { xs: 0, sm: '12px' }, color: '#fff' }}>
      {selected && <Box sx={{ position: 'absolute', inset: 0, border: '2px solid #2684FF', borderRadius: { xs: 0, sm: '12px' }, zIndex: 3, pointerEvents: 'none' }} />}
      <Box sx={{ position: 'relative', aspectRatio: '16 / 9', overflow: 'hidden', borderRadius: { xs: 0, sm: '12px 12px 0 0' } }}>
        <Box component="img" src={scene(v.game, v.n)} alt="" sx={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block', ...(faded && { filter: 'saturate(.35) brightness(.62)' }) }} />
        {!faded && <Box sx={{ ...badge, left: 8 }}>{v.views}<VisibilityIcon sx={{ fontSize: 18 }} /></Box>}
        <Box sx={{ ...badge, right: 8 }}>{stamp(v.duration).slice(3)}</Box>
        {thumb}
      </Box>
      <Box sx={{ display: 'flex', alignItems: 'flex-start', p: '12px 6px 12px 14px' }}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Box sx={{ fontWeight: 700, fontSize: 15.5, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{v.title}</Box>
          {foot || (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px', mt: '5px', fontSize: 13.5, color: '#FFFFFF80' }}>
              {v.date}
              <Box sx={{ flex: 1 }} />
              <Box component="img" src={GAMES[v.game].icon_url} alt="" sx={{ width: 18, height: 18, borderRadius: '3px' }} />
              <Box sx={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#fff', fontWeight: 500 }}><Avatar name={v.by} size={18} />{v.by}</Box>
            </Box>
          )}
        </Box>
        {!foot && <Box sx={{ position: 'relative', color: '#FFFFFF99', px: '4px' }}><MoreVertIcon sx={{ fontSize: 20 }} />{menu}</Box>}
      </Box>
    </Box>
  )
}
export const VideoGrid = ({ children }) => <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(auto-fill, minmax(330px, 1fr))' }, gap: { xs: '12px', sm: '24px' } }}>{children}</Box>

/** A library page: the search bar across the top, then its content. */
export function LibraryPage({ phone, page = 'videos', search = 'Search videos…', action, over, trash, children }) {
  const bar = (
    <Box sx={{ position: 'absolute', top: 0, left: phone ? 56 : 0, right: 0, zIndex: 21, height: phone ? 56 : 64, px: phone ? '12px' : '24px', display: 'flex', alignItems: 'center', gap: '12px', bgcolor: phone ? 'transparent' : '#0A1929D0' }}>
      {!phone && <Box sx={{ flex: 1 }} />}
      <Box sx={{ width: phone ? 'auto' : 520, flex: phone ? 1 : '0 1 520px', minWidth: 0, height: 40, display: 'flex', alignItems: 'center', gap: '8px', px: '14px', borderRadius: '8px', bgcolor: '#FFFFFF0D', border: '1px solid #FFFFFF26', color: '#FFFFFF60', fontSize: 15, whiteSpace: 'nowrap', overflow: 'hidden' }}><SearchIcon />{search}</Box>
      {!phone && <Box sx={{ flex: 1, display: 'flex', justifyContent: 'flex-end' }}>{action}</Box>}
    </Box>
  )
  return (
    <Box sx={{ position: 'relative', height: '100%' }}>
      <Shell phone={phone} page={page} trash={trash}>
        {!phone && bar}
        <Box sx={{ height: phone ? 'auto' : '100%', overflow: 'hidden', p: phone ? 0 : '88px 24px 24px' }}>{children || <VideoGrid>{LIBRARY.map((v) => <VideoCard key={v.title} v={v} />)}</VideoGrid>}</Box>
      </Shell>
      {phone && bar}
      {over}
    </Box>
  )
}

const GROUPS = [
  { label: 'Server', items: [
    { key: 'general', label: 'General', icon: SlidersIcon }, { key: 'users', label: 'Users', icon: UsersIcon }, { key: 'sidebar', label: 'Sidebar', icon: PanelLeftIcon }, { key: 'integrations', label: 'Integrations', icon: PlugIcon },
    { key: 'live', label: 'Live streaming', icon: BroadcastIcon }, { key: 'comments', label: 'Comments & chat', icon: MessageIcon },
  ] },
  { label: 'Media', items: [{ key: 'playback', label: 'Playback', icon: PlayCircleIcon }, { key: 'transcoding', label: 'Transcoding', icon: LayersIcon }, { key: 'folders', label: 'Folder rules', icon: FolderIcon }, { key: 'actions', label: 'Library tools', icon: WrenchIcon }] },
  { label: 'Your account', items: [{ key: 'security', label: 'Sign-in & security', icon: ShieldIcon }, { key: 'tokens', label: 'Upload tokens', icon: KeyIcon }] },
]

export function SettingsScreen({ phone, active, children }) {
  return (
    <Shell phone={phone} page="set">
      <Box sx={{ maxWidth: 1160, mx: 'auto', px: phone ? '16px' : '40px', pt: phone ? '16px' : '40px', pb: '56px', color: '#fff' }}>
        {phone ? (
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2.5 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: '2px', height: 44, color: '#66B2FF', fontSize: 15, fontWeight: 500 }}><ChevronLeftIcon size={20} />Settings</Box>
            {children}
          </Box>
        ) : (
          <Box sx={{ display: 'flex', gap: 5, alignItems: 'flex-start' }}>
            <Box sx={{ flex: '0 0 236px' }}><SettingsNav groups={GROUPS} active={active} onSelect={() => {}} /></Box>
            <Box sx={{ flex: '1 1 0', minWidth: 0, maxWidth: 760, display: 'flex', flexDirection: 'column', gap: 4 }}>{children}</Box>
          </Box>
        )}
      </Box>
    </Shell>
  )
}
