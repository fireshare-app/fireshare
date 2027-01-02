import React from 'react'
import Box from '@mui/material/Box'
import Menu from '@mui/material/Menu'
import MenuItem from '@mui/material/MenuItem'
import {
  SettingsPage,
  SettingsSection,
  SettingsCard,
  Segmented,
  Pill,
  SButton,
  IconBtn,
  menuPaperSx,
  menuItemSx,
  SETTINGS_COLORS as C,
} from '../SettingsUI'
import {
  CloseIcon,
  FolderIcon,
  ImageIcon,
  MoreIcon,
  PlusIcon,
  TrashIcon,
  UnlinkIcon,
  VideoIcon,
} from '../settingsIcons'
import GameSearch from '../../game/GameSearch'
import { GameService } from '../../../services'

const KINDS = {
  videos: {
    countKey: 'video_count',
    noun: ['video', 'videos'],
    create: (path, gameId) => GameService.createFolderRule(path, gameId),
    remove: (id, untag) => GameService.deleteFolderRule(id, untag),
  },
  images: {
    countKey: 'image_count',
    noun: ['image', 'images'],
    create: (path, gameId) => GameService.createImageFolderRule(path, gameId),
    remove: (id, untag) => GameService.deleteImageFolderRule(id, untag),
  },
}

const ART_COLORS = ['#94000D', '#C70011', '#0059B2', '#6D28D9', '#0E7490', '#B45309', '#15803D', '#A21CAF']
const hash = (s) => [...(s || '')].reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) | 0, 0)
const initials = (name) =>
  (name || '?')
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join('')

/** The game's icon, or its initials on a colour of its own when there is no art. */
function GameArt({ game }) {
  const [broken, setBroken] = React.useState(false)
  const showImage = game.icon_url && !broken
  return (
    <Box
      sx={{
        width: 30,
        height: 30,
        borderRadius: '6px',
        display: 'grid',
        placeItems: 'center',
        overflow: 'hidden',
        flexShrink: 0,
        fontSize: 11,
        fontWeight: 700,
        color: 'rgb(var(--fs-text))',
        bgcolor: showImage ? 'transparent' : ART_COLORS[Math.abs(hash(game.name)) % ART_COLORS.length],
      }}
    >
      {showImage ? (
        <Box
          component="img"
          src={game.icon_url}
          alt=""
          onError={() => setBroken(true)}
          sx={{ width: '100%', height: '100%', objectFit: 'cover' }}
        />
      ) : (
        initials(game.name)
      )}
    </Box>
  )
}

const searchSx = {
  '& .MuiOutlinedInput-root': {
    height: 38,
    py: '0 !important',
    borderRadius: '9px',
    fontSize: 14,
    bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.04)',
    border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.16)',
    transition: 'border-color 0.15s, box-shadow 0.15s',
    '&.Mui-focused': { borderColor: C.accent, boxShadow: '0 0 0 3px rgb(var(--fs-accent) / 0.25)' },
  },
  // A search box, not a dropdown: no open/close arrow.
  '& .MuiAutocomplete-popupIndicator': { display: 'none' },
}

/** One folder, and the subfolders listed with it (`children`) while they are shown. `nested` for one of those. */
function FolderRow({
  item,
  kind,
  editing,
  onEdit,
  onCancel,
  onLink,
  onMenu,
  onAlert,
  nested = false,
  subfolders = 0,
  open,
  onToggle,
  children,
}) {
  const count = item[kind.countKey] || 0
  const game = item.rule?.game
  const suggestion = !item.rule && item.suggested_game
  // On a phone, more than one button goes on a line of its own beneath the name.
  const stacked = Boolean(item.rule || suggestion || editing)

  return (
    <Box sx={{ borderTop: nested ? 0 : `1px solid ${C.rowBorder}`, '&:first-of-type': { borderTop: 0 } }}>
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: '12px 20px',
          flexWrap: 'wrap',
          p: nested ? '14px 20px 14px 18px' : '20px',
        }}
      >
        <Box
          sx={{
            flex: { xs: stacked ? '1 1 100%' : '1 1 0', sm: '1 1 160px' },
            minWidth: 0,
            display: 'flex',
            alignItems: 'flex-start',
            gap: '14px',
          }}
        >
          <FolderIcon size={nested ? 18 : 20} sx={{ color: C.faint, flexShrink: 0, mt: '1px' }} />
          <Box sx={{ minWidth: 0 }}>
            <Box sx={{ fontSize: 14, fontWeight: 600, lineHeight: 1.45, overflowWrap: 'anywhere' }}>
              {nested ? item.folder_path.split('/').pop() : item.folder_path}
            </Box>
            <Box sx={{ mt: '3px', fontSize: 12.5, lineHeight: 1.5, color: C.muted }}>
              {count} {kind.noun[count === 1 ? 0 : 1]}
              {item.inherited_game && ` · ${item.inherited_game.name}, inherited`}
              {subfolders > 0 && (
                <>
                  {' · '}
                  <Box
                    component="button"
                    type="button"
                    aria-expanded={open}
                    aria-label={`${subfolders} ${subfolders === 1 ? 'subfolder' : 'subfolders'} of ${item.folder_path}`}
                    onClick={onToggle}
                    sx={{
                      p: 0,
                      border: 0,
                      background: 'none',
                      font: 'inherit',
                      color: C.accent,
                      cursor: 'pointer',
                      '&:hover, &:focus-visible': { textDecoration: 'underline' },
                    }}
                  >
                    {open ? 'Hide' : 'Show'} {subfolders} {subfolders === 1 ? 'subfolder' : 'subfolders'}
                  </Box>
                </>
              )}
            </Box>
            {suggestion && !editing && (
              <Box sx={{ mt: '10px' }}>
                <Pill tone="warn">Suggested: {suggestion.name}</Pill>
              </Box>
            )}
          </Box>
        </Box>

        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: { xs: '10px', sm: '14px' },
            flex: editing ? { xs: '1 1 100%', sm: '1 1 300px' } : '0 1 auto',
            ml: { xs: stacked && !editing ? (nested ? '32px' : '34px') : 0, sm: 0 },
            minWidth: 0,
          }}
        >
          {editing ? (
            <Box sx={{ flex: 1, display: 'flex', gap: 1, alignItems: 'center' }}>
              <Box sx={{ position: 'relative', flex: 1 }}>
                <Box
                  component="svg"
                  viewBox="0 0 24 24"
                  aria-hidden="true"
                  sx={{
                    position: 'absolute',
                    left: 11,
                    top: 11,
                    zIndex: 1,
                    width: 16,
                    height: 16,
                    color: C.faint,
                    fill: 'none',
                    stroke: 'currentColor',
                    strokeWidth: 1.8,
                    strokeLinecap: 'round',
                    pointerEvents: 'none',
                  }}
                >
                  <circle cx="11" cy="11" r="6.5" />
                  <path d="m20 20-4-4" />
                </Box>
                <GameSearch
                  autoFocus
                  placeholder="Search for a game…"
                  onGameLinked={(picked) => onLink(item, picked)}
                  onError={() => onAlert({ open: true, type: 'error', message: 'Could not search for games.' })}
                  onWarning={(msg) => onAlert({ open: true, type: 'warning', message: msg })}
                  sx={{
                    ...searchSx,
                    '& .MuiOutlinedInput-root': { ...searchSx['& .MuiOutlinedInput-root'], pl: '34px !important' },
                  }}
                />
              </Box>
              <IconBtn aria-label="Cancel" onClick={onCancel}>
                <CloseIcon />
              </IconBtn>
            </Box>
          ) : game ? (
            <>
              <Box
                component="span"
                sx={{ display: 'inline-flex', alignItems: 'center', gap: '10px', fontSize: 13.5, fontWeight: 600 }}
              >
                <GameArt game={game} />
                {game.name}
              </Box>
              <SButton size="sm" variant="ghost" onClick={onEdit}>
                Change
              </SButton>
              <IconBtn aria-label={`More for ${item.folder_path}`} onClick={(e) => onMenu(e.currentTarget, item)}>
                <MoreIcon />
              </IconBtn>
            </>
          ) : item.rule ? (
            <>
              <Box component="span" sx={{ fontSize: 13, color: C.faint }}>
                Linked game was removed
              </Box>
              <SButton size="sm" variant="ghost" onClick={onEdit}>
                Change
              </SButton>
              <IconBtn aria-label={`More for ${item.folder_path}`} onClick={(e) => onMenu(e.currentTarget, item)}>
                <MoreIcon />
              </IconBtn>
            </>
          ) : item.inherited_game ? (
            <SButton size="sm" variant="ghost" onClick={onEdit}>
              Change
            </SButton>
          ) : suggestion ? (
            <>
              <SButton size="sm" variant="primary" onClick={() => onLink(item, suggestion)}>
                Apply
              </SButton>
              <SButton size="sm" variant="ghost" onClick={onEdit}>
                Other
              </SButton>
            </>
          ) : (
            <SButton size="sm" startIcon={<PlusIcon />} onClick={onEdit}>
              Link a game
            </SButton>
          )}
        </Box>
      </Box>

      {open && (
        <Box
          sx={{ ml: nested ? '26px' : '29px', mb: nested ? '6px' : '16px', borderLeft: `1px solid ${C.rowBorder}` }}
        >
          {children}
        </Box>
      )}
    </Box>
  )
}

export default function FolderRulesPane({ videoRules, imageRules, reload, onAlert }) {
  const [media, setMedia] = React.useState('videos')
  const [editing, setEditing] = React.useState(null)
  const [menu, setMenu] = React.useState(null)
  const [opened, setOpened] = React.useState({})
  const kind = KINDS[media]
  const items = media === 'videos' ? videoRules : imageRules

  // A folder with a rule is listed under "Linked", however deep it is. The rest are listed beneath
  // the folder they are in, unless rules further down already cover all there is in them.
  const linked = items.filter((i) => i.rule)
  const needsGame = items.filter((i) => !i.rule && !i.parent && i.uncovered > 0)
  const beneath = (folder) =>
    items.filter((i) => i.parent === folder.folder_path && !i.rule && (i.inherited_game || i.uncovered > 0))
  const suggestions = items.filter((i) => !i.rule && i.suggested_game).length
  const unlinked = needsGame.filter((i) => !i.suggested_game).length
  const hasSuggestion = (folder) => beneath(folder).some((i) => i.suggested_game || hasSuggestion(i))

  const switchMedia = (value) => {
    setMedia(value)
    setEditing(null)
    setOpened({})
  }

  const link = async (item, game) => {
    try {
      await kind.create(item.folder_path, game.id)
      // It may have been open only for the suggestion that is now taken.
      if (item.parent) setOpened((now) => ({ ...now, [item.parent]: true }))
      await reload()
      setEditing(null)
      onAlert({ open: true, type: 'success', message: `${item.folder_path} is linked to ${game.name}.` })
    } catch (err) {
      onAlert({ open: true, type: 'error', message: err.response?.data?.error || 'Could not link that folder.' })
    }
  }

  const remove = async (untag) => {
    const item = menu?.item
    setMenu(null)
    if (!item?.rule) return
    try {
      await kind.remove(item.rule.id, untag)
      await reload()
      onAlert({
        open: true,
        type: 'success',
        message: untag ? `Rule removed and its ${kind.noun[1]} untagged.` : 'Rule removed.',
      })
    } catch (err) {
      onAlert({ open: true, type: 'error', message: err.response?.data?.error || 'Could not remove that rule.' })
    }
  }

  const rowProps = (item) => ({
    item,
    kind,
    editing: editing === item.folder_path,
    onEdit: () => setEditing(item.folder_path),
    onCancel: () => setEditing(null),
    onLink: link,
    onMenu: (anchor, it) => setMenu({ anchor, item: it }),
    onAlert,
  })

  // A folder's row, with its subfolders' in it while they are shown: from the start when one has a suggestion.
  const row = (item, nested = false) => {
    const inside = beneath(item)
    const open = inside.length > 0 && (opened[item.folder_path] ?? hasSuggestion(item))
    return (
      <FolderRow
        key={item.folder_path}
        {...rowProps(item)}
        nested={nested}
        subfolders={inside.length}
        open={open}
        onToggle={() => setOpened((now) => ({ ...now, [item.folder_path]: !open }))}
      >
        {open && inside.map((i) => row(i, true))}
      </FolderRow>
    )
  }

  return (
    <SettingsPage
      title="Folder rules"
      description="Link a folder to a game, so everything in it is tagged automatically, subfolders included. A subfolder can have a game of its own, which then counts instead. Fireshare suggests a game when most of what's in a folder already has it."
    >
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1.5, flexWrap: 'wrap' }}>
        <Segmented
          label="Media type"
          value={media}
          onChange={switchMedia}
          options={[
            { value: 'videos', label: 'Videos', icon: <VideoIcon />, count: videoRules.filter((i) => !i.parent).length },
            { value: 'images', label: 'Images', icon: <ImageIcon />, count: imageRules.filter((i) => !i.parent).length },
          ]}
        />
        <Box sx={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
          {linked.length > 0 && <Pill tone="on">{linked.length} linked</Pill>}
          {suggestions > 0 && (
            <Pill tone="warn">
              {suggestions} {suggestions === 1 ? 'suggestion' : 'suggestions'}
            </Pill>
          )}
          {unlinked > 0 && <Pill tone="off">{unlinked} not linked</Pill>}
        </Box>
      </Box>

      {items.length === 0 && (
        <SettingsCard sx={{ p: '28px 20px', textAlign: 'center' }}>
          <Box sx={{ fontSize: 14, fontWeight: 600 }}>No folders yet</Box>
          <Box sx={{ mt: '4px', fontSize: 13, color: C.muted }}>
            {media === 'videos' ? 'Videos' : 'Images'} in a folder inside your library show up here, ready to link to a
            game.
          </Box>
        </SettingsCard>
      )}

      {needsGame.length > 0 && (
        <SettingsSection title="Needs a game">
          <SettingsCard>{needsGame.map((item) => row(item))}</SettingsCard>
        </SettingsSection>
      )}

      {linked.length > 0 && (
        <SettingsSection title="Linked">
          <SettingsCard>{linked.map((item) => row(item))}</SettingsCard>
        </SettingsSection>
      )}

      <Menu
        anchorEl={menu?.anchor}
        open={Boolean(menu)}
        onClose={() => setMenu(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        slotProps={{ paper: { sx: menuPaperSx } }}
      >
        <MenuItem onClick={() => remove(false)} sx={menuItemSx(false)}>
          <UnlinkIcon />
          Remove rule
        </MenuItem>
        <MenuItem onClick={() => remove(true)} sx={menuItemSx(true)}>
          <TrashIcon />
          Remove rule and untag its {kind.noun[1]}
        </MenuItem>
      </Menu>
    </SettingsPage>
  )
}
