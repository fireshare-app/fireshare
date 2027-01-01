import React from 'react'
import { Link } from 'react-router-dom'
import { getCollectionPosterUrl, toHHMMSS } from '../../common/utils'
import { plural } from '../../common/trash'
import './collection.css'

// Drawn here and not taken from MUI: a list can have hundreds of rows.
const Dots = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <circle cx="12" cy="5.5" r="1.8" />
    <circle cx="12" cy="12" r="1.8" />
    <circle cx="12" cy="18.5" r="1.8" />
  </svg>
)
const Check = () => (
  <svg
    width="17"
    height="17"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2.4"
    strokeLinecap="round"
    strokeLinejoin="round"
    role="img"
    aria-label="Watched"
  >
    <path d="M5 12.5l4.5 4.5L19 7.5" />
  </svg>
)
const Lock = ({ size }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2.2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <rect x="5" y="10.5" width="14" height="9.5" rx="2" />
    <path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5" />
  </svg>
)
// Still: bars that move have the browser draw the whole page again at every refresh of the
// screen, for as long as it is open.
const Playing = () => (
  <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" role="img" aria-label="Now playing">
    <rect x="2" y="7" width="3" height="7" rx="1" />
    <rect x="6.5" y="2" width="3" height="12" rx="1" />
    <rect x="11" y="5" width="3" height="9" rx="1" />
  </svg>
)

export const videoDate = (video) => video.recorded_at || video.created_at

// Made once: making one costs more than the rest of a row.
const dateFormat = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric' })

export const formatVideoDate = (video) => {
  const iso = videoDate(video)
  const at = iso && new Date(iso)
  return at && !isNaN(at) ? dateFormat.format(at) : null
}

// "12 min left", "40 sec left": what remains of a video started but not finished.
export const formatRemaining = (seconds) => {
  if (!(seconds > 0)) return null
  if (seconds < 60) return `${Math.max(1, Math.round(seconds))} sec left`
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} min left`
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return rest ? `${hours} hr ${rest} min left` : `${hours} hr left`
}

/**
 * One video in a collection, in the list on its page and in the one with its player. `uuid`
 * is the collection's: the video is named by its `id` in the collection, never by its own id.
 *
 * `watched` and `fraction` are how far this viewer is with it (see getWatchState).
 *
 * `access` is the collection's. Those who manage it never need a video's own
 * password, so a lock badge tells them where visitors are still asked for one
 * (the server's `asks_password`).
 *
 * Kept as it is while nothing it is given changes, so give it nothing made anew for every
 * render: a click in a long list would draw all of it again.
 */
const CollectionVideoRow = React.memo(function CollectionVideoRow({
  uuid,
  video,
  index,
  comments = video.comment_count || 0,
  nowPlaying = false,
  watched = false,
  fraction = 0,
  onMenu,
  dragHandle = null,
  access,
}) {
  const [posterBroken, setPosterBroken] = React.useState(false)
  const info = video.info || {}
  const title = info.title || 'Untitled'
  const locked = info.has_password && !info.session_unlocked
  const gone = video.available === false
  const date = formatVideoDate(video)
  const far = watched ? 1 : fraction
  const remaining = !watched && far > 0 && info.duration > 0 ? formatRemaining(info.duration * (1 - far)) : null
  const look = [nowPlaying ? 'now' : watched && 'seen', gone && 'gone', dragHandle && 'held'].filter(Boolean)

  return (
    <div className={['cl-row', ...look].join(' ')} data-collection-video={video.id}>
      {dragHandle}
      <span className="cl-n">{nowPlaying ? <Playing /> : watched ? <Check /> : index + 1}</span>
      <div className="cl-pic">
        {!posterBroken && (
          <img
            src={getCollectionPosterUrl(uuid, video.id)}
            alt=""
            loading="lazy"
            decoding="async"
            draggable={false}
            onError={() => setPosterBroken(true)}
          />
        )}
        {locked && (
          <span className="lock" title="This video has its own password">
            <Lock size={22} />
          </span>
        )}
        {video.asks_password && !locked && (
          <span
            className="asks"
            onClick={(e) => e.currentTarget.closest('.cl-row').querySelector('.cl-open')?.click()}
            role="img"
            aria-label="Visitors need this video’s own password"
            title={
              access === 'password'
                ? 'Visitors still need this video’s own password. The collection’s password doesn’t open it, because whoever added it can’t edit it.'
                : 'Visitors need this video’s own password.'
            }
          >
            <Lock size={12} />
          </span>
        )}
        {info.duration > 0 && <span className={far > 0 ? 'len up' : 'len'}>{toHHMMSS(info.duration)}</span>}
        {far > 0 && (
          <span className="far">
            <i style={{ width: `${Math.round(far * 100)}%` }} />
          </span>
        )}
      </div>
      <div className="cl-words">
        {gone || dragHandle ? (
          <span className="cl-title">{title}</span>
        ) : (
          <Link
            className="cl-title cl-open"
            to={{ search: `?v=${encodeURIComponent(video.id)}` }}
            aria-current={nowPlaying || undefined}
          >
            {title}
          </Link>
        )}
        <div className="cl-meta">
          {date && <span>{date}</span>}
          <span>{plural(video.view_count ?? 0, 'view')}</span>
          {comments > 0 && <span>{plural(comments, 'comment')}</span>}
          {remaining && <span className="left">{remaining}</span>}
          {gone && <span className="warn">File missing</span>}
          {/* Made private after it was added, so this public collection keeps it from visitors. */}
          {video.withheld && <span className="warn">Made private, hidden from visitors</span>}
        </div>
        {info.description && <div className="cl-note">{info.description}</div>}
      </div>
      {onMenu && (
        <button
          type="button"
          className="cl-more"
          aria-label={`Options for ${title}`}
          aria-haspopup="menu"
          onClick={(e) => onMenu(e.currentTarget, video)}
        >
          <Dots />
        </button>
      )}
    </div>
  )
})

export default CollectionVideoRow
