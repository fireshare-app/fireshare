import React from 'react'
import Box from '@mui/material/Box'
import IconButton from '@mui/material/IconButton'
import CloseIcon from '@mui/icons-material/Close'
import ExpandLessIcon from '@mui/icons-material/ExpandLess'
import FlagOutlinedIcon from '@mui/icons-material/FlagOutlined'
import PushPinIcon from '@mui/icons-material/PushPin'
import { MessageText } from '../emotes'
import { LIVE_COLORS as C, RoleBadge, clock, nameColors } from '../liveUi'

/** A text box in the chat's panel and in the cards over the player. */
export const fieldSx = {
  boxSizing: 'border-box',
  width: '100%',
  height: 38,
  px: '12px',
  borderRadius: '8px',
  border: `1px solid ${C.border}`,
  bgcolor: 'rgb(var(--fs-card))',
  color: 'rgb(var(--fs-text))',
  font: 'inherit',
  fontSize: 14,
  outline: 0,
  '&:focus': { borderColor: 'rgb(var(--fs-accent))' },
  '&::placeholder': { color: C.faint, opacity: 1 },
}

/** The message a moderator keeps above the chat. `small` is one line of it. */
export function Pinned({ pinned, small, onSmall, onUnpin }) {
  return (
    <Box
      sx={{
        m: '12px 12px 4px',
        p: '10px 8px 11px 12px',
        borderRadius: '12px',
        bgcolor: 'rgb(var(--fs-lift))',
        border: '1px solid rgb(var(--fs-edge))',
        color: 'rgb(var(--fs-text))',
        display: 'flex',
        gap: '10px',
        flexShrink: 0,
      }}
    >
      <PushPinIcon titleAccess="Pinned" sx={{ fontSize: 17, color: C.link, mt: '1px' }} />
      <Box
        sx={{
          flex: 1,
          minWidth: 0,
          fontSize: 14,
          lineHeight: 1.45,
          ...(small
            ? { whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }
            : { overflowWrap: 'anywhere', maxHeight: 160, overflowY: 'auto' }),
        }}
      >
        {!small && pinned.by && (
          <Box sx={{ fontSize: 12, fontWeight: 600, color: C.muted, mb: '3px' }}>Pinned by {pinned.by}</Box>
        )}
        {pinned.role !== 'user' && <RoleBadge role={pinned.role} />}
        <Box component="span" sx={{ fontWeight: 700, color: nameColors(pinned.name).color, mr: '6px' }}>
          {pinned.name}
        </Box>
        <MessageText text={pinned.text} />
      </Box>
      <Box sx={{ display: 'flex', alignItems: 'flex-start', mt: '-3px' }}>
        <IconButton
          size="small"
          aria-label={small ? 'Show the pinned message' : 'Shrink the pinned message'}
          onClick={() => onSmall(!small)}
          sx={{ color: C.muted, p: '3px' }}
        >
          <ExpandLessIcon sx={{ fontSize: 19, transform: small ? 'rotate(180deg)' : 'none' }} />
        </IconButton>
        {onUnpin && (
          <IconButton size="small" aria-label="Unpin" onClick={onUnpin} sx={{ color: C.muted, p: '3px' }}>
            <CloseIcon sx={{ fontSize: 18 }} />
          </IconButton>
        )}
      </Box>
    </Box>
  )
}

/** A moment someone marked, as moderators see it in the chat. */
export function MarkerLine({ marker }) {
  return (
    <Box
      sx={{
        flexShrink: 0,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        gap: '7px',
        px: '16px',
        py: '7px',
        fontSize: 12.5,
        color: C.muted,
      }}
    >
      <FlagOutlinedIcon sx={{ fontSize: 16, color: C.link }} />
      <Box component="span" sx={{ minWidth: 0, overflowWrap: 'anywhere' }}>
        <b style={{ color: 'rgb(var(--fs-text))' }}>{marker.by || 'Someone'}</b> marked {clock(marker.at)}
        {marker.label && `, “${marker.label}”`}
      </Box>
    </Box>
  )
}

/** Over the message box while a moderator types the command. */
export function CommandHint() {
  return (
    <Box
      sx={{
        mb: '8px',
        p: '10px 12px',
        borderRadius: '10px',
        bgcolor: 'rgb(var(--fs-raised))',
        border: '1px solid rgb(var(--fs-edge))',
        display: 'flex',
        gap: '10px',
        alignItems: 'center',
        fontSize: 13,
      }}
    >
      <FlagOutlinedIcon sx={{ fontSize: 19, color: C.link }} />
      <Box>
        <b style={{ fontFamily: 'Consolas, Menlo, monospace' }}>/marker name</b>
        <Box sx={{ color: C.muted, fontSize: 12.5, mt: '1px' }}>Marks this moment for the past stream</Box>
      </Box>
    </Box>
  )
}
