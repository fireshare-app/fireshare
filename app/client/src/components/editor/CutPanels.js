import React from 'react'
import Icon, { P } from './icons'
import { Note, SwitchRow } from './ui'
import { MIN_TRANSITION, TRANSITIONS, TRANSITION_NAMES, fmt, maxTransition, segmentName, transitionLabel } from './editModel'

export const TcField = ({ label, value, onMinus, onPlus }) => (
  <div className="grow">
    <div className="lbl">{label}</div>
    <div className="tcf">
      <span className="tc grow" style={{ fontSize: 15 }}>
        {fmt(value)}
      </span>
      <button className="ib2" type="button" aria-label={`${label} one frame earlier`} onClick={onMinus}>
        −
      </button>
      <button className="ib2" type="button" aria-label={`${label} one frame later`} onClick={onPlus}>
        +
      </button>
    </div>
  </div>
)

/** The top of a panel about one segment: its number, and moving it about. */
export const SegmentHead = ({ item, color, canMove, onMove, title }) => (
  <div className="e-ih">
    <span className="segbadge" style={{ background: color }}>
      {item.num}
    </span>
    <h2>{title}</h2>
    <button className="ib2 ghost" type="button" aria-label="Move earlier" title="Move earlier (⌥←)" onClick={() => onMove(-1)} disabled={!canMove.earlier}>
      <Icon d={P.back} size={20} />
    </button>
    <button className="ib2 ghost" type="button" aria-label="Move later" title="Move later (⌥→)" onClick={() => onMove(1)} disabled={!canMove.later}>
      <Icon d={P.back} size={20} style={{ transform: 'scaleX(-1)' }} />
    </button>
  </div>
)

/** The panel of a segment whose video is gone from the library. */
export const GonePanel = ({ item, count, color, canMove, onMove, onDelete }) => (
  <>
    <SegmentHead item={item} color={color} canMove={canMove} onMove={onMove} title={`Segment ${item.num} of ${count}`} />
    <div className="e-ib">
      <div className="failbox" role="alert">
        <b>This clip’s video is gone</b>
        <span className="muted" style={{ fontSize: 13, lineHeight: 1.5 }}>
          {item.name ? `“${item.name}”` : 'It'} was deleted from the library, so this segment can’t be used. Remove it to save the montage.
        </span>
        <button className="obtn sm danger" type="button" style={{ alignSelf: 'flex-start', marginTop: 4 }} onClick={onDelete} disabled={count < 2}>
          Remove segment
        </button>
      </div>
    </div>
  </>
)

/** The selected segment: its name, in and out, audio, and the transitions either side. */
export const SegmentPanel = ({
  item,
  count,
  color,
  frame,
  canMove,
  onRename,
  onTrim,
  onTrimToPlayhead,
  onAudio,
  onMove,
  onPickTransition,
  onDuplicate,
  onSplit,
  canSplit,
  onDelete,
  canDuplicate,
  before,
  note,
}) => {
  const [name, setName] = React.useState(item.name || '')
  React.useEffect(() => setName(item.name || ''), [item.id, item.name])
  return (
    <>
      <SegmentHead item={item} color={color} canMove={canMove} onMove={onMove} title={`Segment ${item.num} of ${count}`} />
      <div className="e-ib">
        {before}
        <div className="sec">
          <label className="lbl" htmlFor="segname" style={{ margin: 0 }}>
            Name
          </label>
          <input
            id="segname"
            className="inp2"
            value={name}
            maxLength={80}
            placeholder={`Segment ${item.num}`}
            onChange={(e) => {
              setName(e.target.value)
              onRename(e.target.value)
            }}
          />
        </div>
        <div className="sec">
          <div className="row2">
            <TcField label="In" value={item.in} onMinus={() => onTrim('in', item.in - frame)} onPlus={() => onTrim('in', item.in + frame)} />
            <TcField label="Out" value={item.out} onMinus={() => onTrim('out', item.out - frame)} onPlus={() => onTrim('out', item.out + frame)} />
          </div>
          <div className="row2">
            <button className="obtn sm grow" type="button" onClick={() => onTrimToPlayhead('in')}>
              Set in to playhead
            </button>
            <button className="obtn sm grow" type="button" onClick={() => onTrimToPlayhead('out')}>
              Set out to playhead
            </button>
          </div>
          <dl className="kv" style={{ margin: '4px 0 0' }}>
            <dt>Length</dt>
            <dd className="tc">{fmt(item.dur)}</dd>
            <dt>Plays in the edit</dt>
            <dd className="tc">
              {fmt(item.progStart)} – {fmt(item.progStart + item.dur)}
            </dd>
            <dt>{item.source ? 'From its video' : 'From the original'}</dt>
            <dd className="tc">
              {fmt(item.in)} – {fmt(item.out)}
            </dd>
          </dl>
        </div>
        <div className="hr2" />
        <SwitchRow
          label="Keep this segment's audio"
          hint="Off mutes it; the transitions still fade in and out of the silence."
          on={item.audio !== false}
          onChange={onAudio}
        />
        {note}
        {(item.into || item.outOf) && (
          <>
            <div className="hr2" />
            <div className="sec">
              <div className="lbl" style={{ margin: 0 }}>
                Transitions
              </div>
              {item.into && (
                <button className="note" type="button" onClick={() => onPickTransition(item.i - 1)}>
                  <Icon d={P.swap} />
                  <span className="grow">
                    In from segment {item.num - 1}: <b>{transitionLabel(item.into)}</b>
                  </span>
                  <span className="faint">Change</span>
                </button>
              )}
              {item.outOf && (
                <button className="note" type="button" onClick={() => onPickTransition(item.i)}>
                  <Icon d={P.swap} />
                  <span className="grow">
                    Out to segment {item.num + 1}: <b>{transitionLabel(item.outOf)}</b>
                  </span>
                  <span className="faint">Change</span>
                </button>
              )}
            </div>
          </>
        )}
        <div className="hr2" />
        <div className="row2">
          <button className="obtn sm grow" type="button" onClick={onDuplicate} disabled={!canDuplicate}>
            Duplicate
          </button>
          <button className="obtn sm grow" type="button" onClick={onSplit} disabled={!canSplit} title="Split at the playhead (S)">
            Split at playhead
          </button>
          <button className="obtn sm danger" type="button" onClick={onDelete} disabled={count < 2} title={count < 2 ? 'An edit keeps at least one segment' : 'Delete (⌫)'}>
            Delete
          </button>
        </div>
        <Note>Drag the cards in the Edit lane to change the order, or drag a segment's edges in the Source lane to trim it.</Note>
      </div>
    </>
  )
}

/** The selected transition: its style, length and audio crossfade. */
export const TransitionPanel = ({ index, transition, a, b, colors, onChange, onApplyAll }) => {
  const isCut = transition.type === 'cut'
  const max = maxTransition(a, b)
  const dText = isCut ? '0 s' : `${transition.duration.toFixed(1)} s`
  const pick = (type) => {
    if (type === transition.type) return
    if (type === 'cut') onChange({ type, duration: 0 }, 'tr-type')
    else onChange({ type, duration: isCut ? Math.min(0.5, max) : Math.min(transition.duration, max) }, 'tr-type')
  }
  return (
    <>
      <div className="e-ih">
        <h2>
          Transition {index + 1} → {index + 2}
        </h2>
      </div>
      <div className="e-ib">
        <div className="row2" style={{ gap: 8 }}>
          <span className="chipw" style={{ background: `${colors[a.id]}33`, boxShadow: `inset 0 0 0 1px ${colors[a.id]}`, padding: '0 10px' }}>
            <b>{index + 1}</b>&nbsp;{segmentName(a, index + 1)}
          </span>
          <Icon d={P.back} size={18} style={{ color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))', transform: 'scaleX(-1)', flex: 'none' }} />
          <span className="chipw" style={{ background: `${colors[b.id]}33`, boxShadow: `inset 0 0 0 1px ${colors[b.id]}`, padding: '0 10px' }}>
            <b>{index + 2}</b>&nbsp;{segmentName(b, index + 2)}
          </span>
        </div>
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>
            Style
          </div>
          <div className="tgrid">
            {TRANSITIONS.map(([id, name, bg]) => (
              <button key={id} className={`tt${transition.type === id ? ' on' : ''}`} type="button" aria-pressed={transition.type === id} onClick={() => pick(id)}>
                <span className="pv" style={{ background: bg }} />
                <span className="nm">{name}</span>
                <span className="ff tc">{id === 'cut' ? 'none' : id}</span>
              </button>
            ))}
          </div>
        </div>
        <div className="sec">
          <div className="row2">
            <label className="lbl grow" htmlFor="trdur" style={{ margin: 0 }}>
              Duration
            </label>
            <span className="tc" style={{ fontSize: 14, fontWeight: 600 }}>
              {dText}
            </span>
          </div>
          <input
            id="trdur"
            className="range"
            type="range"
            min={MIN_TRANSITION}
            max={max}
            step="0.1"
            value={isCut ? MIN_TRANSITION : transition.duration}
            disabled={isCut}
            onChange={(e) => onChange({ duration: Number(e.target.value) }, `tr-dur-${index}`)}
          />
          <div className="row2 faint" style={{ fontSize: 12, justifyContent: 'space-between' }}>
            <span>{MIN_TRANSITION} s</span>
            <span>up to {max} s here, half the shorter segment</span>
          </div>
        </div>
        <SwitchRow
          label="Crossfade the audio too"
          hint={isCut ? 'A cut has no overlap to fade over' : `acrossfade over the same ${dText}`}
          on={!isCut && transition.audio !== false}
          disabled={isCut}
          onChange={(on) => onChange({ audio: on })}
        />
        <Note>
          {isCut
            ? 'A cut goes straight from one segment to the next. Any transition but Cut means the edit is re-encoded when you save.'
            : `The two segments overlap while it plays, so the edit gets ${dText} shorter. Any transition but Cut means the edit is re-encoded when you save.`}
        </Note>
        <button className="obtn sm full" type="button" onClick={onApplyAll}>
          Use {TRANSITION_NAMES[transition.type]} for every transition
        </button>
      </div>
    </>
  )
}
