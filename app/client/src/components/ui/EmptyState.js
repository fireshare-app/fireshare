import React from 'react'
import { Link as RouterLink } from 'react-router-dom'
import { Box, Button, Typography } from '@mui/material'
import SearchOffIcon from '@mui/icons-material/SearchOff'

// Every "nothing here" moment in the app goes through this one component, so a
// new library, a search with no hits and a missing page all read the same way:
// an icon in a ringed tile, a short title that says what is missing, one or two
// sentences on how things get here, and at most two actions.
//
// variant="page" is a framed panel for when a whole page has nothing to show.
// variant="inline" drops the frame and scales down, for a list or table inside
// a page that already has its own chrome.
//
// `names` gives each part a class name (`<names>-title`), for where people may write their own CSS.

const SIZES = {
  page: { tile: 64, icon: 30, title: 18, body: 14, py: { xs: 7, sm: 9 }, gap: 2.5, maxWidth: 460 },
  inline: { tile: 48, icon: 22, title: 15, body: 13, py: 5, gap: 2, maxWidth: 380 },
}

const actionBaseSx = {
  height: 38,
  px: 2,
  borderRadius: '8px',
  fontWeight: 600,
  fontSize: 14,
  whiteSpace: 'nowrap',
  textTransform: 'none',
}

// The same blue as the toolbar's own primary buttons (New Collection, New Tag).
const primarySx = {
  ...actionBaseSx,
  color: 'white',
  bgcolor: 'rgb(var(--fs-accent))',
  '&:hover': { bgcolor: 'rgb(var(--fs-button-hover))' },
}

const secondarySx = {
  ...actionBaseSx,
  color: 'rgb(var(--fs-text) / 0.851)',
  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.18)',
  bgcolor: 'transparent',
  '&:hover': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.349)', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.039)' },
}

function Action({ action, primary, className }) {
  if (!action) return null
  const { label, icon: Icon, onClick, to, href, disabled } = action
  const linkProps = to ? { component: RouterLink, to } : href ? { href } : {}
  return (
    <Button
      className={className}
      variant={primary ? 'contained' : 'outlined'}
      startIcon={Icon ? <Icon /> : undefined}
      onClick={onClick}
      disabled={disabled}
      sx={primary ? primarySx : secondarySx}
      {...linkProps}
    >
      {label}
    </Button>
  )
}

function IconTile({ icon: Icon, size, className }) {
  const ring = (inset, alpha) => ({
    content: '""',
    position: 'absolute',
    inset: -inset,
    borderRadius: '50%',
    border: `1px solid rgb(var(--fs-tint, var(--fs-text)) / ${alpha})`,
    pointerEvents: 'none',
  })
  return (
    <Box
      aria-hidden
      className={className}
      sx={{
        position: 'relative',
        width: size.tile,
        height: size.tile,
        flexShrink: 0,
        borderRadius: '50%',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background: 'linear-gradient(180deg, rgb(var(--fs-tint, var(--fs-text)) / 0.09) 0%, rgb(var(--fs-tint, var(--fs-text)) / 0.03) 100%)',
        border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.12)',
        boxShadow: 'inset 0 1px 0 rgb(var(--fs-tint, var(--fs-text)) / 0.06)',
        '&::before': ring(size.tile * 0.22, 0.08),
        '&::after': ring(size.tile * 0.5, 0.045),
        mb: 1,
      }}
    >
      {Icon && <Icon sx={{ fontSize: size.icon, color: 'rgb(var(--fs-soft))' }} />}
    </Box>
  )
}

export default function EmptyState({
  icon = SearchOffIcon,
  title,
  description,
  primaryAction,
  secondaryAction,
  variant = 'page',
  framed = variant === 'page',
  names,
  sx,
}) {
  const size = SIZES[variant] || SIZES.page
  const name = (part) => (names ? `${names}-${part}` : undefined)
  return (
    <Box
      role="status"
      className={name('body')}
      sx={{
        position: 'relative',
        overflow: 'hidden',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        textAlign: 'center',
        gap: size.gap,
        py: size.py,
        px: 3,
        width: '100%',
        ...(framed && {
          border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
          borderRadius: '16px',
          // A faint light from above, centred on the icon, gives the panel depth
          // without competing with the content around it.
          background:
            'radial-gradient(ellipse 60% 70% at 50% 0%, rgb(var(--fs-accent) / 0.07) 0%, rgb(var(--fs-accent) / 0) 70%), var(--fs-shade, rgba(0, 0, 0, 0.22))',
        }),
        ...sx,
      }}
    >
      <IconTile icon={icon} size={size} className={name('icon')} />
      <Box className={name('text')} sx={{ maxWidth: size.maxWidth, display: 'flex', flexDirection: 'column', gap: 0.75 }}>
        <Typography
          component="h2"
          className={name('title')}
          sx={{ m: 0, fontSize: size.title, fontWeight: 600, lineHeight: 1.35, color: 'var(--fs-ink, #F3F6F9)', letterSpacing: 0 }}
        >
          {title}
        </Typography>
        {description && (
          <Typography className={name('description')} sx={{ fontSize: size.body, lineHeight: 1.6, color: 'rgb(var(--fs-muted))', letterSpacing: 0 }}>
            {description}
          </Typography>
        )}
      </Box>
      {(primaryAction || secondaryAction) && (
        <Box className={name('actions')} sx={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'center', gap: 1.5, mt: 0.5 }}>
          <Action action={primaryAction} primary className={name('button')} />
          <Action action={secondaryAction} className={name('button')} />
        </Box>
      )}
    </Box>
  )
}

const truncate = (text, max = 40) => (text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text)

/** A search or filter that matched nothing: different from a page that has nothing at all. */
export function NoResults({ query, description, variant = 'page', sx }) {
  const q = (query || '').trim()
  return (
    <EmptyState
      icon={SearchOffIcon}
      variant={variant}
      sx={sx}
      title={q ? `No results for “${truncate(q)}”` : 'No matching results'}
      description={
        description ||
        (q ? 'Check the spelling or try a different search.' : 'Nothing matches the current filters. Try changing or clearing them.')
      }
    />
  )
}
