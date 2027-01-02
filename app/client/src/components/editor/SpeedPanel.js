import React from 'react'
import { SegmentHead } from './CutPanels'
import { SPEEDS, fmt, segmentName, speedOf } from './editModel'
import { Note, Segmented } from './ui'

const SMOOTH_FPS = 30

/** How fast the selected segment plays, and what becomes of its sound. */
const SpeedPanel = ({ item, color, canMove, onMove, fps, total, count, onSpeed, onAudio, onApplyAll }) => {
  const speed = speedOf(item)
  const at = SPEEDS.reduce((best, s, i) => (Math.abs(s - speed) < Math.abs(SPEEDS[best] - speed) ? i : best), 0)
  const normal = speed === 1
  const muted = item.audio === false
  // Slowed down this far, each frame of the video is still a frame of its own.
  const smooth = fps ? SMOOTH_FPS / Math.max(fps, SMOOTH_FPS) : 1
  return (
    <>
      <SegmentHead item={item} color={color} canMove={canMove} onMove={onMove} title={`Speed · ${segmentName(item, item.num)}`} />
      <div className="e-ib">
        <div className="sec" style={{ gap: 14 }}>
          <div className="row2" style={{ alignItems: 'baseline' }}>
            <span className="grow bigval">{speed}×</span>
            <span style={{ fontSize: 13, color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))' }}>{normal ? 'Normal speed' : speed < 1 ? 'Slow motion' : 'Sped up'}</span>
          </div>
          <div>
            <input
              className="range"
              type="range"
              min="0"
              max={SPEEDS.length - 1}
              step="1"
              value={at}
              onChange={(e) => onSpeed(SPEEDS[e.target.value])}
              aria-label="Speed"
              aria-valuetext={`${speed} times`}
            />
            <div className="stops">
              {SPEEDS.map((s, i) => (
                <button
                  key={s}
                  type="button"
                  tabIndex={-1}
                  className={s === speed ? 'on' : ''}
                  onClick={() => onSpeed(s)}
                  style={{ left: `calc(8px + (100% - 16px) * ${i / (SPEEDS.length - 1)})` }}
                >
                  {s}×
                </button>
              ))}
            </div>
          </div>
        </div>
        <div className="hr2" />
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>
            Sound
          </div>
          <Segmented
            label="Sound"
            value={muted ? 'mute' : 'pitch'}
            onChange={(v) => onAudio(v === 'pitch')}
            options={[
              ['pitch', 'Keep its pitch', normal],
              ['mute', 'Mute', normal],
            ]}
          />
          <span style={{ fontSize: 12.5, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))', lineHeight: 1.5 }}>
            {normal ? 'Choose a speed first.' : muted ? 'This segment plays without sound.' : 'Voices play slower or faster without sounding deeper or higher.'}
          </span>
        </div>
        <dl className="kv boxed">
          <dt>Before</dt>
          <dd className="tc">{fmt(item.out - item.in)}</dd>
          <dt>Now</dt>
          <dd className="tc">{fmt(item.dur)}</dd>
          <dt>Whole edit</dt>
          <dd className="tc">{fmt(total)}</dd>
        </dl>
        {speed < smooth && (
          <Note>
            This video is {Math.round(fps || SMOOTH_FPS)} fps, which stays smooth down to {Number(smooth.toFixed(2))}×. Slower than that repeats frames.
          </Note>
        )}
        {count > 1 && (
          <button className="obtn sm" type="button" style={{ alignSelf: 'flex-start' }} onClick={onApplyAll}>
            Use for every segment
          </button>
        )}
      </div>
    </>
  )
}

export default SpeedPanel
