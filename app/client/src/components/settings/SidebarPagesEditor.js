import React from 'react'
import { Reorder, useDragControls } from 'framer-motion'
import Box from '@mui/material/Box'
import { SIDEBAR_PAGES } from '../../common/sidebarPages'
import { IconBtn, Pill, SETTINGS_COLORS as C } from './SettingsUI'
import {
  BookmarkIcon,
  EyeIcon,
  EyeOffIcon,
  FolderIcon,
  GamepadIcon,
  GripIcon,
  HomeIcon,
  ImageIcon,
  TagIcon,
  VideoIcon,
} from './settingsIcons'

export const PAGE_ICONS = {
  home: HomeIcon,
  videos: VideoIcon,
  images: ImageIcon,
  games: GamepadIcon,
  tags: TagIcon,
  folders: FolderIcon,
  collections: BookmarkIcon,
}

// The divider is itself a member of the reorderable list. It cannot be picked
// up, but rows dragged past it displace it like any other item, which is what
// makes "drop it below the line to hide it" work without a second list.
const DIVIDER = '__inactive__'
const PAGES_BY_KEY = Object.fromEntries(SIDEBAR_PAGES.map((p) => [p.key, p]))

// Hidden rows sit on the nested tint. It is solid here, not translucent, so a
// row picked up and carried over other rows doesn't show them through it.
const HIDDEN_BG = '#071423'

// Rows are picked up by their handle rather than anywhere on the row, so on a
// phone a finger on the label still scrolls the page and only the handle drags.
function PageRow({ page, enabled, landing, ruled, onToggle }) {
  const controls = useDragControls()
  const Icon = PAGE_ICONS[page.key]
  return (
    <Reorder.Item
      value={page.key}
      as="div"
      dragListener={false}
      dragControls={controls}
      whileDrag={{ boxShadow: '0 12px 28px rgba(0, 0, 0, 0.55)', zIndex: 2 }}
      style={{ position: 'relative' }}
    >
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: '12px',
          height: 52,
          pl: '6px',
          pr: '10px',
          borderTop: ruled ? `1px solid ${C.rowBorder}` : 0,
          bgcolor: enabled ? C.card : HIDDEN_BG,
          userSelect: 'none',
        }}
      >
        <Box
          role="button"
          aria-label={`Drag to reorder ${page.title}`}
          onPointerDown={(e) => controls.start(e)}
          sx={{
            display: 'grid',
            placeItems: 'center',
            width: 28,
            height: 36,
            color: '#6F7E8C',
            cursor: 'grab',
            touchAction: 'none',
            '&:hover': { color: C.muted },
            '&:active': { cursor: 'grabbing' },
          }}
        >
          <GripIcon size={18} />
        </Box>
        <Icon size={20} sx={{ color: enabled ? C.link : C.faint }} />
        <Box
          sx={{
            flex: 1,
            minWidth: 0,
            fontSize: 14,
            fontWeight: enabled ? 600 : 500,
            color: enabled ? '#fff' : C.muted,
          }}
        >
          {page.title}
        </Box>
        {landing && (
          <Pill tone="blue" dot={false}>
            Opens first
          </Pill>
        )}
        <IconBtn
          onClick={onToggle}
          title={enabled ? 'Hide from the sidebar' : 'Show in the sidebar'}
          aria-label={enabled ? `Hide ${page.title}` : `Show ${page.title} in the sidebar`}
        >
          {enabled ? <EyeIcon /> : <EyeOffIcon />}
        </IconBtn>
      </Box>
    </Reorder.Item>
  )
}

function DividerRow({ ruled, empty }) {
  return (
    <Reorder.Item value={DIVIDER} as="div" dragListener={false} style={{ position: 'relative' }}>
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: '10px',
          p: '12px 16px 8px',
          borderTop: ruled ? `1px solid ${C.rowBorder}` : 0,
          bgcolor: HIDDEN_BG,
        }}
      >
        <EyeOffIcon size={16} sx={{ color: C.faint }} />
        <Box
          component="span"
          sx={{ fontSize: 12, fontWeight: 700, letterSpacing: '0.08em', textTransform: 'uppercase', color: C.muted }}
        >
          Hidden from the sidebar
        </Box>
      </Box>
      {empty && (
        <Box
          sx={{
            height: 52,
            display: 'flex',
            alignItems: 'center',
            px: '16px',
            bgcolor: HIDDEN_BG,
            color: C.faint,
            fontSize: 13,
          }}
        >
          Drag a page here, or use its eye, to hide it.
        </Box>
      )}
    </Reorder.Item>
  )
}

/**
 * Drag-to-arrange editor for the sidebar's content pages, as one card of rows.
 * `pages` is the resolved [{ key, enabled }] list (see common/sidebarPages.js);
 * `onChange` receives the full list in its new order whenever a row is moved or
 * toggled.
 */
export default function SidebarPagesEditor({ pages, onChange, sx }) {
  const values = React.useMemo(() => {
    const active = pages.filter((p) => p.enabled).map((p) => p.key)
    const inactive = pages.filter((p) => !p.enabled).map((p) => p.key)
    return [...active, DIVIDER, ...inactive]
  }, [pages])
  const dividerAt = values.indexOf(DIVIDER)

  const emit = (nextValues) => {
    const at = nextValues.indexOf(DIVIDER)
    onChange(nextValues.filter((v) => v !== DIVIDER).map((key) => ({ key, enabled: nextValues.indexOf(key) < at })))
  }

  // The eye button is the no-drag route across the divider: a hidden page goes
  // back to the bottom of the shown group, a shown one to the top of the hidden.
  const toggle = (key) => {
    const without = values.filter((v) => v !== key)
    const at = without.indexOf(DIVIDER)
    const wasEnabled = values.indexOf(key) < dividerAt
    const insertAt = wasEnabled ? at + 1 : at
    emit([...without.slice(0, insertAt), key, ...without.slice(insertAt)])
  }

  return (
    <Reorder.Group axis="y" values={values} onReorder={emit} as="div" style={{ margin: 0, padding: 0 }}>
      <Box
        sx={{ bgcolor: C.card, border: `1px solid ${C.cardBorder}`, borderRadius: '14px', overflow: 'hidden', ...sx }}
      >
        {values.map((value, index) =>
          value === DIVIDER ? (
            <DividerRow key={value} ruled={index > 0} empty={index === values.length - 1} />
          ) : (
            <PageRow
              key={value}
              page={PAGES_BY_KEY[value]}
              enabled={index < dividerAt}
              landing={index === 0}
              ruled={index > 0 && values[index - 1] !== DIVIDER}
              onToggle={() => toggle(value)}
            />
          ),
        )}
      </Box>
    </Reorder.Group>
  )
}
