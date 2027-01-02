import React from 'react'
import { Box, useMediaQuery, useTheme } from '@mui/material'

const GAP = 12
// Between the sections of one that has them.
const SECTION_GAP = 32
// The narrowest a card gets beside others: what a wide one (MAX_RATIO) needs to fit its title
// on two lines, its details and its actions under the checkbox and the length.
export const CARD_WIDTH = 360
// Where there is room for two that are only a little narrower.
const TWO_COLUMNS = 560
// How close to the viewport, in pixels, a card is mounted.
const NEAR = 800

// The narrowest and widest a card gets, as width over height. A long scrolling screenshot
// would otherwise fill the page, and a very wide one leaves no room for its title.
const MIN_RATIO = 0.4
const MAX_RATIO = 2.2

export const clampRatio = (ratio) => Math.min(MAX_RATIO, Math.max(MIN_RATIO, ratio))

/** The shape of a video's or image's card: its own, or 16:9 while that isn't known. */
export const cardRatio = (info) => clampRatio(info?.width && info?.height ? info.width / info.height : 16 / 9)

// Columns are packed for a width in steps of this, or nearly every resize would move a card.
const WIDTH_STEP = 24

// An entry that is neither a video nor an image says its own shape, by the number of columns.
const itemRatio = (entry, columnCount) => entry.ratio?.(columnCount) ?? cardRatio(entry.item.info)
const itemKey = (entry) => entry.key ?? `${entry.type}:${entry.item.video_id || entry.item.image_id}`

/** What `el` scrolls in, or null for the window. An IntersectionObserver's margin reaches past
 * its root only, so looking ahead takes the element that scrolls as the root. */
export const scrollerOf = (el) => {
  let parent = el?.parentElement
  while (parent && !/auto|scroll/.test(getComputedStyle(parent).overflowY)) parent = parent.parentElement
  return parent && parent !== document.body && parent !== document.documentElement ? parent : null
}

/** What a card looks like before its picture is there. */
export const CARD_COLOR = 'rgb(var(--fs-lift))'

// Mounts its card once it comes within reach of the viewport. Until then a box of the
// card's shape holds its place, so the layout does not jump. With `unload` the card is
// dropped again once it is far out of view.
function LazyCard({ ratio, maxHeight, group, unload, scroller, children }) {
  const ref = React.useRef()
  const [active, setActive] = React.useState(false)

  // Those in view are there the first time the page is drawn. Found by the observer below,
  // which answers a frame or more later, they would all be seen to replace their boxes.
  React.useLayoutEffect(() => {
    const { top, bottom } = ref.current.getBoundingClientRect()
    if (top < window.innerHeight + NEAR && bottom > -NEAR) setActive(true)
  }, [])

  React.useEffect(() => {
    const el = ref.current
    if (!el || (active && !unload)) return
    // Dropped well past where it is mounted, however short the window, or a card in
    // between would come and go.
    const reach = active ? Math.max(window.innerHeight * 2, NEAR * 2) : NEAR
    const observer = new IntersectionObserver((entries) => setActive(entries[entries.length - 1].isIntersecting), {
      root: scroller.current,
      rootMargin: `${reach}px`,
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [active, unload, scroller])

  return (
    <Box
      ref={ref}
      data-group={group}
      sx={{
        position: 'relative',
        aspectRatio: active ? undefined : `${ratio}`,
        maxHeight: active ? undefined : maxHeight,
        borderRadius: { xs: 0, sm: '12px' },
        bgcolor: active ? undefined : CARD_COLOR,
      }}
    >
      {active && children}
    </Box>
  )
}

// One waterfall: every card in the shortest column so far. `headed`: the first is the heading of
// the others. A slim one has the next right under it, where there would be a hole.
const Columns = React.memo(({ items, headed, columnCount, columnWidth, minColumn, renderItem, unload, scroller }) => {
  const columns = React.useMemo(() => {
    // In column widths, so a resize that keeps the number of columns moves little or nothing.
    const gap = GAP / minColumn
    const heights = new Array(columnCount).fill(0)
    const cols = Array.from({ length: columnCount }, () => [])
    items.forEach((entry, i) => {
      let c = 0
      const underHeading = headed && i === 1 && cols[0][0].ratio > MAX_RATIO
      if (!underHeading) for (let k = 1; k < columnCount; k++) if (heights[k] < heights[c] - 0.01) c = k
      const ratio = itemRatio(entry, columnCount)
      cols[c].push({ entry, ratio })
      heights[c] += Math.min(1 / ratio, (entry.maxHeight ?? Infinity) / columnWidth) + gap
    })
    return cols
  }, [items, headed, columnCount, columnWidth, minColumn])

  return (
    <Box sx={{ display: 'flex', gap: `${GAP}px`, alignItems: 'flex-start', width: '100%' }}>
      {columns.map((column, index) => (
        <Box key={index} sx={{ display: 'flex', flexDirection: 'column', gap: `${GAP}px`, flex: '1 1 0', minWidth: 0 }}>
          {column.map(({ entry, ratio }) => (
            <LazyCard
              key={itemKey(entry)}
              ratio={ratio}
              maxHeight={entry.maxHeight}
              group={entry.group}
              unload={unload}
              scroller={scroller}
            >
              {renderItem(entry, columnCount)}
            </LazyCard>
          ))}
        </Box>
      ))}
    </Box>
  )
})

/** The items of each group that follow each other, as [{ key, items }]. */
const sectionsOf = (items) => {
  const sections = []
  items.forEach((entry) => {
    const key = entry.group ?? 'all'
    if (sections[sections.length - 1]?.key !== key) sections.push({ key, items: [] })
    sections[sections.length - 1].items.push(entry)
  })
  return sections
}

/**
 * Cards in columns, each at its own shape. Every card drops into the shortest column so
 * far, ties going to the leftmost: a run of equal 16:9 videos reads left to right like a
 * grid, while tall videos and photos of any shape still pack tightly.
 *
 * items: [{ type: 'video' | 'image', item }], memoized, as listMedia makes them. Anything else
 * among them brings a `key` and ratio(columnCount), and may have a `maxHeight` in pixels.
 * `group`: which cards belong together, for Spotlight and for `sectioned`.
 * minColumn: the narrowest a column may be. A phone gets one full-width column, and a tablet
 * never fewer than two.
 * renderItem: (entry, columnCount) => the card. Memoized, or every card is drawn again whenever
 * the page is.
 * onColumns: told the number of columns, before they are seen.
 * unload: drop cards far out of view, for long lists of pictures.
 * sectioned: each group is a waterfall of its own, under the one before it, and its first entry
 * is its heading. Without groups it is one waterfall as ever.
 */
const Waterfall = React.memo((props) => {
  const { items, minColumn = CARD_WIDTH, renderItem, onColumns, unload = false, sectioned = false } = props
  const ref = React.useRef()
  const scroller = React.useRef(null)
  const [width, setWidth] = React.useState(0)
  const theme = useTheme()
  const isMobile = useMediaQuery(theme.breakpoints.down('sm'))

  React.useLayoutEffect(() => {
    const el = ref.current
    scroller.current = scrollerOf(el)
    setWidth(el.clientWidth)
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width) setWidth(entry.contentRect.width)
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const columnCount = isMobile
    ? 1
    : Math.max(width < TWO_COLUMNS ? 1 : 2, Math.floor((width + GAP) / (minColumn + GAP)))

  React.useLayoutEffect(() => {
    if (width > 0) onColumns?.(columnCount)
  }, [width, columnCount, onColumns])

  const columnWidth = Math.ceil((width - GAP * (columnCount - 1)) / columnCount / WIDTH_STEP) * WIDTH_STEP

  const sections = React.useMemo(() => (sectioned ? sectionsOf(items) : [{ key: 'all', items }]), [items, sectioned])

  return (
    <Box
      ref={ref}
      sx={{
        display: 'flex',
        flexDirection: 'column',
        gap: `${columnCount === 1 ? GAP : SECTION_GAP}px`,
        width: '100%',
      }}
    >
      {width > 0 &&
        sections.map((section) => (
          <Columns
            key={section.key}
            items={section.items}
            headed={sectioned}
            columnCount={columnCount}
            columnWidth={columnWidth}
            minColumn={minColumn}
            renderItem={renderItem}
            unload={unload}
            scroller={scroller}
          />
        ))}
    </Box>
  )
})

export default Waterfall
