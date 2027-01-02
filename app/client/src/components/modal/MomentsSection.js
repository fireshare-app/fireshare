import React from 'react'
import { momentAt, momentKey } from '../../common/moments'
import { usePlayClock } from '../../common/playClock'
import { showToast } from '../../common/trash'
import { refusalOf } from '../comments/useComments'
import { readStart, startText } from '../share/shareText'
import { PenIcon } from './icons'
import { IconButton } from './MediaModalShell'

const MAX_TEXT = 100

/** Writing a moment of the video's own, or changing one. */
function MomentForm({ at, text, action, onSave, onCancel, onRemove }) {
  const [time, setTime] = React.useState(startText(at))
  const [words, setWords] = React.useState(text)
  const [error, setError] = React.useState(null)
  const [busy, setBusy] = React.useState(false)
  const save = async (e) => {
    e.preventDefault()
    const seconds = readStart(time)
    if (seconds === null) {
      setError('Write the time as 1:20.')
      return
    }
    setBusy(true)
    try {
      // The exact time stays when only the words were changed.
      await onSave(time === startText(at) ? at : seconds, words.trim())
    } catch (err) {
      setError(refusalOf(err, 'That couldn’t be saved. Try again.').text)
      setBusy(false)
    }
  }
  return (
    <form
      className="medit"
      onSubmit={save}
      onKeyDown={(e) => {
        // The player's keys don't reach past it, and Escape closes it and not the window.
        e.stopPropagation()
        if (e.key === 'Escape') onCancel()
      }}
    >
      <input
        className="field"
        aria-label="Time"
        inputMode="numeric"
        autoComplete="off"
        value={time}
        onChange={(e) => setTime(e.target.value)}
      />
      <input
        className="field"
        aria-label="What happens"
        placeholder="What happens here"
        autoFocus
        autoComplete="off"
        maxLength={MAX_TEXT}
        value={words}
        onChange={(e) => setWords(e.target.value)}
      />
      {error && (
        <div className="bad" role="alert">
          {error}
        </div>
      )}
      <div className="acts">
        <button type="submit" className="go sm" disabled={busy || !words.trim()}>
          {action}
        </button>
        <button type="button" className="alt sm" onClick={onCancel}>
          Cancel
        </button>
        {onRemove && (
          <button type="button" className="link sp" style={{ color: 'var(--fs-bad, #FF99A2)' }} disabled={busy} onClick={onRemove}>
            Remove
          </button>
        )}
      </div>
    </form>
  )
}

function AddButton({ clock, onAdd }) {
  const second = usePlayClock(clock, Math.floor)
  return (
    <button type="button" className="link sp" onClick={() => onAdd(clock.get())}>
      Add at {startText(second)}
    </button>
  )
}

/** The video's moments, in order, with the one being played marked. Whoever may edit the
 * video adds their own here, and nobody else sees it while there are none. `data` is
 * useMoments'; `expected`, that they can likely add some, keeps the heading's place until it is
 * known. */
export default function MomentsSection({ data, clock, duration, onSeek, expected = false }) {
  const { moments, canAdd, loading } = data
  // The key of the one being changed, or { at } for a new one.
  const [editing, setEditing] = React.useState(null)
  const current = usePlayClock(clock, (time) => momentKey(momentAt(moments, time, duration)))
  if (!canAdd && moments.length === 0 && !(loading && expected)) return null

  const remove = (m) =>
    data
      .remove(m.id)
      .then(() => {
        setEditing(null)
        showToast({
          message: `“${m.text}” was removed.`,
          action: {
            label: 'Undo',
            onClick: () =>
              data
                .add(m.at, m.text)
                .catch((e) =>
                  showToast({ severity: 'error', message: refusalOf(e, 'It couldn’t be put back. Try again.').text }),
                ),
          },
        })
      })
      .catch((e) => showToast({ severity: 'error', message: refusalOf(e, 'It couldn’t be removed. Try again.').text }))

  const long = duration >= 3600
  return (
    <section aria-label="Moments">
      <div className="mhead">
        <h3>Moments</h3>
        {canAdd && !editing?.at && editing?.at !== 0 && (
          <AddButton clock={clock} onAdd={(at) => setEditing({ at: Math.floor(at) })} />
        )}
      </div>
      <div className="mo">
        {editing?.at !== undefined && (
          <MomentForm
            at={editing.at}
            text=""
            action="Add"
            onSave={(at, text) => data.add(at, text).then(() => setEditing(null))}
            onCancel={() => setEditing(null)}
          />
        )}
        {moments.map((m) => {
          const key = momentKey(m)
          // A comment's moment is changed as the comment.
          const mine = m.kind === 'video' && m.can_edit
          if (editing?.key === key) {
            return (
              <MomentForm
                key={key}
                at={m.at}
                text={m.text}
                action="Save"
                onSave={(at, text) => data.update(m.id, { at, text }).then(() => setEditing(null))}
                onCancel={() => setEditing(null)}
                onRemove={() => remove(m)}
              />
            )
          }
          return (
            <div
              key={key}
              className={`mrow${key === current ? ' on' : ''}${mine ? ' mine' : ''}${long ? ' long' : ''}`}
            >
              <button type="button" className="go-to" onClick={() => onSeek(m.at)}>
                <span className="at">{startText(m.at)}</span>
                <span className="t" title={m.text}>
                  {m.text}
                </span>
                <span className="who t">{m.name}</span>
              </button>
              {mine && (
                <IconButton className="ib pen" label={`Edit “${m.text}”`} onClick={() => setEditing({ key })}>
                  <PenIcon size={16} />
                </IconButton>
              )}
            </div>
          )
        })}
      </div>
    </section>
  )
}
