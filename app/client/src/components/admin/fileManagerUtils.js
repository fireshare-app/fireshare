// What the video and image File Managers share: sorting, the bulk-rename
// operations, and the table's cell styles.
import { uploaderSortKey } from '../../common/utils'

// The rows of one folder sorted by a column. Images have no duration, so they
// are never sorted by it.
export function sortFiles(files, column, dir) {
  const sorted = [...files]
  const mul = dir === 'asc' ? 1 : -1
  switch (column) {
    case 'name':
      return sorted.sort((a, b) => mul * (a.title || a.filename).localeCompare(b.title || b.filename))
    case 'size':
      return sorted.sort((a, b) => mul * ((a.size || 0) - (b.size || 0)))
    case 'total_size':
      return sorted.sort(
        (a, b) => mul * ((a.size || 0) + (a.derived_size || 0) - ((b.size || 0) + (b.derived_size || 0))),
      )
    case 'duration':
      return sorted.sort((a, b) => mul * ((a.duration || 0) - (b.duration || 0)))
    case 'uploader':
      return sorted.sort((a, b) => mul * uploaderSortKey(a.uploader).localeCompare(uploaderSortKey(b.uploader)))
    case 'date':
      return sorted.sort((a, b) => mul * (new Date(a.created_at || 0) - new Date(b.created_at || 0)))
    default:
      return sorted
  }
}

export const headCellSx = {
  color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))',
  fontSize: 11,
  fontWeight: 700,
  letterSpacing: '0.05em',
  textTransform: 'uppercase',
  borderBottom: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.094)',
  bgcolor: 'rgb(var(--fs-inset))',
  py: 1.25,
  whiteSpace: 'nowrap',
}

export const bodyCellSx = {
  borderBottom: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
  py: 0.75,
  fontSize: 13,
  color: 'rgb(var(--fs-text) / 0.8)',
}

export const folderRowSx = {
  bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.024)',
  borderTop: '2px solid rgb(var(--fs-tint, var(--fs-text)) / 0.118)',
  '&:first-of-type': { borderTop: 'none' },
}

export function smartClean(title) {
  let result = title || ''
  // Replace non-alphanumeric characters (except spaces) with spaces to split tokens
  result = result.replace(/[^a-zA-Z0-9 ]/g, ' ')
  // Collapse multiple spaces and trim
  result = result.replace(/\s+/g, ' ').trim()
  // Split into tokens, then strip all leading and trailing purely-numeric tokens
  // e.g. "2024 01 15 Warzone Clip" → strip "2024", "01", "15" from front
  // but "Warzone 2 Clip" keeps "2" because it's not at the boundary
  let tokens = result.split(' ')
  while (tokens.length > 0 && /^\d+$/.test(tokens[0])) tokens.shift()
  while (tokens.length > 0 && /^\d+$/.test(tokens[tokens.length - 1])) tokens.pop()
  result = tokens.join(' ').trim()
  // Title case: capitalize first letter of each word
  result = result.replace(/\b\w/g, (c) => c.toUpperCase())
  return result
}

export const RENAME_OPERATIONS = [
  { value: 'find_replace', label: 'Find & Replace' },
  { value: 'strip_prefix', label: 'Strip Prefix' },
  { value: 'strip_suffix', label: 'Strip Suffix' },
  { value: 'smart_clean', label: 'Smart Clean' },
]

export function applyRenameOperation(title, op, find, replace, prefix, suffix) {
  let result = title || ''
  if (op === 'find_replace') {
    if (find) result = result.split(find).join(replace || '')
  } else if (op === 'strip_prefix') {
    if (prefix && result.startsWith(prefix)) result = result.slice(prefix.length)
  } else if (op === 'strip_suffix') {
    if (suffix && result.endsWith(suffix)) result = result.slice(0, -suffix.length)
  } else if (op === 'smart_clean') {
    result = smartClean(result)
  }
  return result
}

// "1 file", "3 files".
export const countOf = (n, noun) => `${n} ${noun}${n !== 1 ? 's' : ''}`
