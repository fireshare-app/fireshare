import React from 'react'
import { Box, ButtonBase, IconButton, Skeleton, Typography } from '@mui/material'
import LinkIcon from '@mui/icons-material/Link'
import VisibilityIcon from '@mui/icons-material/Visibility'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import MoreVertIcon from '@mui/icons-material/MoreVert'
import EditIcon from '@mui/icons-material/Edit'
import CheckIcon from '@mui/icons-material/Check'
import CloseIcon from '@mui/icons-material/Close'
import UploaderMention from '../user/UploaderMention'
import CardMenu from './CardMenu'
import SelectionCheckbox from './SelectionCheckbox'
import { CARD_COLOR } from './Waterfall'

const APP_ORIGIN = window.location.origin

// Phones and tablets can't hover, so they get the ⋮ button beside the title instead of
// the row of actions.
const NO_HOVER = '@media (hover: none)'

const ellipsis = { overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', minWidth: 0 }

const iconButtonSx = {
  width: 32,
  height: 32,
  borderRadius: '8px',
  color: 'rgb(var(--fs-bright))',
  '&:hover': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.141)', color: 'rgb(var(--fs-text))' },
}

/** "Feb 12", or "Mar 2022" for a date in another year, to fit beside a game's name. */
const shortDate = (date) =>
  date.toLocaleDateString(
    'en-US',
    date.getFullYear() === new Date().getFullYear()
      ? { month: 'short', day: 'numeric' }
      : { month: 'short', year: 'numeric' },
  )

/** A small dark label on the picture: a length, "Private", "Password", "Photo". */
export const CardChip = ({ Icon, color = 'rgb(var(--fs-text))', children }) => (
  <Box
    sx={{
      display: 'inline-flex',
      alignItems: 'center',
      gap: '5px',
      height: 24,
      px: '8px',
      borderRadius: '6px',
      bgcolor: '#000000CC',
      color,
      fontSize: 12,
      fontWeight: 600,
      lineHeight: 1,
      fontVariantNumeric: 'tabular-nums',
    }}
  >
    {Icon && <Icon sx={{ fontSize: 15 }} />}
    {children}
  </Box>
)

// The game found for a video, asked about where the game's name will go.
const GameSuggestion = ({ name, iconUrl, busy, onAccept, onReject }) => (
  <Box
    sx={{
      display: 'inline-flex',
      alignItems: 'center',
      gap: '6px',
      minWidth: 0,
      height: 26,
      pl: '6px',
      pr: '2px',
      border: '1px dashed rgb(var(--fs-link))',
      borderRadius: '7px',
      bgcolor: 'rgb(var(--fs-void) / 0.502)',
      color: 'rgb(var(--fs-ice))',
      pointerEvents: 'auto',
      '& button': { width: 24, height: 22, borderRadius: '5px', flexShrink: 0, '&:hover': { bgcolor: 'rgb(var(--fs-accent) / 0.322)' } },
      [NO_HOVER]: { height: 36, '& button': { width: 36, height: 32 } },
    }}
  >
    {iconUrl && (
      <img
        src={iconUrl}
        alt=""
        style={{ width: 16, height: 16, borderRadius: 4, objectFit: 'cover', flexShrink: 0 }}
      />
    )}
    <Box component="span" title={`Is this ${name}?`} sx={ellipsis}>
      {name}?
    </Box>
    <ButtonBase aria-label={`Yes, set the game to ${name}`} disabled={busy} onClick={onAccept}>
      <CheckIcon sx={{ fontSize: 16 }} />
    </ButtonBase>
    <ButtonBase aria-label="No, dismiss this suggestion" disabled={busy} onClick={onReject}>
      <CloseIcon sx={{ fontSize: 16 }} />
    </ButtonBase>
  </Box>
)

// The title while it is being renamed. Enter or leaving the box saves, Escape cancels.
const RenameField = ({ title, onDone }) => {
  const [draft, setDraft] = React.useState(title)
  const cancelled = React.useRef(false)
  return (
    <input
      autoFocus
      aria-label="Title"
      value={draft}
      onFocus={(e) => e.target.select()}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={() => onDone(cancelled.current ? null : draft)}
      onKeyDown={(e) => {
        if (e.key === 'Escape') cancelled.current = true
        if (e.key === 'Enter' || e.key === 'Escape') e.target.blur()
      }}
      style={{
        flex: 1,
        minWidth: 0,
        pointerEvents: 'auto',
        background: '#000000B3',
        border: '1px solid rgb(var(--fs-link))',
        borderRadius: 6,
        outline: 'none',
        color: '#fff',
        font: 'inherit',
        fontSize: 16,
        fontWeight: 600,
        padding: '2px 6px',
      }}
    />
  )
}

/**
 * The card videos and images share. The picture is the whole card, at its own shape, with
 * the title and details over its foot. Hovering, or moving to it by keyboard, brings up
 * the actions.
 *
 * children: the picture, filling the card. covered: whether it hides all that is under it.
 * chips: labels for the top right corner. badge: anything else over the picture.
 * suggestion: { name, iconUrl, busy, onAccept, onReject }, a game to ask about.
 * onRename: given, the menu's Rename (menuItems sets `rename`) edits the title in place.
 */
const MediaCard = ({
  title,
  ratio,
  covered,
  children,
  chips,
  badge,
  game,
  suggestion,
  viewCount,
  date,
  uploader,
  privateView,
  authenticated,
  onOpen,
  shareUrl,
  onCopy,
  onTogglePrivacy,
  onEdit,
  onRename,
  menuItems,
  editMode,
  selected,
  onSelect,
  onMouseEnter,
  onMouseLeave,
  cardRef,
}) => {
  const [menuAnchorEl, setMenuAnchorEl] = React.useState(null)
  const [renaming, setRenaming] = React.useState(false)
  // The URL of a game icon that didn't load: not every game has one.
  const [failedIcon, setFailedIcon] = React.useState(null)

  // Made with the first look at the menu, and kept for it to close.
  const menuMade = React.useRef(false)
  if (menuAnchorEl) menuMade.current = true

  const openMenu = (e) => setMenuAnchorEl(e.currentTarget)
  const when = date ? new Date(date) : null
  const gameHref = game?.steamgriddb_id ? `${APP_ORIGIN}/games/${game.steamgriddb_id}` : undefined
  const showActions = { gridTemplateRows: '1fr', opacity: 1 }

  return (
    <Box
      ref={cardRef}
      className="on-media"
      onMouseEnter={onMouseEnter}
      onMouseLeave={onMouseLeave}
      data-open={Boolean(menuAnchorEl)}
      sx={{
        position: 'relative',
        isolation: 'isolate',
        width: '100%',
        aspectRatio: `${ratio}`,
        borderRadius: { xs: 0, sm: '12px' },
        overflow: 'hidden',
        bgcolor: CARD_COLOR,
        color: 'rgb(var(--fs-text))',
        '& .card-title': { WebkitLineClamp: '1' },
        '@media (hover: hover)': {
          '&:hover .card-actions': showActions,
          '&:hover .card-title': { WebkitLineClamp: '2' },
        },
        // Apart from the rule above, which a browser without :has() would drop with it.
        '&:has(:focus-visible) .card-actions': showActions,
        '&[data-open="true"] .card-actions': showActions,
      }}
    >
      {/* Gone once it can't be seen: it would go on moving behind every card on the page. */}
      {!covered && (
        <Skeleton
          variant="rectangular"
          animation="wave"
          sx={{ position: 'absolute', inset: 0, height: 'auto', bgcolor: 'transparent' }}
        />
      )}
      {children}

      {/* Over the picture and under everything else, so the whole card opens it. */}
      <ButtonBase
        aria-label={editMode ? `${selected ? 'Deselect' : 'Select'} ${title}` : `Open ${title}`}
        onClick={(e) => (editMode ? onSelect?.(e.shiftKey) : onOpen())}
        onMouseDown={(e) => {
          // Shift-click must not select the text between two cards, nor a middle click
          // start scrolling the page.
          if ((editMode && e.shiftKey) || e.button === 1) e.preventDefault()
        }}
        onAuxClick={(e) => {
          if (e.button === 1 && !editMode) window.open(shareUrl, '_blank')
        }}
        sx={{
          position: 'absolute',
          inset: 0,
          zIndex: 1,
          borderRadius: 'inherit',
          '&.Mui-focusVisible': { boxShadow: 'inset 0 0 0 3px rgb(var(--fs-link))' },
        }}
      />

      {!editMode && badge}

      <Box
        className="card-chips"
        sx={{ position: 'absolute', top: 8, right: 8, zIndex: 2, display: 'flex', gap: '4px', pointerEvents: 'none' }}
      >
        {privateView && (
          <CardChip Icon={VisibilityOffIcon} color="var(--fs-bad, #FFB4AB)">
            Private
          </CardChip>
        )}
        {chips}
      </Box>

      <SelectionCheckbox editMode={editMode} selected={selected} onToggle={onSelect} />

      <Box
        className="card-foot"
        sx={{
          position: 'absolute',
          left: 0,
          right: 0,
          bottom: 0,
          zIndex: 2,
          px: '12px',
          pt: '30px',
          pb: '10px',
          background: 'linear-gradient(to top, rgb(var(--fs-void) / 0.922) 0, rgb(var(--fs-void) / 0.62) 58%, rgb(var(--fs-void) / 0) 100%)',
          // A click between the controls opens the card.
          pointerEvents: 'none',
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'flex-end', gap: '4px', minHeight: 21 }}>
          {renaming ? (
            <RenameField
              title={title}
              onDone={(name) => {
                setRenaming(false)
                if (name !== null) onRename(name)
              }}
            />
          ) : (
            <Typography
              className="card-title"
              component="h3"
              sx={{
                m: 0,
                flex: 1,
                minWidth: 0,
                fontSize: 16,
                fontWeight: 600,
                lineHeight: '21px',
                display: '-webkit-box',
                WebkitBoxOrient: 'vertical',
                overflow: 'hidden',
                overflowWrap: 'anywhere',
              }}
            >
              {title}
            </Typography>
          )}
          {!editMode && (
            <IconButton
              aria-label="More actions"
              onClick={openMenu}
              sx={{
                display: 'none',
                [NO_HOVER]: { display: 'inline-flex' },
                width: 44,
                height: 44,
                m: '-12px -10px -12px 0',
                color: 'rgb(var(--fs-text))',
                pointerEvents: 'auto',
              }}
            >
              <MoreVertIcon sx={{ fontSize: 22 }} />
            </IconButton>
          )}
        </Box>

        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            minHeight: 24,
            mt: '3px',
            fontSize: 13,
            color: 'rgb(var(--fs-bright))',
            '& a': { pointerEvents: 'auto' },
          }}
        >
          {game ? (
            <Box
              component={gameHref ? 'a' : 'span'}
              href={gameHref}
              title={game.name}
              sx={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '7px',
                minWidth: 0,
                color: 'rgb(var(--fs-text))',
                textDecoration: 'none',
                ...(gameHref && { '&:hover': { color: 'rgb(var(--fs-pale))', textDecoration: 'underline' } }),
              }}
            >
              {game.icon_url && game.icon_url !== failedIcon && (
                <img
                  src={game.icon_url}
                  alt=""
                  onError={() => setFailedIcon(game.icon_url)}
                  style={{ width: 18, height: 18, objectFit: 'contain', flexShrink: 0 }}
                />
              )}
              <Box component="span" sx={ellipsis}>
                {game.name}
              </Box>
            </Box>
          ) : (
            suggestion && !editMode && <GameSuggestion {...suggestion} />
          )}
          <Box
            component="span"
            title={`${viewCount.toLocaleString()} ${viewCount === 1 ? 'view' : 'views'}`}
            sx={{ display: 'inline-flex', alignItems: 'center', gap: '4px', flexShrink: 0 }}
          >
            <VisibilityIcon aria-label="Views" sx={{ fontSize: 15 }} />
            {viewCount.toLocaleString()}
          </Box>
          {when && (
            <Box
              component="time"
              dateTime={date}
              title={when.toLocaleDateString('en-US', { dateStyle: 'long' })}
              sx={{ flexShrink: 0 }}
            >
              {shortDate(when)}
            </Box>
          )}
          <UploaderMention uploader={uploader} size={22} showName={false} sx={{ ml: 'auto', flexShrink: 0 }} />
        </Box>

        {!editMode && (
          <Box
            className="card-actions"
            sx={{
              display: 'grid',
              gridTemplateRows: '0fr',
              opacity: 0,
              transition: 'grid-template-rows 0.2s ease-out, opacity 0.15s',
              '@media (prefers-reduced-motion: reduce)': { transition: 'none' },
              [NO_HOVER]: { display: 'none' },
            }}
          >
            <Box sx={{ overflow: 'hidden', minHeight: 0 }}>
              <Box
                sx={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '2px',
                  pt: '8px',
                  '& button': { pointerEvents: 'auto' },
                }}
              >
                <ButtonBase
                  onClick={onCopy}
                  sx={{
                    gap: '7px',
                    height: 32,
                    pl: '10px',
                    pr: '12px',
                    mr: 'auto',
                    borderRadius: '8px',
                    bgcolor: 'rgb(var(--fs-text))',
                    color: 'rgb(var(--fs-panel))',
                    fontFamily: 'inherit',
                    fontSize: 13,
                    fontWeight: 600,
                    '&:hover': { bgcolor: 'rgb(var(--fs-ice))' },
                    '&.Mui-focusVisible': { boxShadow: 'inset 0 0 0 2px rgb(var(--fs-button))' },
                  }}
                >
                  <LinkIcon sx={{ fontSize: 18 }} />
                  Copy link
                </ButtonBase>
                {authenticated && (
                  <>
                    <IconButton
                      aria-label={privateView ? 'Make public' : 'Make private'}
                      title={privateView ? 'Make public' : 'Make private'}
                      onClick={onTogglePrivacy}
                      sx={{ ...iconButtonSx, ...(privateView && { color: 'var(--fs-bad, #FFB4AB)' }) }}
                    >
                      {privateView ? (
                        <VisibilityOffIcon sx={{ fontSize: 19 }} />
                      ) : (
                        <VisibilityIcon sx={{ fontSize: 19 }} />
                      )}
                    </IconButton>
                    <IconButton aria-label="Edit details" title="Edit details" onClick={onEdit} sx={iconButtonSx}>
                      <EditIcon sx={{ fontSize: 18 }} />
                    </IconButton>
                  </>
                )}
                <IconButton aria-label="More actions" title="More actions" onClick={openMenu} sx={iconButtonSx}>
                  <MoreVertIcon sx={{ fontSize: 20 }} />
                </IconButton>
              </Box>
            </Box>
          </Box>
        )}
      </Box>

      {selected && (
        <Box
          sx={{
            position: 'absolute',
            inset: 0,
            zIndex: 3,
            border: '3px solid rgb(var(--fs-accent))',
            borderRadius: 'inherit',
            pointerEvents: 'none',
          }}
        />
      )}

      {menuMade.current && (
        <CardMenu
          anchorEl={menuAnchorEl}
          onClose={() => setMenuAnchorEl(null)}
          authenticated={authenticated}
          // Renaming starts once the menu has closed and given its button the focus back,
          // which would otherwise take it from the title and end the renaming.
          items={menuItems.map((item) =>
            item.rename ? { ...item, onClick: () => setTimeout(() => setRenaming(true)) } : item,
          )}
        />
      )}
    </Box>
  )
}

export default MediaCard
