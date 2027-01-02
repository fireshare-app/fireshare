import React from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import Popover from '@mui/material/Popover'
import Tooltip from '@mui/material/Tooltip'
import AddReactionOutlinedIcon from '@mui/icons-material/AddReactionOutlined'
import { menuPaperSx } from '../settings/SettingsUI'
import { showToast } from '../../common/trash'
import { adminsOnly } from '../../common/website'
import { refusalOf } from './useComments'

// The server's kinds (comments.py KINDS), in the order they are offered.
const REACTIONS = [
  ['fire', '🔥', 'Fire'],
  ['laugh', '😂', 'Funny'],
  ['wow', '😮', 'Wow'],
  ['clap', '👏', 'Applause'],
  ['heart', '❤️', 'Love'],
  ['skull', '💀', 'Dead'],
]

/** The buttons in the row under a video: reactions, comments, share. */
export const pillSx = {
  height: 34,
  px: '11px',
  gap: '7px',
  borderRadius: '9px',
  fontFamily: 'inherit',
  fontSize: 13.5,
  fontWeight: 600,
  color: 'rgb(var(--fs-text))',
  whiteSpace: 'nowrap',
  flexShrink: 0,
  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.149)',
  bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
  '&:hover': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.102)', borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.267)' },
  '&.Mui-focusVisible': { borderColor: 'rgb(var(--fs-accent))' },
  '& svg': { fontSize: 18 },
}

/** Reactions to a video: one of each per person, and pressing yours again takes it back.
 * `data` is useComments'. */
export default function Reactions({ data, signedIn, small }) {
  const { pathname, search } = useLocation()
  const navigate = useNavigate()
  const [anchor, setAnchor] = React.useState(null)
  if (data.status !== 'ready') return <Box sx={{ height: small ? 32 : 34 }} />
  const { reactions, canReact } = data
  const toggle = (kind) => {
    setAnchor(null)
    data.react(kind).catch((e) =>
      showToast({ severity: 'error', message: refusalOf(e, 'Your reaction couldn’t be saved. Try again.').text }),
    )
  }
  const size = small ? { height: 32, fontSize: 13 } : {}
  return (
    <Box role="group" aria-label="Reactions" sx={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
      {REACTIONS.filter(([kind]) => reactions[kind]?.[0] > 0).map(([kind, emoji, label]) => {
        const [n, mine] = reactions[kind]
        return (
          <ButtonBase
            key={kind}
            aria-pressed={Boolean(mine)}
            aria-label={`${label}, ${n}`}
            disabled={!canReact}
            onClick={() => toggle(kind)}
            sx={{
              ...pillSx,
              ...size,
              ...(mine && {
                borderColor: 'rgb(var(--fs-accent))',
                bgcolor: 'rgb(var(--fs-accent) / 0.18)',
                '&:hover': { bgcolor: 'rgb(var(--fs-accent) / 0.28)' },
              }),
            }}
          >
            <Box component="span" sx={{ fontSize: small ? 14 : 16, lineHeight: 1 }}>
              {emoji}
            </Box>
            <Box component="span" sx={{ fontVariantNumeric: 'tabular-nums' }}>
              {n.toLocaleString()}
            </Box>
          </ButtonBase>
        )
      })}
      {(canReact || (!signedIn && !adminsOnly())) && (
        <Tooltip title={canReact ? 'React' : 'Sign in to react'} disableInteractive>
          <ButtonBase
            aria-label={canReact ? 'React' : 'Sign in to react'}
            aria-expanded={Boolean(anchor)}
            onClick={(e) =>
              canReact ? setAnchor(e.currentTarget) : navigate(`/login?next=${encodeURIComponent(pathname + search)}`)
            }
            sx={{
              ...pillSx,
              ...size,
              px: 0,
              width: small ? 40 : 34,
              color: anchor ? 'rgb(var(--fs-text))' : 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))',
              bgcolor: anchor ? 'rgb(var(--fs-tint, var(--fs-text)) / 0.122)' : pillSx.bgcolor,
            }}
          >
            <AddReactionOutlinedIcon />
          </ButtonBase>
        </Tooltip>
      )}
      <Popover
        open={Boolean(anchor)}
        anchorEl={anchor}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'top', horizontal: 'left' }}
        transformOrigin={{ vertical: 'bottom', horizontal: 'left' }}
        slotProps={{ paper: { sx: { ...menuPaperSx, mt: '-8px', minWidth: 0, p: '5px' } } }}
      >
        <Box sx={{ display: 'flex', gap: '2px' }}>
          {REACTIONS.map(([kind, emoji, label]) => (
            <ButtonBase
              key={kind}
              aria-label={label}
              aria-pressed={Boolean(reactions[kind]?.[1])}
              onClick={() => toggle(kind)}
              sx={{
                width: 40,
                height: 40,
                borderRadius: '8px',
                fontSize: 21,
                bgcolor: reactions[kind]?.[1] ? 'rgb(var(--fs-accent) / 0.28)' : 'transparent',
                transition: 'transform .12s',
                '&:hover, &.Mui-focusVisible': { bgcolor: 'rgb(var(--fs-line) / 0.14)', transform: 'scale(1.12)' },
              }}
            >
              {emoji}
            </ButtonBase>
          ))}
        </Box>
      </Popover>
    </Box>
  )
}
