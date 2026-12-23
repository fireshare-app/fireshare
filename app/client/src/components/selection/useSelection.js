import React from 'react'

/**
 * Selecting several cards on a page, the same way on every page that offers it:
 * a card's checkbox starts it, then a click anywhere on a card adds or removes it,
 * and shift-click does the same for every card since the last one.
 *
 * keys: every card's key, in the order the page shows them.
 */
const useSelection = (keys) => {
  const [active, setActive] = React.useState(false)
  const [selected, setSelected] = React.useState(() => new Set())
  // The last card clicked, which a shift-click selects from.
  const anchorRef = React.useRef(null)
  const keysRef = React.useRef(keys)
  keysRef.current = keys

  const toggle = React.useCallback((key, shiftKey = false) => {
    const order = keysRef.current
    const anchor = anchorRef.current
    anchorRef.current = key
    setActive(true)
    setSelected((prev) => {
      const next = new Set(prev)
      const from = order.indexOf(anchor)
      const to = order.indexOf(key)
      if (shiftKey && anchor !== key && from !== -1 && to !== -1) {
        // The whole range follows the last card clicked, so shift-click extends a
        // deselection as well as a selection.
        const range = order.slice(Math.min(from, to), Math.max(from, to) + 1)
        range.forEach((k) => (prev.has(anchor) ? next.add(k) : next.delete(k)))
      } else if (next.has(key)) {
        next.delete(key)
      } else {
        next.add(key)
      }
      return next
    })
  }, [])

  const start = React.useCallback(() => setActive(true), [])

  const stop = React.useCallback(() => {
    setActive(false)
    setSelected(new Set())
    anchorRef.current = null
  }, [])

  const select = React.useCallback((some) => {
    setSelected(new Set(some))
    anchorRef.current = null
  }, [])

  const allSelected = keys.length > 0 && selected.size === keys.length && keys.every((k) => selected.has(k))
  const toggleAll = () => select(allSelected ? [] : keys)

  return { active, selected, allSelected, toggle, toggleAll, select, start, stop }
}

const mediaKey = (type, id) => `${type}:${id}`
export const mediaId = ({ type, item }) => (type === 'video' ? item.video_id : item.image_id)
const keyOf = (media) => mediaKey(media.type, mediaId(media))

const idsOf = (selected, type) =>
  new Set([...selected].filter((key) => key.startsWith(`${type}:`)).map((key) => key.slice(type.length + 1)))

/**
 * useSelection for videos and images, alone or mixed.
 *
 * media: [{ type: 'video' | 'image', item }] in the order the page shows them, memoized.
 */
export const useMediaSelection = (media) => {
  const keys = React.useMemo(() => media.map(keyOf), [media])
  const selection = useSelection(keys)
  const { selected, toggle, select } = selection
  return {
    ...selection,
    videoIds: React.useMemo(() => idsOf(selected, 'video'), [selected]),
    imageIds: React.useMemo(() => idsOf(selected, 'image'), [selected]),
    toggleVideo: React.useCallback((id, shiftKey) => toggle(mediaKey('video', id), shiftKey), [toggle]),
    toggleImage: React.useCallback((id, shiftKey) => toggle(mediaKey('image', id), shiftKey), [toggle]),
    // items: [{ type, id }]
    selectItems: React.useCallback((items) => select(items.map((i) => mediaKey(i.type, i.id))), [select]),
  }
}

export default useSelection
