import React from 'react'
import { Link } from 'react-router-dom'
import { Modal } from '@mui/material'
import { motion } from 'framer-motion'
import { cardPictureUrl } from '../cards/CardPicture'
import UserAvatar from '../user/UserAvatar'
import { useHover } from '../../common/movingPicture'
import { AlbumIcon, ChevronIcon, CloseIcon } from './icons'
import { aspectRatioOf, dateAndTime, isTall, partOfDay, plural, timeOf, timeSpan } from './mediaFacts'
import './mediaModal.css'

// The window that videos and images share, and the parts of its panel that both have.
// MediaViewer opens it; VideoModal and ImageModal fill it in.

export const labelSx = {
  fontSize: 11,
  color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))',
  textTransform: 'uppercase',
  letterSpacing: '0.08em',
  mb: 0.75,
}

export const inputSx = {
  '& .MuiOutlinedInput-root': {
    color: 'rgb(var(--fs-text))',
    bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
    borderRadius: '8px',
    '& fieldset': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.149)' },
    '&:hover fieldset': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.333)' },
    '&.Mui-focused fieldset': { borderColor: 'rgb(var(--fs-accent))' },
  },
  '& .MuiInputBase-input.Mui-disabled': {
    WebkitTextFillColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.85)',
  },
}

export const rowBoxSx = {
  display: 'flex',
  alignItems: 'center',
  gap: 1,
  bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.149)',
  borderRadius: '8px',
  px: 1.5,
  py: 1,
}

export default function MediaModalShell({ open, onClose, children }) {
  const moving = React.useRef(null)
  const handleClick = (e) => {
    // A click anywhere beside the window closes it.
    if (e.target === e.currentTarget || e.target === moving.current) onClose()
    // So does following a link in it: it can lead to the page underneath, or to one that is
    // drawn by the same view and would leave the window open over it.
    const link = e.currentTarget.contains(e.target) && e.target.closest('a[href]')
    const here = link && link.target !== '_blank' && !(e.metaKey || e.ctrlKey || e.shiftKey || e.altKey)
    if (here) onClose()
  }
  return (
    <Modal
      open={open}
      onClose={onClose}
      disableAutoFocus
      slotProps={{ backdrop: { sx: { backgroundColor: 'rgba(0, 0, 0, 0.7)' } } }}
    >
      <div className="mm-window" tabIndex={-1} onClick={handleClick}>
        <motion.div
          ref={moving}
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.3 }}
          style={{ display: 'flex', justifyContent: 'center', width: '100%' }}
        >
          {children}
        </motion.div>
      </div>
    </Modal>
  )
}

/** The window itself, sized for media of `info`'s shape. `panel` is a MediaPanel. */
export function MediaFrame({ label, info, stage, session, id, onVisit, panel }) {
  const tall = isTall(info)
  const below = Boolean(session && !tall)
  // The window makes room for a strip that comes after it has opened.
  const [late] = React.useState(!below)
  return (
    <div
      className={`mm${tall ? ' tall' : ''}${below ? ' stripped' : ''}${late ? ' late' : ''}`}
      role="dialog"
      aria-modal="true"
      aria-label={label}
      style={{ '--ar': aspectRatioOf(info) }}
    >
      <div className="left">
        <div className="stage">{stage}</div>
        {below && <SessionStrip session={session} id={id} onVisit={onVisit} />}
      </div>
      {panel}
    </div>
  )
}

/** The panel: `tabs` ([key, label, count]), or a `heading` in their place, then `children`,
 * then the row of actions. `extra` goes beside the close button. `waiting`: nothing can be done
 * with it yet. */
export function MediaPanel({ tabs, tab, onTab, heading, extra, onClose, children, actions, waiting = false }) {
  return (
    <aside className="panel" aria-label="Details">
      <div className="top">
        {heading ? (
          <span className="tab on" style={{ display: 'flex', alignItems: 'center' }}>
            {heading}
          </span>
        ) : (
          tabs.map(([key, name, count]) => (
            <button
              key={key}
              type="button"
              className={tab === key ? 'tab on' : 'tab'}
              aria-pressed={tab === key}
              onClick={() => onTab(key)}
            >
              {name}
              {count > 0 && ` ${count.toLocaleString()}`}
            </button>
          ))
        )}
        {extra}
        <button
          type="button"
          className={extra ? 'ib' : 'ib sp'}
          style={{ marginRight: 0 }}
          aria-label="Close"
          onClick={onClose}
        >
          <CloseIcon size={20} />
        </button>
      </div>
      {children}
      <div className="foot">
        <fieldset disabled={waiting}>{actions}</fieldset>
      </div>
    </aside>
  )
}

export const IconButton = ({ label, className = 'ib', children, ...rest }) => (
  <button type="button" className={className} aria-label={label} title={label} {...rest}>
    {children}
  </button>
)

/** Holds the place of something that is still loading. */
export const Waiting = ({ className = '', ...style }) => (
  <span className={`wait ${className}`} style={style} aria-hidden="true" />
)

/** The title, who it is from and when, the views, and the description. `waiting`: only the
 * title and the date are known yet. */
export function MediaHeading({ title, media, date, views, description, waiting = false }) {
  const { uploader, credited_to: creditedTo } = media
  const name = uploader && (uploader.name || uploader.username)
  const [overName, hover] = useHover()
  const when = date && dateAndTime(date)
  return (
    <div>
      <h2>{title || 'Untitled'}</h2>
      <div className="by" aria-busy={waiting || undefined}>
        {waiting && <Waiting width={24} height={24} borderRadius="50%" />}
        {waiting && <Waiting width={56} height={12} />}
        {uploader?.username && <UserAvatar user={uploader} size={24} radius="50%" play={overName} />}
        <span>
          {uploader?.username && <Link to={`/profile/${uploader.username}`} {...hover}>{name}</Link>}
          {uploader?.username && when && ', '}
          {when}
        </span>
        {creditedTo && <span>Posted by {creditedTo}</span>}
        {waiting ? (
          <Waiting className="sp" width={48} height={12} />
        ) : (
          <span className="sp">{plural(views ?? 0, 'view')}</span>
        )}
      </div>
      {description && <p className="desc">{description}</p>}
    </div>
  )
}

// A tile keeps the shape of what it opens, within reason.
const tileShape = (item) => Math.min(2.4, Math.max(9 / 16, aspectRatioOf(item)))

/** What else was recorded and captured around the same time, in order. Without `onVisit` it
 * only shows them. */
export function SessionStrip({ session, id, onVisit }) {
  const now = React.useRef(null)
  // Before it is drawn: the strip is made anew for each one that is gone on to.
  React.useLayoutEffect(() => {
    const tile = now.current
    const row = tile?.parentElement
    if (row) row.scrollLeft = tile.offsetLeft - row.offsetLeft - (row.clientWidth - tile.clientWidth) / 2
  }, [session, id])
  const heading = `Same ${partOfDay(session.from)}`
  return (
    <section className="eve" aria-label={heading}>
      <h3>
        {heading} <span>{timeSpan(session.from, session.to)}</span>
      </h3>
      <div className="tiles">
        {session.items.map((item) => {
          const current = item.id === id
          return (
            <button
              key={`${item.type}-${item.id}`}
              ref={current ? now : undefined}
              type="button"
              className={current ? 'tile now' : 'tile'}
              aria-current={current || undefined}
              aria-label={`${item.type === 'video' ? 'Video' : 'Image'}, ${item.title}, ${timeOf(item.at)}`}
              title={item.title}
              disabled={!onVisit && !current}
              onClick={() => !current && onVisit({ type: item.type, id: item.id })}
            >
              <span
                className="th"
                style={{
                  aspectRatio: tileShape(item),
                  backgroundImage: `url("${cardPictureUrl(item.type, item.id)}")`,
                }}
              />
              <span className="when">{timeOf(item.at)}</span>
            </button>
          )
        })}
      </div>
    </section>
  )
}

/** The game, with how much there is of it, leading to its page. */
export function GameCard({ game }) {
  if (!game) return null
  const linked = Boolean(game.steamgriddb_id) && game.listed !== false
  const counts = [game.videos && plural(game.videos, 'video'), game.images && plural(game.images, 'image')]
  // The first of these the server has: one that isn't there leaves the next to show.
  const art = [game.hero_url, game.banner_url].filter(Boolean).map((url) => `url("${url}")`)
  const inside = (
    <>
      <span className="art" style={{ backgroundImage: art.join(', ') || undefined }} />
      <span style={{ minWidth: 0 }}>
        <b className="t">{game.name}</b>
        {counts.some(Boolean) && <small>{counts.filter(Boolean).join(', ')}</small>}
      </span>
      {linked && (
        <span className="sp" style={{ display: 'inline-flex' }}>
          <ChevronIcon />
        </span>
      )}
    </>
  )
  return linked ? (
    <Link className="game" to={`/games/${game.steamgriddb_id}`}>
      {inside}
    </Link>
  ) : (
    <div className="game">{inside}</div>
  )
}

/** Its tags, and the collections it is in. */
export function Chips({ tags = [], collections = [] }) {
  if (!tags.length && !collections.length) return null
  return (
    <div className="chips">
      {tags.map((tag) => (
        <Link key={tag.id} to={`/tags/${tag.id}`}>
          <span className="t">#{tag.name.replace(/_/g, ' ')}</span>
        </Link>
      ))}
      {collections.map((c) => (
        <Link key={c.uuid} to={`/collections/${c.uuid}`} title={`In the collection ${c.title}`}>
          <AlbumIcon size={15} />
          <span className="t">{c.title}</span>
        </Link>
      ))}
    </div>
  )
}

/** Left and right go to the previous and next one on the page. */
export function useStepKeys(on, onStep) {
  React.useEffect(() => {
    if (!on) return undefined
    const handler = (e) => {
      if (e.target.closest?.('input, textarea, select, [contenteditable="true"]')) return
      if (e.key === 'ArrowRight') onStep?.(1)
      if (e.key === 'ArrowLeft') onStep?.(-1)
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [on, onStep])
}
