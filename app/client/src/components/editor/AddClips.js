import React from 'react'
import Dialog from './Dialog'
import Icon, { P } from './icons'
import EditorService from '../../services/EditorService'
import { getPosterUrl } from '../../common/utils'
import { MAX_SEGMENTS, fmtShort } from './editModel'

const SORTS = {
  newest: ['Newest', (a, b) => (b.date || '').localeCompare(a.date || '')],
  oldest: ['Oldest', (a, b) => (a.date || '').localeCompare(b.date || '')],
  longest: ['Longest', (a, b) => b.duration - a.duration],
}
const PAGE = 48

const day = (date) => (date ? new Date(date).toLocaleDateString(undefined, { month: 'short', day: 'numeric', ...(new Date(date).getFullYear() === new Date().getFullYear() ? {} : { year: 'numeric' }) }) : null)

/** Every word is in the title, the game, the uploader, or, after a #, a tag. */
const matches = (video, words) =>
  words.every((w) =>
    w.startsWith('#')
      ? video.tags.some((t) => t.toLowerCase().includes(w.slice(1)))
      : [video.title, video.game, video.uploader, ...video.tags].some((x) => (x || '').toLowerCase().includes(w)),
  )

/** Other videos of the library to add to the edit, in the order they are picked. */
const AddClips = ({ videoId, segments, onClose, onAdd }) => {
  const [videos, setVideos] = React.useState(null)
  const [failed, setFailed] = React.useState(false)
  const [query, setQuery] = React.useState('')
  const [game, setGame] = React.useState('')
  const [sort, setSort] = React.useState('newest')
  const [picked, setPicked] = React.useState([])
  const [shown, setShown] = React.useState(PAGE)
  const [round, setRound] = React.useState(0)
  React.useEffect(() => {
    let stopped = false
    setFailed(false)
    EditorService.getLibrary()
      .then((res) => !stopped && setVideos(res.data.videos.filter((v) => v.id !== videoId)))
      .catch(() => !stopped && setFailed(true))
    return () => {
      stopped = true
    }
  }, [videoId, round])
  const games = React.useMemo(() => [...new Set((videos || []).map((v) => v.game).filter(Boolean))].sort((a, b) => a.localeCompare(b)), [videos])
  const found = React.useMemo(() => {
    const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean)
    return (videos || []).filter((v) => (!game || v.game === game) && matches(v, words)).sort(SORTS[sort][1])
  }, [videos, query, game, sort])
  const left = MAX_SEGMENTS - segments - picked.length
  const toggle = (video) => setPicked((p) => (p.some((v) => v.id === video.id) ? p.filter((v) => v.id !== video.id) : left > 0 ? [...p, video] : p))
  const count = picked.length
  const loading = !videos && !failed
  return (
    <Dialog
      width={920}
      title="Add clips"
      sub="They join the end of your edit in the order you pick them. The result is always saved as a new video."
      onClose={onClose}
      foot={
        <>
          <span className="grow" style={{ fontSize: 13, alignSelf: 'center', color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))' }}>
            {count ? (
              <>
                <b style={{ color: 'rgb(var(--fs-text))' }}>{count} picked</b> · {fmtShort(picked.reduce((sum, v) => sum + v.duration, 0))}
                {left <= 0 && ` · an edit holds ${MAX_SEGMENTS} segments`}
              </>
            ) : (
              'Nothing picked yet'
            )}
          </span>
          <button className="obtn" type="button" onClick={onClose}>
            Cancel
          </button>
          <button className="wbtn" type="button" disabled={!count} onClick={() => onAdd(picked)}>
            {count ? `Add ${count} clip${count > 1 ? 's' : ''}` : 'Add clips'}
          </button>
        </>
      }
    >
      <div className="db" style={{ gap: 16, minHeight: 0 }}>
        <div className="row2">
          <div className="tcf" style={{ flex: 1 }}>
            <Icon d={P.search} size={18} style={{ color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' }} />
            <input
              data-first
              placeholder="Search your library"
              aria-label="Search your library"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value)
                setShown(PAGE)
              }}
            />
          </div>
          <select
            className="inp2"
            aria-label="Game"
            style={{ width: 160 }}
            value={game}
            onChange={(e) => {
              setGame(e.target.value)
              setShown(PAGE)
            }}
          >
            <option value="">All games</option>
            {games.map((g) => (
              <option key={g}>{g}</option>
            ))}
          </select>
          <select className="inp2" aria-label="Sort" style={{ width: 130 }} value={sort} onChange={(e) => setSort(e.target.value)}>
            {Object.entries(SORTS).map(([k, [name]]) => (
              <option key={k} value={k}>
                {name}
              </option>
            ))}
          </select>
        </div>
        {failed ? (
          <div className="emptyp" style={{ padding: '56px 0' }}>
            <b>Your library couldn’t be loaded</b>
            <p>Check your connection and try again.</p>
            <button className="obtn sm" type="button" onClick={() => setRound(round + 1)}>
              Try again
            </button>
          </div>
        ) : !loading && !found.length ? (
          <div className="emptyp" style={{ padding: '56px 0' }}>
            <b>{query.trim() ? `No videos match “${query.trim()}”` : game ? `No other videos of ${game}` : 'No other videos yet'}</b>
            <p>{query.trim() ? 'Check the spelling, or search by game or #tag.' : 'Videos you add to the library show up here.'}</p>
          </div>
        ) : (
          <div className="libgrid" aria-busy={loading}>
            {loading
              ? Array.from({ length: 8 }, (_, i) => (
                  <div key={i} className="skel">
                    <i />
                    <b />
                    <b />
                  </div>
                ))
              : found.slice(0, shown).map((v) => {
                  const k = picked.findIndex((p) => p.id === v.id)
                  return (
                    <button key={v.id} type="button" aria-pressed={k >= 0} className={k >= 0 ? 'on' : ''} onClick={() => toggle(v)}>
                      <span className="pic">
                        <img src={getPosterUrl(v.id)} alt="" loading="lazy" onError={(e) => (e.currentTarget.style.visibility = 'hidden')} />
                        <em className="tc">{fmtShort(v.duration)}</em>
                        <span className="no">{k >= 0 ? k + 1 : <Icon d={P.plus} size={16} />}</span>
                        {v.is_hdr && <span className="hdr">HDR</span>}
                      </span>
                      <strong>{v.title}</strong>
                      <small>{[v.uploader, day(v.date), !v.editable && 'as viewers see it'].filter(Boolean).join(' · ')}</small>
                    </button>
                  )
                })}
          </div>
        )}
        {found.length > shown && (
          <button className="obtn sm" type="button" style={{ alignSelf: 'center' }} onClick={() => setShown(shown + PAGE)}>
            Show more
          </button>
        )}
      </div>
    </Dialog>
  )
}

export default AddClips
