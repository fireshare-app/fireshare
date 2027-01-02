import React from 'react'
import Box from '@mui/material/Box'

// The stroke icons the Settings pages use, drawn on a 24px grid at a 1.8 stroke so
// they read as one set. Each takes `size` (px) and `sx`; colour follows the text.
const icon = (displayName, paths) => {
  const Icon = ({ size = 18, sx, ...rest }) => (
    <Box
      component="svg"
      viewBox="0 0 24 24"
      aria-hidden="true"
      focusable="false"
      sx={{
        width: size,
        height: size,
        flexShrink: 0,
        fill: 'none',
        stroke: 'currentColor',
        strokeWidth: 1.8,
        strokeLinecap: 'round',
        strokeLinejoin: 'round',
        ...sx,
      }}
      {...rest}
    >
      {paths}
    </Box>
  )
  Icon.displayName = displayName
  return Icon
}

export const SlidersIcon = icon(
  'SlidersIcon',
  <>
    <path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1" />
    <circle cx="15" cy="6" r="2" />
    <circle cx="9" cy="12" r="2" />
    <circle cx="17" cy="18" r="2" />
  </>,
)
export const UsersIcon = icon(
  'UsersIcon',
  <>
    <circle cx="9" cy="8" r="3.5" />
    <path d="M2.5 20c.6-3.6 3.2-5.5 6.5-5.5s5.9 1.9 6.5 5.5M16 4.8a3.3 3.3 0 0 1 0 6.4M18.5 14.8c1.7.7 2.8 2.4 3 5.2" />
  </>,
)
export const UserPlusIcon = icon(
  'UserPlusIcon',
  <>
    <circle cx="10" cy="8" r="3.5" />
    <path d="M3.5 20c.6-3.6 3.2-5.5 6.5-5.5 1.6 0 3 .4 4.1 1.2M19 14v6M16 17h6" />
  </>,
)
export const PanelLeftIcon = icon(
  'PanelLeftIcon',
  <>
    <rect x="3" y="4" width="18" height="16" rx="3" />
    <path d="M9 4v16" />
  </>,
)
export const BroadcastIcon = icon(
  'BroadcastIcon',
  <>
    <circle cx="12" cy="12" r="2" />
    <path d="M8.5 8.5a5 5 0 0 0 0 7M15.5 8.5a5 5 0 0 1 0 7M5.6 5.6a9 9 0 0 0 0 12.8M18.4 5.6a9 9 0 0 1 0 12.8" />
  </>,
)
export const PaletteIcon = icon(
  'PaletteIcon',
  <path d="M12 3.5a8.5 8.5 0 0 0 0 17c1.3 0 1.9-.9 1.9-1.8 0-1.3-1-1.5-1-2.6 0-.9.7-1.6 1.7-1.6h2.2c2.1 0 3.7-1.5 3.7-3.7C20.5 6.6 16.7 3.5 12 3.5zM7.5 12h.01M9.3 8h.01M14.3 7.5h.01" />,
)
export const PlugIcon = icon('PlugIcon', <path d="M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0V8zM12 17v4" />)
export const PlayCircleIcon = icon(
  'PlayCircleIcon',
  <>
    <circle cx="12" cy="12" r="9" />
    <path d="M10 8.8v6.4l5.2-3.2z" />
  </>,
)
export const LayersIcon = icon(
  'LayersIcon',
  <>
    <path d="M12 3 3 8l9 5 9-5-9-5z" />
    <path d="m3 13 9 5 9-5" />
  </>,
)
export const FolderIcon = icon(
  'FolderIcon',
  <path d="M3 7.5A2.5 2.5 0 0 1 5.5 5H9l2 2h7.5A2.5 2.5 0 0 1 21 9.5v8a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 17.5z" />,
)
export const FolderMoveIcon = icon(
  'FolderMoveIcon',
  <>
    <path d="M3 7.5A2.5 2.5 0 0 1 5.5 5H9l2 2h7.5A2.5 2.5 0 0 1 21 9.5v8a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 17.5z" />
    <path d="M9 13.5h6M12 10.5l3 3-3 3" />
  </>,
)
export const WrenchIcon = icon(
  'WrenchIcon',
  <path d="M14.7 6.3a4 4 0 0 0-5.4 5.2l-5.8 5.8a1.8 1.8 0 0 0 2.5 2.5l5.8-5.8a4 4 0 0 0 5.2-5.4l-2.6 2.6-2.3-.4-.4-2.3z" />,
)
export const ShieldIcon = icon(
  'ShieldIcon',
  <path d="M12 3 4.5 6v5.5c0 4.6 3.1 8.3 7.5 9.5 4.4-1.2 7.5-4.9 7.5-9.5V6z" />,
)
export const ShieldCheckIcon = icon(
  'ShieldCheckIcon',
  <>
    <path d="M12 3 4.5 6v5.5c0 4.6 3.1 8.3 7.5 9.5 4.4-1.2 7.5-4.9 7.5-9.5V6z" />
    <path d="m9 12 2 2 4-4" />
  </>,
)
export const ShieldOffIcon = icon(
  'ShieldOffIcon',
  <path d="M12 3 4.5 6v5.5c0 4.6 3.1 8.3 7.5 9.5 4.4-1.2 7.5-4.9 7.5-9.5V6zM4 4l16 16" />,
)
export const TerminalIcon = icon(
  'TerminalIcon',
  <>
    <rect x="3" y="4" width="18" height="16" rx="3" />
    <path d="m7 9 3 3-3 3M13 15h4" />
  </>,
)
export const CompassIcon = icon(
  'CompassIcon',
  <>
    <circle cx="12" cy="12" r="9" />
    <path d="m15.5 8.5-2 5-5 2 2-5z" />
  </>,
)
export const GlobeIcon = icon(
  'GlobeIcon',
  <>
    <circle cx="12" cy="12" r="9" />
    <path d="M3 12h18M12 3c2.5 2.6 3.7 5.6 3.7 9s-1.2 6.4-3.7 9c-2.5-2.6-3.7-5.6-3.7-9S9.5 5.6 12 3z" />
  </>,
)
export const LockIcon = icon(
  'LockIcon',
  <>
    <rect x="5" y="10.5" width="14" height="10" rx="2.5" />
    <path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5" />
  </>,
)
export const CheckIcon = icon('CheckIcon', <path d="m5 12.5 4.5 4.5L19 7.5" />)
export const CheckCircleIcon = icon(
  'CheckCircleIcon',
  <>
    <circle cx="12" cy="12" r="8.5" />
    <path d="m8.5 12.5 2.5 2.5 4.5-5" />
  </>,
)
export const MessageIcon = icon(
  'MessageIcon',
  <>
    <path d="M5 5h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-7l-5 4v-4H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z" />
    <path d="M8.5 11h.01M12 11h.01M15.5 11h.01" />
  </>,
)
export const WebhookIcon = icon(
  'WebhookIcon',
  <path d="M9.5 7.5a3 3 0 1 1 5.2 2L12 14.5M6.5 13.5a3 3 0 1 0 3 4.5h7M17 12.5a3 3 0 1 1-2 5.3" />,
)
export const GamepadIcon = icon(
  'GamepadIcon',
  <path d="M7 8h10a4 4 0 0 1 4 4v1.5a3.5 3.5 0 0 1-6.3 2.1L14 15h-4l-.7.6A3.5 3.5 0 0 1 3 13.5V12a4 4 0 0 1 4-4zM8 11v3M6.5 12.5h3M15.5 12h.01M17.5 13.5h.01" />,
)
export const SendIcon = icon('SendIcon', <path d="M21 3 10 14M21 3l-7 18-4-7-7-4z" />)
export const CopyIcon = icon(
  'CopyIcon',
  <>
    <rect x="8" y="8" width="12" height="12" rx="2" />
    <path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" />
  </>,
)
export const EyeIcon = icon(
  'EyeIcon',
  <>
    <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z" />
    <circle cx="12" cy="12" r="3" />
  </>,
)
export const EyeOffIcon = icon(
  'EyeOffIcon',
  <path d="M3 3l18 18M10.6 5.6c.5-.1.9-.1 1.4-.1 6 0 9.5 6.5 9.5 6.5a17 17 0 0 1-2.6 3.4M6.6 6.6C3.9 8.4 2.5 12 2.5 12S6 18.5 12 18.5c1.8 0 3.3-.5 4.6-1.3" />,
)
export const GripIcon = icon(
  'GripIcon',
  <>
    <circle cx="9" cy="6" r="1" />
    <circle cx="15" cy="6" r="1" />
    <circle cx="9" cy="12" r="1" />
    <circle cx="15" cy="12" r="1" />
    <circle cx="9" cy="18" r="1" />
    <circle cx="15" cy="18" r="1" />
  </>,
)
export const HomeIcon = icon('HomeIcon', <path d="M4 10.5 12 4l8 6.5V19a1 1 0 0 1-1 1h-4.5v-6h-5v6H5a1 1 0 0 1-1-1z" />)
export const VideoIcon = icon(
  'VideoIcon',
  <>
    <rect x="3" y="5" width="18" height="14" rx="3" />
    <path d="m10 9.5 4.5 2.5-4.5 2.5z" />
  </>,
)
export const ImageIcon = icon(
  'ImageIcon',
  <>
    <rect x="3" y="4" width="18" height="16" rx="3" />
    <circle cx="9" cy="10" r="1.8" />
    <path d="m21 16-5-5-9 9" />
  </>,
)
export const TagIcon = icon(
  'TagIcon',
  <>
    <path d="M3.5 12.2V4.5a1 1 0 0 1 1-1h7.7l8.3 8.3a1.5 1.5 0 0 1 0 2.1l-6.6 6.6a1.5 1.5 0 0 1-2.1 0z" />
    <circle cx="8" cy="8" r="1.2" />
  </>,
)
export const BookmarkIcon = icon('BookmarkIcon', <path d="M6 3.5h12a1 1 0 0 1 1 1V21l-7-4.5L5 21V4.5a1 1 0 0 1 1-1z" />)
export const InfoIcon = icon(
  'InfoIcon',
  <>
    <circle cx="12" cy="12" r="9" />
    <path d="M12 11v5M12 8h.01" />
  </>,
)
export const ChevronRightIcon = icon('ChevronRightIcon', <path d="m9 6 6 6-6 6" />)
export const ChevronLeftIcon = icon('ChevronLeftIcon', <path d="m15 6-6 6 6 6" />)
export const SearchIcon = icon(
  'SearchIcon',
  <>
    <circle cx="11" cy="11" r="6.5" />
    <path d="m20 20-4-4" />
  </>,
)
export const CloseIcon = icon('CloseIcon', <path d="M6 6l12 12M18 6 6 18" />)
export const PlusIcon = icon('PlusIcon', <path d="M12 5v14M5 12h14" />)
export const MoreIcon = icon(
  'MoreIcon',
  <>
    <circle cx="12" cy="5" r="1" />
    <circle cx="12" cy="12" r="1" />
    <circle cx="12" cy="19" r="1" />
  </>,
)
export const ExternalLinkIcon = icon(
  'ExternalLinkIcon',
  <path d="M14 4h6v6M20 4l-8 8M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4" />,
)
export const KeyIcon = icon(
  'KeyIcon',
  <>
    <circle cx="8" cy="15" r="4" />
    <path d="m11 12 9-9M17 6l3 3M15 8l2 2" />
  </>,
)
export const LinkIcon = icon(
  'LinkIcon',
  <path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1" />,
)
export const UnlinkIcon = icon(
  'UnlinkIcon',
  <path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1M4 4l3 3M17 17l3 3" />,
)
export const BanIcon = icon(
  'BanIcon',
  <>
    <circle cx="12" cy="12" r="8.5" />
    <path d="m6 6 12 12" />
  </>,
)
export const TrashIcon = icon('TrashIcon', <path d="M4 7h16M9 7V4.5h6V7M6.5 7l1 13h9l1-13" />)
export const WarningIcon = icon(
  'WarningIcon',
  <>
    <path d="M12 4 2.8 19.5h18.4z" />
    <path d="M12 10v4.5M12 17.2h.01" />
  </>,
)
export const CalendarIcon = icon(
  'CalendarIcon',
  <>
    <rect x="3.5" y="5" width="17" height="15" rx="2.5" />
    <path d="M3.5 10h17M8 3v4M16 3v4" />
  </>,
)
export const HistoryIcon = icon(
  'HistoryIcon',
  <>
    <path d="M20 12a8 8 0 1 1-2.3-5.7L20 8.5M20 4v4.5h-4.5" />
    <path d="M12 8v4l2.5 2" />
  </>,
)
export const RefreshIcon = icon('RefreshIcon', <path d="M20 12a8 8 0 1 1-2.3-5.7L20 8.5M20 4v4.5h-4.5" />)
export const SwapIcon = icon('SwapIcon', <path d="M4 8h12l-3-3M20 16H8l3 3" />)
export const DiskIcon = icon(
  'DiskIcon',
  <>
    <rect x="3.5" y="13" width="17" height="7" rx="2" />
    <path d="M4 14l2.6-8.2A2 2 0 0 1 8.5 4.5h7a2 2 0 0 1 1.9 1.3L20 14M7.5 16.5h.01M11 16.5h.01" />
  </>,
)
export const CloudUploadIcon = icon(
  'CloudUploadIcon',
  <>
    <path d="M7 18a4.5 4.5 0 0 1-.6-9A6 6 0 0 1 18 9.5a4 4 0 0 1-.5 8.5" />
    <path d="M12 12v7M9 16l3 3 3-3" />
  </>,
)
export const PhoneCheckIcon = icon(
  'PhoneCheckIcon',
  <>
    <rect x="6.5" y="2.5" width="11" height="19" rx="2.5" />
    <path d="M10.5 18.5h3" />
    <path d="m9.5 11 1.8 1.8 3.4-3.4" />
  </>,
)
export const UploadIcon = icon('UploadIcon', <path d="M12 16V4M7 9l5-5 5 5M5 20h14" />)
export const ClockIcon = icon(
  'ClockIcon',
  <>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M12 7.5V12l3 2" />
  </>,
)
export const PlayIcon = icon('PlayIcon', <path d="M7 5v14l11-7z" />)
export const StopIcon = icon('StopIcon', <rect x="6" y="6" width="12" height="12" rx="2" />)
export const RssIcon = icon(
  'RssIcon',
  <>
    <path d="M5 11a8 8 0 0 1 8 8M5 5a14 14 0 0 1 14 14" />
    <circle cx="6" cy="18" r="1" />
  </>,
)

export const FlameIcon = icon(
  'FlameIcon',
  <path d="M11.500 3c3 1.800 3.300 4.300 3 6.300.900-.300 1.500-1.200 1.800-2.300 1.800 1.900 2.700 4.200 2.700 6.500a7 7 0 0 1-14 0c0-4.300 5.800-5.500 6.500-10.500z" />,
)
export const BoltIcon = icon('BoltIcon', <path d="M13 3 5 13.5h6L10 21l9-11h-6.5z" />)

// An arc that spins: progress for a scan or test that is still running.
export const SpinnerIcon = ({ size = 16, sx }) => (
  <Box
    component="svg"
    viewBox="0 0 24 24"
    aria-hidden="true"
    sx={{
      width: size,
      height: size,
      flexShrink: 0,
      fill: 'none',
      stroke: 'currentColor',
      strokeWidth: 2,
      strokeLinecap: 'round',
      animation: 'fs-spin 0.9s linear infinite',
      '@keyframes fs-spin': { to: { transform: 'rotate(360deg)' } },
      ...sx,
    }}
  >
    <path d="M21 12a9 9 0 1 1-3-6.7" />
  </Box>
)
