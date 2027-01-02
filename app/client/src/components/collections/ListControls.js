import React from 'react'
import Menu from '@mui/material/Menu'
import MenuItem from '@mui/material/MenuItem'
import CheckIcon from '@mui/icons-material/Check'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { SButton, SearchInput, menuItemSx, menuPaperSx } from '../settings/SettingsUI'

const ORDERS = [
  ['default', 'Collection order'],
  ['newest', 'Newest first'],
  ['oldest', 'Oldest first'],
]

/** A button that opens a menu of `items`, each { label, icon, onClick, checked, danger }. */
export function MenuButton({ items, label, children, align = 'left', button: Button = SButton, ...rest }) {
  const [anchor, setAnchor] = React.useState(null)
  return (
    <>
      <Button
        aria-haspopup="menu"
        aria-expanded={Boolean(anchor)}
        aria-label={label}
        title={label}
        onClick={(e) => setAnchor(e.currentTarget)}
        {...rest}
      >
        {children}
      </Button>
      <Menu
        open={Boolean(anchor)}
        anchorEl={anchor}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: align }}
        transformOrigin={{ vertical: 'top', horizontal: align }}
        slotProps={{ paper: { sx: { ...menuPaperSx, minWidth: 190 } } }}
      >
        {items.map(({ label: text, icon: Icon, onClick, checked, danger }) => (
          <MenuItem
            key={text}
            role={checked === undefined ? 'menuitem' : 'menuitemradio'}
            aria-checked={checked}
            sx={menuItemSx(danger)}
            onClick={() => {
              setAnchor(null)
              onClick()
            }}
          >
            {Icon && <Icon />}
            {checked !== undefined && <CheckIcon sx={{ visibility: checked ? 'visible' : 'hidden' }} />}
            {text}
          </MenuItem>
        ))}
      </Menu>
    </>
  )
}

/** Over a collection's list, on its page and beside its player: finding a video, the order,
 * and leaving out what has been watched. `children` go at the end of the row. */
export default function ListControls({ filter, onFilter, order, onOrder, hideWatched, onHideWatched, children }) {
  return (
    <div className="cl-tools">
      <div className="find">
        <SearchInput
          value={filter}
          onChange={(e) => onFilter(e.target.value)}
          placeholder="Find a video"
          aria-label="Find a video in this collection"
          inputSx={{ height: 36, fontSize: 13.5 }}
        />
      </div>
      <MenuButton
        items={ORDERS.map(([value, label]) => ({ label, checked: value === order, onClick: () => onOrder(value) }))}
        endIcon={<ExpandMoreIcon />}
        sx={{ pr: '9px' }}
      >
        {ORDERS.find(([value]) => value === order)[1]}
      </MenuButton>
      <SButton
        aria-pressed={hideWatched}
        onClick={() => onHideWatched(!hideWatched)}
        startIcon={hideWatched ? <CheckIcon /> : undefined}
        sx={
          hideWatched
            ? {
                borderColor: 'rgb(var(--fs-accent))',
                bgcolor: 'rgb(var(--fs-accent) / 0.18)',
                '&:hover': { bgcolor: 'rgb(var(--fs-accent) / 0.251)' },
              }
            : {}
        }
      >
        Hide watched
      </SButton>
      {children}
    </div>
  )
}
