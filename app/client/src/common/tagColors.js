// The colours a new tag starts with one of, and the ones the Tags page's colour
// picker suggests. The server gives one of the same to a tag made without a colour
// (server: api/tag.py TAG_COLORS).
export const TAG_COLORS = [
  '#E5484D',
  '#F76B15',
  '#FFB224',
  '#46A758',
  '#12A594',
  '#00A2C7',
  '#3E63DD',
  '#6E56CF',
  '#8E4EC6',
  '#D6409F',
  '#E93D82',
  '#978365',
]

// One of TAG_COLORS at random, from those no tag has yet while there are any.
export const randomTagColor = (tags = []) => {
  const used = new Set(tags.map((t) => (t.color || '').toUpperCase()))
  const unused = TAG_COLORS.filter((c) => !used.has(c))
  const from = unused.length ? unused : TAG_COLORS
  return from[Math.floor(Math.random() * from.length)]
}
