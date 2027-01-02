import React from 'react'
import Icon, { P } from './icons'
import { Note, StepIcon, codecName, fmtBytes, fmtElapsed } from './ui'
import { fmt, fmtAbout, jobProgress, jobSecondsLeft } from './editModel'

/** The time now, a second at a time, while `on`. */
export const useNow = (on = true) => {
  const [now, setNow] = React.useState(Date.now())
  React.useEffect(() => {
    if (!on) return undefined
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [on])
  return now
}

export const since = (iso, now) => (iso ? Math.max(0, (now - new Date(iso).getTime()) / 1000) : null)

/** A step's name as it waits or runs: the server names them as done. */
export const stepTitle = (s) => {
  if (s.status === 'done' || s.status === 'failed') return s.label
  if (s.key === 'render') return s.status === 'running' ? 'Rendering the edit' : 'Render the edit'
  return s.label
    .replace(/^Cut /, s.status === 'running' ? 'Cutting ' : 'Cut ')
    .replace(/^Added /, s.status === 'running' ? 'Adding ' : 'Add ')
    .replace(/^Checked /, s.status === 'running' ? 'Checking ' : 'Check ')
    .replace(/^Tone mapped /, s.status === 'running' ? 'Tone mapping ' : 'Tone map ')
    .replace(/^Made /, s.status === 'running' ? 'Making ' : 'Make ')
}

const stepNote = (s) => {
  if (s.key === 'render' && s.status !== 'done' && s.status !== 'failed') return s.label
  if (s.key === 'copies' && s.status === 'queued') return 'From your transcoding settings'
  if (s.key === 'poster' && s.status === 'queued') return 'Taken from the edit, not the original'
  return s.detail || null
}

const progressLine = (p) =>
  [
    p.frame !== null && p.frame !== undefined ? `frame ${p.frame.toLocaleString()}${p.frames ? ` / ${p.frames.toLocaleString()}` : ''}` : null,
    p.fps ? `${Math.round(p.fps)} fps` : null,
    p.speed ? `${p.speed.toFixed(1)}× speed` : null,
    Number.isFinite(p.percent) ? `${Math.round(p.percent)}%` : null,
  ]
    .filter(Boolean)
    .join(' · ')

export const Steps = ({ job, now, live = true }) => (
  <div className="steps">
    {job.steps.map((s) => {
      const running = s.status === 'running' && live
      const p = running ? job.progress : null
      const seconds = running && s.started ? now / 1000 - s.started : s.seconds
      const note = stepNote(s)
      return (
        <div className="step" key={s.key}>
          <StepIcon status={live ? s.status : s.status === 'running' ? 'failed' : s.status} />
          <div className="grow">
            <div className="t1" style={s.status === 'failed' ? { color: 'var(--fs-warn, #F5C3A3)' } : s.status === 'queued' || s.status === 'cancelled' ? { color: 'rgb(var(--fs-text) / max(0.451, var(--fs-least, 0)))' } : undefined}>
              {stepTitle(s)}
            </div>
            {s.status === 'cancelled' ? <div className="t2">Not run</div> : note && <div className="t2">{note}</div>}
            {p && Number.isFinite(p.percent) && (
              <>
                <div className="prog" style={{ marginTop: 8, height: 4 }}>
                  <i style={{ width: `${Math.min(100, p.percent)}%` }} />
                </div>
                <div className="tc" style={{ fontSize: 11.5, color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))', marginTop: 6 }}>
                  {progressLine(p)}
                </div>
              </>
            )}
          </div>
          <span className="tm tc">{s.status === 'queued' || s.status === 'cancelled' ? '' : fmtElapsed(seconds)}</span>
        </div>
      )
    })}
  </div>
)

/** The last few progress reports, as ffmpeg prints them, kept while the panel is open. */
const useProgressLog = (job) => {
  const [lines, setLines] = React.useState([])
  const p = job.progress
  const key = p ? `${p.frame}-${p.seconds}` : null
  React.useEffect(() => {
    if (!p || p.frame === undefined) return
    const time = new Date(Math.max(0, p.seconds || 0) * 1000).toISOString().slice(11, 22)
    const line = `frame=${p.frame ?? '?'} fps=${p.fps ? Math.round(p.fps) : '?'} time=${time}${p.size ? ` size=${Math.round(p.size / 1024)}kB` : ''} speed=${p.speed ? `${p.speed.toFixed(2)}x` : '?'}`
    setLines((l) => [...l.slice(-5), line])
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  return lines
}

export const RenderingPanel = ({ job, facts, onCancel, onBack, cancelling }) => {
  const now = useNow()
  const [showLog, setShowLog] = React.useState(true)
  const log = useProgressLog(job)
  const { percent } = jobProgress(job)
  const remaining = jobSecondsLeft(job, percent)
  const queued = job.status === 'queued'
  const elapsed = since(job.started_at, now)
  const size = job.progress?.size
  return (
    <>
      <div className="e-ih">
        <h2>{queued ? 'Waiting to render' : job.output === 'new' ? 'Saving a new video' : 'Saving your edit'}</h2>
        {!queued && (
          <span className="tc" style={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))' }}>
            {fmtElapsed(elapsed)} elapsed
          </span>
        )}
      </div>
      <div className="e-ib" style={{ gap: 16 }}>
        <div className="sec" style={{ gap: 8 }}>
          <div className="row2" style={{ alignItems: 'baseline' }}>
            <span className="grow" style={{ fontSize: 26, fontWeight: 800, letterSpacing: '-.02em' }}>
              {queued ? 'Queued' : `${percent}%`}
            </span>
            <span style={{ fontSize: 13, color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))' }}>
              {queued
                ? job.queue_position > 0
                  ? `after ${job.queue_position} other render${job.queue_position === 1 ? '' : 's'}`
                  : 'starts in a moment'
                : remaining !== null
                  ? `about ${fmtAbout(remaining)} left`
                  : 'working out the time left'}
            </span>
          </div>
          <div className="prog" role="progressbar" aria-valuenow={queued ? 0 : percent} aria-valuemin={0} aria-valuemax={100} aria-label="Render progress">
            <i style={{ width: `${queued ? 0 : percent}%` }} />
          </div>
        </div>
        <dl className="kv boxed">
          <dt>Output</dt>
          <dd>
            <span className="tc">{fmt(facts.length)}</span>
            {facts.width ? ` · ${facts.width}×${facts.height}` : ''}
            {facts.fps ? ` · ${Math.round(facts.fps)} fps` : ''}
          </dd>
          <dt>Made from</dt>
          <dd>{facts.madeFrom}</dd>
          {facts.audio && (
            <>
              <dt>Audio</dt>
              <dd>{facts.audio}</dd>
            </>
          )}
          {facts.encoder && (
            <>
              <dt>Encoder</dt>
              <dd>{facts.encoder}</dd>
            </>
          )}
          {size > 0 && (
            <>
              <dt>Size so far</dt>
              <dd className="tc">
                {fmtBytes(size)}
                {facts.estimate ? ` of about ${fmtBytes(facts.estimate)}` : ''}
              </dd>
            </>
          )}
        </dl>
        <Steps job={job} now={now} />
        {log.length > 0 && (
          <div className="sec" style={{ gap: 8 }}>
            <button className="logbtn" type="button" onClick={() => setShowLog(!showLog)} aria-expanded={showLog}>
              <Icon d={P.code} size={16} />
              <span className="grow" style={{ textAlign: 'left' }}>
                ffmpeg output
              </span>
              <span>{showLog ? 'Hide' : 'Show'}</span>
            </button>
            {showLog && <pre className="log tc">{log.join('\n')}</pre>}
          </div>
        )}
        <Note>
          {job.output === 'new'
            ? `You can leave this page. It keeps going on the server, and the new video shows up in your library when it is done. “${job.title || 'This video'}” isn’t changed.`
            : 'You can leave this page. The render keeps going on the server and the video modal shows its progress. The original file is kept, so you can revert any time.'}
        </Note>
      </div>
      <div className="e-if">
        <button className="obtn danger grow" type="button" onClick={onCancel} disabled={cancelling}>
          {queued ? 'Remove from the queue' : 'Cancel render'}
        </button>
        <button className="obtn grow" type="button" onClick={onBack}>
          Back to the video
        </button>
      </div>
    </>
  )
}

const sizeCodec = (side) => [fmtBytes(side?.size), codecName(side?.codec)].filter(Boolean).join(' ')

export const DonePanel = ({ job, facts, onWatch, onCopyLink }) => {
  const s = job.summary || {}
  const took = job.started_at && job.finished_at ? (new Date(job.finished_at) - new Date(job.started_at)) / 1000 : null
  // A job with no edit that still renders puts the whole video back; one without a render
  // step only tone mapped it.
  const reverted = !job.edit && job.steps.some((st) => st.key === 'render')
  const heights = [s.height, ...(s.heights || [])].filter((h, i, all) => h && all.indexOf(h) === i)
  return (
    <>
      <div className="e-ih">
        <h2>{reverted ? 'Original back' : 'Edit ready'}</h2>
        {took !== null && (
          <span className="tc" style={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))' }}>
            took {fmtElapsed(took)}
          </span>
        )}
      </div>
      <div className="e-ib" style={{ gap: 16 }}>
        <div style={{ display: 'flex', gap: 14, alignItems: 'center' }}>
          <span className="bigok">
            <Icon d={P.check} size={26} />
          </span>
          <div className="grow">
            <div style={{ fontSize: 18, fontWeight: 800, letterSpacing: '-.02em' }}>{reverted ? 'The original is back' : 'Your edit is live'}</div>
            <div style={{ fontSize: 13, color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))', marginTop: 3 }}>
              Everyone with access now sees the {fmt(s.after?.duration ?? facts.length)} {reverted ? 'video' : 'version'}.
            </div>
          </div>
        </div>
        {job.summary && (
          <dl className="kv boxed">
            <dt>Length</dt>
            <dd>
              {/* The original against the edit; a revert plays the original, so only the one. */}
              {!reverted && <span className="tc faint">{fmt(s.before?.duration)} → </span>}
              <span className="tc">{fmt(s.after?.duration)}</span>
            </dd>
            {(sizeCodec(s.before) || sizeCodec(s.after)) && (
              <>
                <dt>File</dt>
                <dd>
                  {!reverted && sizeCodec(s.before) && <span className="faint">{sizeCodec(s.before)} → </span>}
                  {sizeCodec(s.after)}
                </dd>
              </>
            )}
            <dt>Plays as</dt>
            <dd>
              {s.plays_as}
              {heights.length ? ` · ${heights.map((h) => `${h}p`).join(', ')}` : ''}
            </dd>
            {s.audio && (
              <>
                <dt>Audio</dt>
                <dd>{s.audio}</dd>
              </>
            )}
            <dt>Original</dt>
            <dd>Kept, untouched</dd>
          </dl>
        )}
        <div className="row2">
          <button className="wbtn grow" type="button" onClick={onWatch}>
            Watch it
          </button>
          <button className="obtn grow" type="button" onClick={onCopyLink}>
            <Icon d={P.link} size={16} />
            Copy link
          </button>
        </div>
        <div className="sec" style={{ gap: 4 }}>
          <div className="lbl" style={{ margin: '0 0 4px' }}>
            What ran
          </div>
          <Steps job={job} now={Date.now()} />
        </div>
        <Note>
          {reverted
            ? 'The edit is gone and the whole original plays again. Its segments are still here, so you can render them again.'
            : `Keep editing from here: the next render starts from these same segments. Revert to original brings back the ${fmt(s.before?.duration ?? facts.sourceLength)} file.`}
        </Note>
      </div>
    </>
  )
}

/** Why a render failed, in words, from its error and the failed step's last line. */
const failure = (job) => {
  const step = job.steps.find((s) => s.status === 'failed') || job.steps.find((s) => s.status === 'running')
  const line = (step?.detail || '').toLowerCase()
  if (/nvenc|openencodesession|no capable devices|cuda/.test(line)) return ['The GPU encoder could not be used', step]
  if (/no space left/.test(line)) return ['The disk is full', step]
  if (job.status === 'cancelled') return ['The render was stopped', step]
  if (/s3 bucket/i.test(job.error || '')) return ['The original could not be fetched', step]
  return [job.error?.replace(/\. Nothing changed\.$/, '') || 'The render failed', step]
}

export const FailedPanel = ({ job, facts, gpu, estimates, onRetry, onKeepEditing, onCopyLog, retrying }) => {
  const [title, step] = failure(job)
  const took = job.started_at && job.finished_at ? (new Date(job.finished_at) - new Date(job.started_at)) / 1000 : null
  const at = job.progress?.seconds
  const usedGpu = job.encoder === 'gpu' || (job.encoder === 'auto' && gpu)
  const tail = (job.log || '').split('\n').filter(Boolean).slice(-4).join('\n')
  return (
    <>
      <div className="e-ih">
        <h2>{job.status === 'cancelled' ? 'Render stopped' : 'Render failed'}</h2>
        {took !== null && (
          <span className="tc" style={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))' }}>
            after {fmtElapsed(took)}
          </span>
        )}
      </div>
      <div className="e-ib" style={{ gap: 16 }}>
        <div className="failbox">
          <div style={{ fontSize: 15, fontWeight: 700, color: 'var(--fs-warn, #F5C3A3)' }}>{title}</div>
          <div style={{ fontSize: 13, lineHeight: 1.55, color: 'rgb(var(--fs-bright))' }}>
            {step ? `It failed at the step “${step.label}”` : 'It failed'}
            {step?.key === 'render' && Number.isFinite(at) ? `, at ${fmt(at)} of ${fmt(facts.length)}` : ''}. {job.error}
          </div>
          {(tail || step?.detail) && <pre className="log tc" style={{ marginTop: 4 }}>{tail || step.detail}</pre>}
        </div>
        <div className="sec" style={{ gap: 8 }}>
          {usedGpu ? (
            <>
              <button className="wbtn" type="button" onClick={() => onRetry('cpu')} disabled={retrying}>
                Try again on the CPU{estimates.cpu ? ` · about ${fmtAbout(estimates.cpu)}` : ''}
              </button>
              <div className="row2">
                <button className="obtn grow" type="button" onClick={() => onRetry('gpu')} disabled={retrying}>
                  Try again on the GPU
                </button>
                {job.log && (
                  <button className="obtn grow" type="button" onClick={onCopyLog}>
                    Copy the full log
                  </button>
                )}
              </div>
            </>
          ) : (
            <div className="row2">
              <button className="wbtn grow" type="button" onClick={() => onRetry(job.encoder || 'auto')} disabled={retrying}>
                Try again
              </button>
              {job.log && (
                <button className="obtn grow" type="button" onClick={onCopyLog}>
                  Copy the full log
                </button>
              )}
            </div>
          )}
          <button className="obtn" type="button" onClick={onKeepEditing}>
            Keep editing
          </button>
        </div>
        <Steps job={job} now={Date.now()} live={false} />
        <Note>
          {job.output === 'new' ? `“${job.title || 'This video'}” wasn’t changed.` : 'Nothing changed for viewers: they still see the previous version.'} Your segments,
          transitions and audio settings are kept as a draft, so closing this page loses nothing.
        </Note>
      </div>
    </>
  )
}
