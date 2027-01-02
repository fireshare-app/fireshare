import React from 'react'
import Icon, { P } from './icons'
import { fmtElapsed } from './ui'
import { jobProgress } from './editModel'
import { KEYS } from './useEditorKeys'

/** The editor's top bar: the video, undo and redo, and the save buttons or, once there is a
 * render, what became of it. */
const TopBar = ({
  poster,
  title,
  sub,
  phase,
  output,
  job,
  changes,
  canUndo,
  canRedo,
  hasEdit,
  busy,
  onBack,
  onUndo,
  onRedo,
  onDiscard,
  onShowJob,
  onKeepEditing,
  onRevert,
  onRetry,
  onGo,
  videoId,
  save,
}) => {
  const [keysOpen, setKeysOpen] = React.useState(false)
  const [discardOpen, setDiscardOpen] = React.useState(false)
  React.useEffect(() => {
    const onKey = (e) => {
      if (e.key !== 'Escape') return
      setKeysOpen(false)
      setDiscardOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  const prog = jobProgress(job)
  const results = job?.results || []
  const made = results.filter((r) => r.status === 'done').length
  const took = job?.started_at && job?.finished_at ? (new Date(job.finished_at) - new Date(job.started_at)) / 1000 : null
  return (
    <>
      <header className="e-top">
        <button className="e-back" type="button" onClick={onBack}>
          <Icon d={P.back} size={18} />
          Back
        </button>
        <span className="e-vsep" />
        <img className="e-poster" src={poster} alt="" />
        <div className="grow">
          <div className="e-ttl">{title}</div>
          <div className="e-sub">{sub}</div>
        </div>
        <button className="ib2 ghost" type="button" aria-label="Undo" title="Undo (⌘Z)" onClick={onUndo} disabled={!canUndo}>
          <Icon d={P.undo} size={20} />
        </button>
        <button className="ib2 ghost" type="button" aria-label="Redo" title="Redo (⇧⌘Z)" onClick={onRedo} disabled={!canRedo}>
          <Icon d={P.redo} size={20} />
        </button>
        <button className={`ib2 ghost${keysOpen ? ' on' : ''}`} type="button" aria-label="Keyboard shortcuts" aria-expanded={keysOpen} onClick={() => setKeysOpen(!keysOpen)}>
          <Icon d={P.keyboard} size={20} />
        </button>
        <span className="e-vsep" />
        {phase === 'editing' && (
          <>
            <span className="chg">
              <i style={changes ? undefined : { background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.302)' }} />
              {changes ? `${changes} unsaved change${changes === 1 ? '' : 's'}` : 'No unsaved changes'}
            </span>
            <span style={{ position: 'relative', display: 'inline-flex' }}>
              <button className="obtn" type="button" disabled={!changes} onClick={() => setDiscardOpen(!discardOpen)} aria-expanded={discardOpen}>
                Discard
              </button>
              {discardOpen && (
                <div className="menu" role="dialog" aria-label="Discard changes" style={{ top: 44, right: 0, width: 260, padding: 12 }}>
                  <div style={{ fontSize: 13.5, lineHeight: 1.5, color: 'rgb(var(--fs-bright))', marginBottom: 10 }}>
                    Go back to the saved version? Undo brings back the edit, but not the details.
                  </div>
                  <div className="row2" style={{ justifyContent: 'flex-end' }}>
                    <button className="obtn sm" type="button" onClick={() => setDiscardOpen(false)}>
                      Keep them
                    </button>
                    <button className="obtn sm danger" type="button" onClick={() => {
                          setDiscardOpen(false)
                          onDiscard()
                        }}
                      >
                      Discard {changes}
                    </button>
                  </div>
                </div>
              )}
            </span>
            {save}
          </>
        )}
        {phase === 'rendering' && (
          <>
            <button className="chg" type="button" onClick={onShowJob} title="Show the render">
              <span className="ic run sm" />
              {job.status === 'queued'
                ? 'Waiting to render'
                : output === 'split'
                  ? `Saving ${Math.min(results.length, results.filter((r) => ['done', 'failed'].includes(r.status)).length + 1)} of ${results.length}`
                  : `Rendering · ${prog.percent}%`}
            </button>
            <button className="wbtn" type="button" disabled>
              {output === 'split' ? 'Saving…' : 'Rendering…'}
            </button>
          </>
        )}
        {phase === 'done' && output !== 'replace' && (
          <>
            <button className="chg" type="button" onClick={onShowJob}>
              <i />
              {output === 'split'
                ? made === results.length
                  ? `${made} videos saved`
                  : `${made} of ${results.length} saved`
                : took !== null
                  ? `Saved in ${fmtElapsed(took)}`
                  : 'Saved'}
            </button>
            <button className="obtn" type="button" onClick={onKeepEditing}>
              Keep editing
            </button>
            {output === 'split' ? (
              <button className="wbtn" type="button" onClick={() => onGo('/videos')}>
                See them
              </button>
            ) : (
              <button className="wbtn" type="button" onClick={() => onGo(`/watch/${results[0].video_id}`)} disabled={results[0].gone}>
                Watch it
              </button>
            )}
          </>
        )}
        {phase === 'done' && output === 'replace' && (
          <>
            <button className="chg" type="button" onClick={onShowJob}>
              <i />
              {took !== null ? `Rendered in ${fmtElapsed(took)}` : 'Rendered'}
            </button>
            {hasEdit && (
              <button className="obtn" type="button" onClick={onRevert} disabled={busy}>
                Revert to original
              </button>
            )}
            <button className="wbtn" type="button" onClick={() => onGo(`/watch/${videoId}`)}>
              Watch it
            </button>
          </>
        )}
        {phase === 'failed' && (
          <>
            <button className="chg bad" type="button" onClick={onShowJob}>
              <i />
              {output === 'split' ? `${results.length - made} of ${results.length} ${results.length - made === 1 ? 'wasn’t' : 'weren’t'} saved` : 'Render failed · nothing changed'}
            </button>
            <button className="obtn" type="button" onClick={onKeepEditing}>
              Keep editing
            </button>
            <button className="wbtn" type="button" onClick={onRetry} disabled={busy}>
              {output === 'split' ? `Try ${results.length - made === 1 ? 'it' : 'them'} again` : 'Try again'}
            </button>
          </>
        )}
      </header>

      {keysOpen && (
        <div className="menu" role="dialog" aria-label="Keyboard shortcuts" style={{ top: 60, right: 250, width: 320, padding: '8px 0' }}>
          <div className="mh">Keyboard shortcuts</div>
          {KEYS.map(([a, k]) => (
            <div key={a} className="mi" style={{ minHeight: 30, fontSize: 13, cursor: 'default' }}>
              <span className="grow">{a}</span>
              <kbd>{k}</kbd>
            </div>
          ))}
        </div>
      )}
    </>
  )
}

export default TopBar
