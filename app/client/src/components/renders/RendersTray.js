import React from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import './renders.css'
import { clearFinished, jobLink, jobText, refreshRenders, useRenders, useRendersPolling } from './rendersStore'
import EditorService from '../../services/EditorService'
import { getPosterUrl } from '../../common/utils'
import { fmtAbout, isActive, jobOutcome, jobProgress, jobSecondsLeft } from '../editor/editModel'
import { P } from '../editor/icons'

const Svg = ({ d }) => (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d={d} />
  </svg>
)

const ago = (iso) => {
  if (!iso) return ''
  const s = (Date.now() - new Date(iso).getTime()) / 1000
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.round(s / 60)} min ago`
  return `${Math.round(s / 3600)} h ago`
}

const took = (job) => {
  if (!job.started_at || !job.finished_at) return null
  const s = Math.round((new Date(job.finished_at) - new Date(job.started_at)) / 1000)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** "Saving 2 of 3: Bridge fight". */
const splitLine = (job) => {
  const at = job.results.findIndex((r) => r.status === 'running')
  return at < 0 ? 'Starting' : `Saving ${at + 1} of ${job.results.length}: ${job.results[at].title}`
}

const Row = ({ job, onDone }) => {
  const navigate = useNavigate()
  const [busy, setBusy] = React.useState(false)
  const act = (fn) => async () => {
    setBusy(true)
    try {
      await fn()
    } finally {
      setBusy(false)
      onDone()
    }
  }
  const poster = getPosterUrl(job.video_id)
  const title = (job.output === 'new' && job.results[0].title) || job.title || 'Untitled'
  if (job.status === 'running') {
    const { percent, running, count } = jobProgress(job)
    const left = jobSecondsLeft(job, percent)
    return (
      <div className="rj">
        <span className="th" style={{ backgroundImage: `url(${poster})` }} />
        <div className="grow">
          <div className="rtt">{title}</div>
          <div className="st">{!running ? 'Starting' : job.output === 'split' ? splitLine(job) : `${running.label} · step ${running.number} of ${count}`}</div>
          <div className="prog">
            <i style={{ width: `${percent}%` }} />
          </div>
          <div className="meta">
            <span className="tc">
              {percent}%{job.progress?.speed ? ` · ${job.progress.speed.toFixed(1)}× speed` : ''}
            </span>
            <span>{left !== null ? `about ${fmtAbout(left)} left` : ''}</span>
          </div>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          <button className="ib" type="button" aria-label="Open in the editor" title="Open in the editor" onClick={() => navigate(`/edit/${job.video_id}`)}>
            <Svg d={P.pencil} />
          </button>
          <button className="ib" type="button" aria-label="Cancel render" title="Cancel render" disabled={busy} onClick={act(() => EditorService.cancelRender(job.id))}>
            <Svg d={P.close} />
          </button>
        </div>
      </div>
    )
  }
  if (job.status === 'queued') {
    return (
      <div className="rj">
        <span className="th" style={{ backgroundImage: `url(${poster})` }} />
        <div className="grow">
          <div className="rtt">{title}</div>
          <div className="st">
            {job.queue_position > 0
              ? `Waiting · starts after ${job.queue_position} other render${job.queue_position === 1 ? '' : 's'}`
              : 'Waiting · starts in a moment'}
          </div>
        </div>
        <button className="ib" type="button" aria-label="Remove from the queue" title="Remove from the queue" disabled={busy} onClick={act(() => EditorService.cancelRender(job.id))}>
          <Svg d={P.close} />
        </button>
      </div>
    )
  }
  const done = jobOutcome(job) === 'done'
  const saved = job.output === 'split' ? job.results.filter((r) => r.status === 'done').length : 0
  return (
    <div className="rj">
      <span className="th" style={{ backgroundImage: `url(${poster})` }}>
        <span className="ov" style={done ? undefined : { color: 'var(--fs-warn, #F5A37C)', background: 'rgba(0,0,0,.45)' }}>
          <Svg d={done ? P.check : P.warn} />
        </span>
      </span>
      <div className="grow">
        <div className="rtt">{title}</div>
        {done ? (
          <div className="st">
            {job.output === 'split' ? `${saved} of ${job.results.length} saved` : 'Ready'} · {ago(job.finished_at)}
            {took(job) ? ` · took ${took(job)}` : ''}
          </div>
        ) : (
          <div className="st bad">{saved > 0 ? `${saved} of ${job.results.length} saved. ` : ''}{job.status === 'cancelled' ? 'Stopped' : 'Failed'}: {job.error || 'the render did not finish'}</div>
        )}
        <div className="acts">
          {done ? (
            <>
              <button className="btn outl" type="button" onClick={() => navigate(jobLink(job))}>
                {job.output === 'split' ? 'See them' : 'Watch'}
              </button>
              <button className="btn" type="button" disabled={busy} onClick={act(() => EditorService.dismissRender(job.id))}>
                Dismiss
              </button>
            </>
          ) : (
            <>
              <button className="btn outl" type="button" onClick={() => navigate(`/edit/${job.video_id}`)}>
                See why
              </button>
              <button className="btn outl" type="button" disabled={busy} onClick={act(() => EditorService.retryRender(job.id, job.encoder))}>
                Try again
              </button>
              <button className="btn" type="button" disabled={busy} onClick={act(() => EditorService.dismissRender(job.id))}>
                Dismiss
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

/** The renders tray, at the bottom right of every page but the editor, and the toast
 * when one finishes. */
const RendersTray = () => {
  useRendersPolling()
  const { jobs, finished } = useRenders()
  const location = useLocation()
  const navigate = useNavigate()
  const [min, setMin] = React.useState(false)
  const inEditor = location.pathname.startsWith('/edit/')
  // A live room keeps its chat, and the box to write in, where the tray sits: there it
  // moves beside the chat (renders.css), and a popped-out chat has no tray at all.
  const inLiveRoom = /^\/live\/[^/]+(\/[^/]+)?\/?$/.test(location.pathname)
  const inChatWindow = /^\/live\/(?!vod\/)[^/]+\/chat\/?$/.test(location.pathname)

  React.useEffect(() => {
    if (!finished) return undefined
    const id = setTimeout(clearFinished, 8000)
    return () => clearTimeout(id)
  }, [finished])

  const ok = finished && jobOutcome(finished) === 'done'
  const running = jobs.filter((j) => j.status === 'running').length
  const waiting = jobs.filter((j) => j.status === 'queued').length
  const ended = jobs.length - running - waiting
  const pill = [running && `${running} running`, waiting && `${waiting} waiting`, !running && !waiting && ended && `${ended} finished`].filter(Boolean).join(' · ')
  // Queued jobs come after the running one, oldest first.
  const ordered = [...jobs.filter((j) => j.status === 'running'), ...jobs.filter((j) => j.status === 'queued').reverse(), ...jobs.filter((j) => !isActive(j))]

  return (
    <>
      {!inEditor && !inChatWindow && jobs.length > 0 && (
        <section className={`rtray${inLiveRoom ? ' beside-chat' : ''}`} aria-label="Renders">
          <div className="rhd">
            <h2>Renders</h2>
            <span className="pill">{pill}</span>
            <button className="ib" type="button" aria-label={min ? 'Show renders' : 'Minimize'} aria-expanded={!min} onClick={() => setMin(!min)}>
              <Svg d={min ? P.chevronUp : P.chevronDown} />
            </button>
          </div>
          {!min && (
            <>
              <div className="rlist">
                {ordered.map((job) => (
                  <Row key={job.id} job={job} onDone={refreshRenders} />
                ))}
              </div>
              <div className="foot">Renders run on the server one at a time. You can leave this page; you'll get a notification when each one finishes.</div>
            </>
          )}
        </section>
      )}
      {finished && !(inEditor && location.pathname === `/edit/${finished.video_id}`) && (
        <div className={`rtoast${ok ? '' : ' bad'}`} role="status">
          <Svg d={ok ? P.check : P.warn} />
          <span>{jobText(finished)}</span>
          <button
            type="button"
            onClick={() => {
              clearFinished()
              navigate(jobLink(finished))
            }}
          >
            {ok ? (finished.output === 'split' ? 'See them' : 'Watch') : 'See why'}
          </button>
          <button className="x" type="button" aria-label="Close" onClick={clearFinished}>
            <Svg d={P.close} />
          </button>
        </div>
      )}
    </>
  )
}

export default RendersTray
