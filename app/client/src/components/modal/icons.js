import React from 'react'

// The line icons of the video and image window.
const icon = (children) =>
  function Icon({ size = 18 }) {
    return (
      <svg
        aria-hidden="true"
        width={size}
        height={size}
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {children}
      </svg>
    )
  }

export const LinkIcon = icon(
  <>
    <path d="M10 14a4.5 4.5 0 0 0 6.4 0l3-3A4.5 4.5 0 0 0 13 4.6l-1 1" />
    <path d="M14 10a4.5 4.5 0 0 0-6.4 0l-3 3A4.5 4.5 0 0 0 11 19.4l1-1" />
  </>,
)
export const EyeIcon = icon(
  <>
    <path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z" />
    <circle cx="12" cy="12" r="2.8" />
  </>,
)
export const EyeOffIcon = icon(
  <>
    <path d="M4 4l16 16" />
    <path d="M9.5 5.8A10 10 0 0 1 12 5.5c6.4 0 10 6.5 10 6.5a17 17 0 0 1-3 3.7" />
    <path d="M6 7.5A16 16 0 0 0 2 12s3.6 6.5 10 6.5a10 10 0 0 0 4-.8" />
  </>,
)
export const PenIcon = icon(<path d="M4 20l1-4.5L16.5 4 20 7.5 8.5 19 4 20z" />)
export const CutIcon = icon(
  <>
    <circle cx="6" cy="6.5" r="2.5" />
    <circle cx="6" cy="17.5" r="2.5" />
    <path d="M8 8l12 9M8 16l12-9" />
  </>,
)
export const DownloadIcon = icon(<path d="M12 4v11M7 11l5 5 5-5M5 20h14" />)
export const CloseIcon = icon(<path d="M6 6l12 12M18 6L6 18" />)
export const ShareIcon = icon(<path d="M12 15V4M8 7.5l4-4 4 4M6 11.5H5V20h14v-8.5h-1" />)
export const ChevronIcon = icon(<path d="M9 6l6 6-6 6" />)
export const PlayIcon = icon(<path d="M8 5.5l11 6.5-11 6.5z" fill="currentColor" />)
export const CopyIcon = icon(
  <>
    <rect x="8.5" y="8.5" width="11.5" height="11.5" rx="2" />
    <path d="M15.5 8.5V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v7.5a2 2 0 0 0 2 2h2.5" />
  </>,
)
export const AlbumIcon = icon(
  <>
    <rect x="3" y="8" width="18" height="12" rx="2" />
    <path d="M6 4.5h12" />
  </>,
)
export const ZoomIcon = icon(
  <>
    <circle cx="11" cy="11" r="6.5" />
    <path d="M16 16l4.5 4.5M11 8.5v5M8.5 11h5" />
  </>,
)
