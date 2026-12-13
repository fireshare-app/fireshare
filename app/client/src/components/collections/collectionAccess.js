import PublicIcon from '@mui/icons-material/Public'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import LockIcon from '@mui/icons-material/Lock'
import GroupIcon from '@mui/icons-material/Group'
import { getUrl } from '../../common/utils'

// The four ways a collection can be opened. Exactly one applies; the server
// enforces the same (see COLLECTION_ACCESS_MODES in models.py).
export const ACCESS_MODES = [
  {
    value: 'public',
    label: 'Public',
    Icon: PublicIcon,
    description: 'Listed for everyone. Anyone can watch.',
  },
  {
    value: 'private',
    label: 'Private',
    Icon: VisibilityOffIcon,
    description: 'Hidden from the list for anyone who can’t see private media. Anyone with the link can watch.',
  },
  {
    value: 'password',
    label: 'Password',
    Icon: LockIcon,
    description: 'Listed with a lock. Visitors need the password; signed-in accounts don’t.',
  },
  {
    value: 'users',
    label: 'Users only',
    Icon: GroupIcon,
    description: 'Only signed-in accounts: everyone with an account, or the people you pick.',
  },
]

export const accessMode = (value) => ACCESS_MODES.find((m) => m.value === value) || ACCESS_MODES[1]

export const accessLabel = (collection) => {
  if (collection?.access === 'users') {
    return collection.audience === 'specific' ? 'Selected users' : 'All users'
  }
  return accessMode(collection?.access).label
}

export const collectionThumbnailUrl = (collection) =>
  collection?.thumbnail_url ? `${getUrl()}${collection.thumbnail_url}` : null

// A stable gradient for a collection with no picture yet, so empty collections
// don't all look identical.
export const placeholderGradient = (seed = '') => {
  let hash = 0
  for (let i = 0; i < seed.length; i++) hash = (hash * 31 + seed.charCodeAt(i)) | 0
  const hue = Math.abs(hash) % 360
  return `linear-gradient(135deg, hsl(${hue}, 55%, 28%) 0%, hsl(${(hue + 40) % 360}, 60%, 14%) 100%)`
}

export const pluralVideos = (count) => `${count ?? 0} video${count === 1 ? '' : 's'}`
