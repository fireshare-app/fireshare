import React from 'react'
import { Link } from 'react-router-dom'
import ArrowBackIcon from '@mui/icons-material/ArrowBack'
import LinkIcon from '@mui/icons-material/Link'
import SkipNextIcon from '@mui/icons-material/SkipNext'
import SkipPreviousIcon from '@mui/icons-material/SkipPrevious'
import { plural } from '../../common/trash'
import useStartAtTop from '../../common/useStartAtTop'
import { IconBtn, SButton, SettingSwitch } from '../settings/SettingsUI'
import UploaderMention from '../user/UploaderMention'
import CollectionComments from './CollectionComments'
import CollectionPlayer from './CollectionPlayer'
import { formatVideoDate } from './CollectionVideoRow'
import { pluralVideos } from './collectionAccess'
import './collection.css'

const THEATER_KEY = 'fireshare_collection_theater'

const typing = (el) => el?.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el?.tagName)

/** Whether the player has the whole width, which this browser remembers, as VideoJSPlayer
 * takes it. T switches it too, where the page has the room for its button. */
function useTheater(pageRef) {
  const [on, setOn] = React.useState(() => localStorage.getItem(THEATER_KEY) === 'true')
  const toggle = React.useCallback(
    () =>
      setOn((was) => {
        try {
          localStorage.setItem(THEATER_KEY, String(!was))
        } catch {}
        return !was
      }),
    [],
  )
  React.useEffect(() => {
    const onKey = (e) => {
      if (e.key.toLowerCase() !== 't' || e.ctrlKey || e.metaKey || e.altKey || e.repeat || typing(e.target)) return
      // A dialog or a menu is over the page.
      if (e.target.closest?.('[role=dialog],[role=menu]')) return
      const button = pageRef.current?.querySelector('.theater-button')
      if (button && getComputedStyle(button).display !== 'none') toggle()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [pageRef, toggle])
  return React.useMemo(() => ({ on, toggle }), [on, toggle])
}

/**
 * A video of the collection playing, with what is said about it there under it, and the rest
 * of the collection beside it. On a page too narrow for that the list and the comments share
 * the place under the player, as tabs.
 */
export default function CollectionWatch({
  collection,
  video,
  prev,
  next,
  position,
  playable,
  watchedCount,
  uiConfig,
  unlocked,
  authenticated,
  serverWatch,
  onUnlocked,
  onEnded,
  onPlay,
  onCopyLink,
  autoplay,
  onAutoplay,
  comments,
  onCount,
  controls,
  list,
}) {
  useStartAtTop()
  const pageRef = React.useRef(null)
  const player = React.useRef(null)
  const theater = useTheater(pageRef)
  const [tab, setTab] = React.useState('videos')
  const { uuid } = collection
  const talk = unlocked && comments !== null

  // A video picked from the list under the player starts with the player scrolled away.
  const toTop = React.useCallback(() => pageRef.current?.closest('main')?.scrollTo({ top: 0, behavior: 'smooth' }), [])
  const firstId = React.useRef(video.id)
  React.useEffect(() => {
    if (firstId.current !== video.id) toTop()
    firstId.current = null
  }, [video.id, toTop])

  const seek = React.useCallback(
    (seconds) => {
      player.current?.seek?.(seconds)
      player.current?.play?.()
      toTop()
    },
    [toTop],
  )

  const date = formatVideoDate(video)
  const step = (to, name, Icon) => (
    <SButton
      size="sm"
      disabled={!to}
      title={to ? `${name}: ${to.info?.title || 'Untitled'}` : undefined}
      onClick={() => onPlay(to.id)}
      {...(name === 'Next' ? { endIcon: <Icon /> } : { startIcon: <Icon /> })}
      sx={{ height: 32 }}
    >
      {name}
    </SButton>
  )

  return (
    <div ref={pageRef} className={theater.on ? 'cl-watch theater' : 'cl-watch'} data-tab={talk ? tab : 'videos'}>
      <CollectionPlayer
        key={video.id}
        uuid={uuid}
        video={video}
        uiConfig={uiConfig}
        unlocked={unlocked}
        authenticated={authenticated}
        serverWatch={serverWatch}
        onUnlocked={onUnlocked}
        onEnded={onEnded}
        handle={player}
        theater={theater}
      />

      <div className="cl-info">
        <h1>{video.info?.title || 'Untitled'}</h1>
        <div className="under">
          <div className="cl-facts">
            <span>{plural(video.view_count ?? 0, 'view')}</span>
            {date && <span>{date}</span>}
            {video.uploader && (
              <span>
                <UploaderMention uploader={video.uploader} size={20} sx={{ verticalAlign: 'middle' }} />
              </span>
            )}
          </div>
          <div>
            {step(prev, 'Previous', SkipPreviousIcon)}
            {step(next, 'Next', SkipNextIcon)}
            {/* A link to this video in the collection, which opens for whoever can open the
              collection: never the video's own link, which would open it for anyone. */}
            <SButton size="sm" startIcon={<LinkIcon />} onClick={onCopyLink} sx={{ height: 32 }}>
              Copy link
            </SButton>
          </div>
        </div>
        {video.info?.description && <p className="cl-desc">{video.info.description}</p>}
      </div>

      {talk && (
        <div className="cl-tabs" role="tablist">
          {[
            ['videos', pluralVideos(playable.length)],
            ['comments', comments ? plural(comments, 'comment') : 'Comments'],
          ].map(([name, label]) => (
            <button key={name} type="button" role="tab" aria-selected={tab === name} onClick={() => setTab(name)}>
              {label}
            </button>
          ))}
        </div>
      )}

      <section className="cl-side" aria-label="Videos in this collection">
        <div className="head">
          <IconBtn
            component={Link}
            to={{ search: '' }}
            aria-label="Back to the collection"
            title="Back to the collection"
          >
            <ArrowBackIcon />
          </IconBtn>
          <Link className="to" to={{ search: '' }}>
            <b>{collection.title}</b>
            <small>
              {position ? `${position} of ${playable.length}` : pluralVideos(playable.length)}
              {watchedCount > 0 && ` · ${watchedCount} watched`}
            </small>
          </Link>
          <label>
            Autoplay
            <SettingSwitch checked={autoplay} onChange={onAutoplay} label="Autoplay" />
          </label>
        </div>
        {controls()}
        {list}
      </section>

      {talk && (
        <CollectionComments key={`comments-${video.id}`} uuid={uuid} video={video} onSeek={seek} onCount={onCount} />
      )}
    </div>
  )
}
