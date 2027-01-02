import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import Divider from '@mui/material/Divider'
import IconButton from '@mui/material/IconButton'
import Menu from '@mui/material/Menu'
import MenuItem from '@mui/material/MenuItem'
import MoreVertIcon from '@mui/icons-material/MoreVert'
import VisibilityIcon from '@mui/icons-material/Visibility'
import { menuItemSx, menuPaperSx } from '../settings/SettingsUI'
import { useHover } from '../../common/movingPicture'
import { Avatar, LIVE_COLORS as C, stamp } from './liveUi'

const tagSx = {
  position: 'absolute',
  bottom: 8,
  display: 'inline-flex',
  alignItems: 'center',
  gap: '4px',
  height: 22,
  px: '6px',
  borderRadius: '5px',
  bgcolor: 'rgb(var(--fs-well) / 0.85)',
  color: 'rgb(var(--fs-text))',
  fontSize: 12.5,
  fontWeight: 800,
}

export const cardGridSx = {
  display: 'grid',
  gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))',
  gap: 2,
}

/** A saved stream or a clip of one, as a card like the library's. `items` are its menu:
 * {icon, text, danger, onClick}, or {divider: true}. */
export default function StreamCard({ title, poster, views, duration, date, person, onOpen, items }) {
  const [anchor, setAnchor] = React.useState(null)
  const [posterOk, setPosterOk] = React.useState(true)
  const [overPerson, hover] = useHover()
  return (
    <Box
      sx={{
        borderRadius: '10px',
        overflow: 'hidden',
        bgcolor: C.chat,
        border: `1px solid ${C.rowBorder}`,
        transition: 'transform .15s, box-shadow .15s',
        '&:hover': { transform: 'translateY(-2px)', boxShadow: '0 8px 24px rgba(0,0,0,0.35)' },
      }}
    >
      <ButtonBase
        onClick={onOpen}
        aria-label={`Watch ${title}`}
        className="on-media"
        sx={{
          display: 'block',
          width: '100%',
          position: 'relative',
          aspectRatio: '16 / 9',
          bgcolor: 'rgb(var(--fs-lift))',
        }}
      >
        {posterOk && (
          <Box
            component="img"
            src={poster}
            alt=""
            loading="lazy"
            onError={() => setPosterOk(false)}
            sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' }}
          />
        )}
        <Box sx={{ ...tagSx, left: 8 }}>
          {views}
          <VisibilityIcon sx={{ fontSize: 14 }} />
        </Box>
        <Box sx={{ ...tagSx, right: 8, fontFamily: 'monospace' }}>
          {duration >= 3600 ? stamp(duration) : stamp(duration).slice(3)}
        </Box>
      </ButtonBase>
      <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: '6px', p: '10px 6px 12px 12px' }}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Box
            onClick={onOpen}
            sx={{
              fontWeight: 700,
              fontSize: 15,
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              cursor: 'pointer',
            }}
          >
            {title}
          </Box>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px', mt: '4px', fontSize: 14, color: C.meta }}>
            <Box component="span" sx={{ whiteSpace: 'nowrap' }}>
              {date}
            </Box>
            <Box sx={{ flex: 1 }} />
            {person && (
              <Box
                {...hover}
                sx={{ display: 'flex', alignItems: 'center', gap: '6px', color: 'rgb(var(--fs-text))', fontWeight: 500, minWidth: 0 }}
              >
                <Avatar name={person.name} src={person.avatar_url} size={18} play={overPerson} />
                <Box component="span" sx={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {person.name}
                </Box>
              </Box>
            )}
          </Box>
        </Box>
        <IconButton
          size="small"
          aria-label="More"
          aria-haspopup="menu"
          onClick={(e) => setAnchor(e.currentTarget)}
          sx={{ color: anchor ? 'rgb(var(--fs-text))' : C.muted }}
        >
          <MoreVertIcon sx={{ fontSize: 18 }} />
        </IconButton>
        <Menu
          anchorEl={anchor}
          open={Boolean(anchor)}
          onClose={() => setAnchor(null)}
          slotProps={{ paper: { sx: { ...menuPaperSx, minWidth: items.some((i) => i.icon) ? 210 : 180 } } }}
        >
          {items.map((item, i) =>
            item.divider ? (
              <Divider key={i} sx={{ my: '5px !important', mx: '4px', borderColor: 'rgb(var(--fs-line) / 0.14)' }} />
            ) : (
              <MenuItem
                key={i}
                sx={menuItemSx(item.danger)}
                onClick={() => {
                  setAnchor(null)
                  item.onClick()
                }}
              >
                {item.icon}
                {item.text}
              </MenuItem>
            ),
          )}
        </Menu>
      </Box>
    </Box>
  )
}
