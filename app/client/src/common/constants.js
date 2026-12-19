export const SORT_OPTIONS = [
  { value: 'newest', label: 'Newest' },
  { value: 'oldest', label: 'Oldest' },
  { value: 'most_views', label: ' ↓ Views' },
  { value: 'least_views', label: '↑ Views' },
  { value: 'name_asc', label: 'Name A→Z' },
  { value: 'name_desc', label: 'Name Z→A' },
]
export const PRIVACY_OPTIONS = [
  { value: 'all', label: 'All' },
  { value: 'public', label: 'Public' },
  { value: 'private', label: 'Private' },
]
// The Videos page's Game filter: videos by whether they have a game, and whether
// one is suggested for them.
export const GAME_FILTER_OPTIONS = [
  { value: 'all', label: 'Any game' },
  { value: 'suggested', label: 'Suggested' },
  { value: 'no_game', label: 'No game' },
  { value: 'unmatched', label: 'No suggestion' },
]

export const AUTH_REQUIRED_PAGES = ['/', '/settings']

// Widths for the toolbar filter selects, shared by the videos and images pages
// so the two cannot drift apart. Sized from the longest option label plus
// react-select's own chrome (36px indicator, 8px value padding, 2px border):
// the sort labels need ~121px and the privacy labels ~93px, so the sm sizes
// never truncate. The xs sizes trade a little ellipsis on the two longest sort
// labels for a narrower control on small screens.
export const SORT_SELECT_WIDTH = { xs: 112, sm: 124 }
export const PRIVACY_SELECT_WIDTH = { xs: 92, sm: 96 }
// The longest game filter label, "No suggestion", needs ~135px.
export const GAME_SELECT_WIDTH = { xs: 128, sm: 140 }
// The tag filter shows "Tags", one tag's name or "3 tags", plus a clear button.
export const TAG_SELECT_WIDTH = { xs: 112, sm: 152 }

// The shortest password the server accepts (PASSWORD_MIN_LENGTH in
// app/server/fireshare/permissions.py). The password forms check it before sending.
export const PASSWORD_MIN_LENGTH = 8

// What the upload file pickers offer, matching what the server accepts
// (SUPPORTED_FILE_EXTENSIONS and util.SUPPORTED_IMAGE_EXTENSIONS). Extensions are
// listed because .mov and .m4v have no MIME type every browser agrees on.
// The video types the server takes (constants.SUPPORTED_FILE_TYPES on the server).
export const VIDEO_EXTENSIONS = ['.mp4', '.m4v', '.mov', '.webm']
export const ACCEPTED_VIDEO_TYPES = '.mp4,.m4v,.mov,.webm,video/mp4,video/webm,video/quicktime,video/x-m4v'

/** Why the server would refuse a video file of this name, or null when it takes it. */
export const unsupportedVideoReason = (name) => {
  const ext = (name || '').toLowerCase().match(/\.[^.]+$/)?.[0] || ''
  if (VIDEO_EXTENSIONS.includes(ext)) return null
  if (ext === '.mkv') {
    return 'MKV files aren’t supported. Remux it to MP4 first (in OBS: File → Remux Recordings), which keeps its quality.'
  }
  return `${ext ? `${ext.slice(1).toUpperCase()} files aren’t` : 'That file isn’t'} supported. Upload MP4, M4V, MOV or WebM.`
}
export const ACCEPTED_IMAGE_TYPES =
  '.jpg,.jpeg,.png,.webp,.gif,.avif,image/jpeg,image/png,image/webp,image/gif,image/avif'
