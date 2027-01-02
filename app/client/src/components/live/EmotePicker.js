import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import InputBase from '@mui/material/InputBase'
import Popover from '@mui/material/Popover'
import Tooltip from '@mui/material/Tooltip'
import SearchIcon from '@mui/icons-material/Search'
import { menuPaperSx } from '../settings/SettingsUI'
import { LIVE_COLORS as C } from './liveUi'
import { EmoteImg, useEmotes } from './emotes'

const EMOJI = [
  '✅',
  '❌',
  '👍',
  '👎',
  '🔥',
  '😂',
  '❤️',
  '🎉',
  '😮',
  '👏',
  '😭',
  '💀',
  '🙌',
  '👀',
  '💯',
  '🤯',
  '😎',
  '🥲',
  '⚽',
  '🏆',
  '🎮',
  '👋',
  '😅',
  '🤝',
  '✨',
  '🙏',
  '😴',
]

/** Emotes and emoji to pick from, for chat and comments. `where`: what the codes are typed in. */
export default function EmotePicker({ anchor, where = 'chat', onClose, onPick }) {
  const { list } = useEmotes()
  const [query, setQuery] = React.useState('')
  const q = query.trim().toLowerCase()
  const emotes = q ? list.filter((e) => e.code.toLowerCase().includes(q)) : list
  const cell = { height: 38, borderRadius: '6px', '&:hover, &:focus-visible': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.08)' } }
  const heading = {
    px: '4px',
    pt: '10px',
    pb: '6px',
    fontSize: 11.5,
    fontWeight: 700,
    color: C.faint,
    letterSpacing: '0.06em',
  }
  return (
    <Popover
      open={Boolean(anchor)}
      anchorEl={anchor}
      onClose={onClose}
      // A pick puts focus back in the message box, so Enter sends from there,
      // and closing leaves it there rather than on the Emotes button.
      disableEnforceFocus
      disableRestoreFocus
      TransitionProps={{ onExited: () => setQuery('') }}
      anchorOrigin={{ vertical: 'top', horizontal: 'right' }}
      transformOrigin={{ vertical: 'bottom', horizontal: 'right' }}
      slotProps={{ paper: { sx: { ...menuPaperSx, p: '8px', width: 340, maxWidth: 'calc(100vw - 24px)' } } }}
    >
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: '6px',
          px: '10px',
          height: 36,
          borderRadius: '8px',
          border: `1px solid ${C.border}`,
          bgcolor: 'rgb(var(--fs-panel))',
          '&:focus-within': { borderColor: 'rgb(var(--fs-accent))' },
        }}
      >
        <SearchIcon sx={{ fontSize: 18, color: C.faint }} />
        <InputBase
          autoFocus
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search emotes"
          inputProps={{ 'aria-label': 'Search emotes' }}
          sx={{ flex: 1, fontSize: 14 }}
        />
      </Box>
      <Box sx={{ maxHeight: 300, overflowY: 'auto', mt: '2px' }}>
        {list.length > 0 && (
          <>
            <Box sx={heading}>BETTERTTV</Box>
            {emotes.length === 0 && (
              <Box sx={{ px: '4px', py: '6px', fontSize: 13, color: C.muted }}>No emote matches.</Box>
            )}
            <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(44px, 1fr))', gap: '2px' }}>
              {emotes.map((e) => (
                <Tooltip key={e.code} title={e.code} disableInteractive placement="top">
                  <ButtonBase aria-label={e.code} onClick={() => onPick(e.code)} sx={cell}>
                    <EmoteImg emote={e} sx={{ maxWidth: 40 }} />
                  </ButtonBase>
                </Tooltip>
              ))}
            </Box>
          </>
        )}
        {!q && (
          <>
            <Box sx={heading}>EMOJI</Box>
            <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(44px, 1fr))', gap: '2px' }}>
              {EMOJI.map((e) => (
                <ButtonBase key={e} onClick={() => onPick(e)} sx={{ ...cell, fontSize: 22 }}>
                  {e}
                </ButtonBase>
              ))}
            </Box>
          </>
        )}
      </Box>
      <Box sx={{ px: '4px', pt: '8px', fontSize: 12, color: C.faint }}>
        Type a code like <b>catJAM</b> in {where}. Tab finishes codes and @names.
      </Box>
    </Popover>
  )
}
