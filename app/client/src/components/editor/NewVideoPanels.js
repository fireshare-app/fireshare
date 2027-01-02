import React from 'react'
import Icon, { P } from './icons'
import { Note, StepIcon, countWord, fmtBytes, fmtElapsed } from './ui'
import { fmtAbout, fmtShort, jobProgress, jobSecondsLeft } from './editModel'
import { since, useNow } from './RenderPanels'
import { getPosterUrl, getUrl } from '../../common/utils'

/** A new video's poster. The scan makes it a moment after it lists the video, so until
 * then this shows the frame it starts with, and looks again. */
const NewPoster = ({ videoId, fallback }) => {
  const [tries, setTries] = React.useState(0)
  const [ready, setReady] = React.useState(false)
  React.useEffect(() => {
    setReady(false)
    let timer = null
    let stopped = false
    const look = (n) => {
      const img = new Image()
      img.onload = () => {
        if (stopped) return
        setTries(n)
        setReady(true)
      }
      img.onerror = () => {
        if (!stopped && n < 20) timer = setTimeout(() => look(n + 1), 3000)
      }
      img.src = getPosterUrl(videoId, n)
    }
    look(1)
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [videoId])
  return <img src={ready ? getPosterUrl(videoId, tries) : fallback} alt="" />
}

const Head = ({ title, right }) => (
  <div className="e-ih">
    <h2>{title}</h2>
    {right && (
      <span className="tc" style={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))' }}>
        {right}
      </span>
    )}
  </div>
)

/** The edit saved as a video of its own. */
export const SavedNewPanel = ({ job, source, folder, frame, onCopy }) => {
  const made = job.results[0]
  const link = `${getUrl()}/w/${made.video_id}`
  return (
    <>
      <Head title="Saved as a new video" />
      <div className="e-ib">
        <div className="row2" style={{ gap: 14 }}>
          <span className="bigok">
            <Icon d={P.check} size={26} />
          </span>
          <div style={{ minWidth: 0 }}>
            <div style={{ fontSize: 17, fontWeight: 800, overflowWrap: 'anywhere' }}>{made.title}</div>
            <div style={{ fontSize: 13, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))', marginTop: 3 }}>
              {[fmtShort(made.duration), fmtBytes(made.size), made.gone ? 'deleted since' : folder && `in ${folder}`].filter(Boolean).join(' · ')}
            </div>
          </div>
        </div>
        <div className="thumbbox">{made.gone ? <img src={frame} alt="" /> : <NewPoster videoId={made.video_id} fallback={frame} />}</div>
        {!made.gone && (
          <div className="linkf tc" style={{ flex: 'none' }}>
            <span className="grow">{link}</span>
            <button className="sq sm" type="button" aria-label="Copy link" onClick={() => onCopy(link)}>
              <Icon d={P.copy} size={16} />
            </button>
          </div>
        )}
        <Note>“{source}” wasn’t changed. Your segments are still here, so you can keep cutting from it.</Note>
      </div>
    </>
  )
}

const rest = (saved) => (saved === 0 ? '' : saved === 1 ? ' The other one is finished and stays in your library.' : ` The other ${countWord(saved)} are finished and stay in your library.`)

/** Each segment being saved as its own video, and how that went. */
export const SplitPanel = ({ job, source, segments, frameOf, onWatch, onStop, stopping }) => {
  const running = job.status === 'queued' || job.status === 'running'
  const now = useNow(running)
  const { percent } = jobProgress(job)
  const left = jobSecondsLeft(job, percent)
  const saved = job.results.filter((r) => r.status === 'done')
  const failed = job.results.filter((r) => r.status === 'failed')
  const next = job.results.findIndex((r) => r.status === 'queued')
  const line = (r, i) => {
    if (r.status === 'done') return r.gone ? 'Deleted since' : [fmtShort(r.duration), fmtBytes(r.size)].filter(Boolean).join(' · ')
    if (r.status === 'running') return Number.isFinite(job.progress?.percent) ? `Rendering, ${Math.round(job.progress.percent)}%` : 'Saving'
    if (r.status === 'queued') return i === next && running ? 'Next' : 'Waiting'
    return r.status === 'failed' ? <span style={{ color: 'var(--fs-warn, #F5A37C)' }}>Not saved</span> : 'Stopped before this one'
  }
  return (
    <>
      <Head
        title={running ? `Saving ${job.results.length} videos` : `${saved.length} of ${job.results.length} saved`}
        right={running && job.started_at ? `${fmtElapsed(since(job.started_at, now))} elapsed` : null}
      />
      <div className="e-ib">
        {running && (
          <div className="sec" style={{ gap: 8 }}>
            <div className="row2" style={{ alignItems: 'baseline' }}>
              <span className="grow" style={{ fontSize: 26, fontWeight: 800, letterSpacing: '-.02em' }}>
                {job.status === 'queued' ? 'Queued' : `${percent}%`}
              </span>
              <span style={{ fontSize: 13, color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))' }}>
                {job.status === 'queued'
                  ? job.queue_position > 0
                    ? `after ${job.queue_position} other render${job.queue_position === 1 ? '' : 's'}`
                    : 'starts in a moment'
                  : left !== null
                    ? `about ${fmtAbout(left)} left`
                    : 'working out the time left'}
              </span>
            </div>
            <div className="prog" role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} aria-label="Saving progress">
              <i style={{ width: `${job.status === 'queued' ? 0 : percent}%` }} />
            </div>
          </div>
        )}
        <div className="steps vids">
          {job.results.map((r, i) => (
            <div className="step" key={r.segment}>
              <img src={(segments[r.segment] && frameOf(segments[r.segment])) || getPosterUrl(segments[r.segment]?.source || job.video_id)} alt="" />
              <div className="grow">
                <div className="t1">{r.title}</div>
                <div className="t2">{line(r, i)}</div>
                {r.status === 'running' && Number.isFinite(job.progress?.percent) && (
                  <div className="prog" style={{ marginTop: 8, height: 4 }}>
                    <i style={{ width: `${Math.min(100, job.progress.percent)}%` }} />
                  </div>
                )}
              </div>
              {r.status === 'done' && !r.gone ? (
                <button className="obtn sm" type="button" onClick={() => onWatch(r.video_id)}>
                  Watch
                </button>
              ) : (
                <StepIcon status={r.status} />
              )}
            </div>
          ))}
        </div>
        {!running && failed.length > 0 && (
          <div className="failbox" role="alert">
            <b>{failed.length === 1 ? `“${failed[0].title}” wasn’t saved` : `${failed.length} videos weren’t saved`}</b>
            <span className="muted" style={{ fontSize: 13, lineHeight: 1.5, overflowWrap: 'anywhere' }}>
              {(failed[0].error || job.error || 'The encoder stopped partway.').replace(/([^.!?])$/, '$1.')}
              {rest(saved.length)}
            </span>
          </div>
        )}
        <Note>{running ? 'You don’t need to wait here. Finished videos are already in your library.' : `“${source}” wasn’t changed.`}</Note>
      </div>
      {running && (
        <div className="e-if">
          <button className="obtn full" type="button" onClick={onStop} disabled={stopping}>
            {job.status === 'queued' ? 'Remove from the queue' : saved.length ? 'Stop the rest' : 'Stop'}
          </button>
        </div>
      )}
    </>
  )
}
