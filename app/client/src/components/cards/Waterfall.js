import React from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import { Box, useMediaQuery, useTheme } from '@mui/material'

const GAP = 12
// How close to the viewport, in pixels, a card is mounted.
const NEAR = 800

// The narrowest and widest a card gets, as width over height. A long scrolling screenshot
// would otherwise fill the page, and a very wide one leaves no room for its title.
const MIN_RATIO = 0.4
const MAX_RATIO = 2.2

export const clampRatio = (ratio) => Math.min(MAX_RATIO, Math.max(MIN_RATIO, ratio))

/** The shape of a video's or image's card: its own, or 16:9 while that isn't known. */
export const cardRatio = (info) => clampRatio(info?.width && info?.height ? info.width / info.height : 16 / 9)

const itemRatio = ({ item }) => cardRatio(item.info)

// Mounts its card once it comes within reach of the viewport. Until then a box of the
// card's shape holds its place, so the layout does not jump. With `unload` the card is
// dropped again once it is far out of view.
function LazyCard({ ratio, unload, children }) {
  const ref = React.useRef()
  const [active, setActive] = React.useState(false)
  const still = useReducedMotion()

  React.useEffect(() => {
    const el = ref.current
    if (!el || (active && !unload)) return
    // Dropped well past where it is mounted, however short the window, or a card in
    // between would come and go.
    const reach = active ? Math.max(window.innerHeight * 2, NEAR * 2) : NEAR
    const observer = new IntersectionObserver((entries) => setActive(entries[entries.length - 1].isIntersecting), {
      rootMargin: `${reach}px`,
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [active, unload])

  return (
    <Box
      ref={ref}
      sx={{
        aspectRatio: active ? undefined : `${ratio}`,
        borderRadius: { xs: 0, sm: '12px' },
        bgcolor: active ? 'transparent' : 'rgba(30, 60, 130, 0.12)',
      }}
    >
      {active && (
        <motion.div initial={still ? false : { opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.3 }}>
          {children}
        </motion.div>
      )}
    </Box>
  )
}

/**
 * Cards in columns, each at its own shape. Every card drops into the shortest column so
 * far, ties going to the leftmost: a run of equal 16:9 videos reads left to right like a
 * grid, while tall videos and photos of any shape still pack tightly.
 *
 * items: [{ type: 'video' | 'image', item }], memoized, as listMedia makes them.
 * minColumn: the narrowest a column may be. A phone gets one full-width column.
 * renderItem: ({ type, item }) => the card.
 * unload: drop cards far out of view, for long lists of pictures.
 */
const Waterfall = ({ items, minColumn = 300, renderItem, unload = false }) => {
  const ref = React.useRef()
  const [width, setWidth] = React.useState(0)
  const theme = useTheme()
  const isMobile = useMediaQuery(theme.breakpoints.down('sm'))

  React.useLayoutEffect(() => {
    const el = ref.current
    setWidth(el.clientWidth)
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width) setWidth(entry.contentRect.width)
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const columnCount = isMobile ? 1 : Math.max(1, Math.floor((width + GAP) / (minColumn + GAP)))

  const columns = React.useMemo(() => {
    // In column widths, so a resize that keeps the number of columns moves nothing.
    const gap = GAP / minColumn
    const heights = new Array(columnCount).fill(0)
    const cols = Array.from({ length: columnCount }, () => [])
    items.forEach((entry) => {
      let c = 0
      for (let k = 1; k < columnCount; k++) if (heights[k] < heights[c] - 0.01) c = k
      const ratio = itemRatio(entry)
      cols[c].push({ entry, ratio })
      heights[c] += 1 / ratio + gap
    })
    return cols
  }, [items, columnCount, minColumn])

  return (
    <Box ref={ref} sx={{ display: 'flex', gap: `${GAP}px`, alignItems: 'flex-start', width: '100%' }}>
      {width > 0 &&
        columns.map((column, index) => (
          <Box
            key={index}
            sx={{ display: 'flex', flexDirection: 'column', gap: `${GAP}px`, flex: '1 1 0', minWidth: 0 }}
          >
            {column.map(({ entry, ratio }) => (
              <LazyCard
                key={`${entry.type}:${entry.item.video_id || entry.item.image_id}`}
                ratio={ratio}
                unload={unload}
              >
                {renderItem(entry)}
              </LazyCard>
            ))}
          </Box>
        ))}
    </Box>
  )
}

export default Waterfall
