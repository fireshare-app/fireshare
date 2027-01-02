import React from 'react'
import { Note, Segmented } from './ui'
import { fmt, fmtShort } from './editModel'
import { TONEMAP_DESCRIPTIONS, TONEMAP_LABELS, deviceLabel } from '../modal/TonemapCompareModal'

const ORDER = ['bt2390', 'spline', 'bt2446a', 'hable', 'mobius', 'reinhard']

/** Tone mapping for an HDR video: whether the edit plays as SDR, with which curve, and
 * how the viewer compares it. */
const ColorPanel = ({ source, tonemap, caps, compare, onTonemap, onCompare, editLength }) => {
  if (!source.is_hdr) {
    return (
      <>
        <div className="e-ih">
          <h2>Color</h2>
        </div>
        <div className="e-ib">
          <Note>This video is SDR, so it plays the same on every screen. There is nothing to tone map.</Note>
        </div>
      </>
    )
  }
  const operators = Object.fromEntries((caps?.operators || []).map((o) => [o.id, o]))
  // What switching to SDR picks: the server's own choice, else the first curve its ffmpeg
  // can run. Null while the capabilities load, or when it can run none.
  const fallback = caps ? caps.auto_default || caps.operators.find((o) => o.available)?.id || null : null
  const cannot = Boolean(caps) && !fallback
  const on = Boolean(tonemap)
  const op = operators[tonemap]
  const device = deviceLabel(op)
  const format = source.hdr_format === 'hlg' ? 'HLG source (BT.2020)' : 'HDR10 source (PQ, BT.2020)'
  return (
    <>
      <div className="e-ih">
        <h2>Color</h2>
      </div>
      <div className="e-ib">
        <div className="sec">
          <div className="lbl">Dynamic range</div>
          <div className="card2">
            <div className="row2" style={{ gap: 10, alignItems: 'flex-start' }}>
              <span className="hdr">HDR</span>
              <span style={{ fontSize: 13, lineHeight: 1.5, color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))' }}>{format}. Most screens show it washed out.</span>
            </div>
            <Segmented
              label="How the edit plays"
              value={on ? 'tm' : 'keep'}
              onChange={(v) => onTonemap(v === 'tm' ? fallback : null)}
              options={[
                ['tm', 'Tone map to SDR', !on && !fallback],
                ['keep', 'Keep HDR'],
              ]}
            />
            {on && (
              <>
                <div>
                  <label className="lbl" htmlFor="op">
                    Operator
                  </label>
                  <select id="op" className="inp2" value={tonemap} onChange={(e) => onTonemap(e.target.value)}>
                    {ORDER.map((id) => {
                      const o = operators[id]
                      const where = deviceLabel(o)
                      return (
                        <option key={id} value={id} disabled={o && !o.available}>
                          {TONEMAP_LABELS[id]}
                          {id === fallback ? ' (default)' : ''}
                          {where ? ` · ${where}` : o && !o.available ? ' · not available' : ''}
                        </option>
                      )
                    })}
                  </select>
                </div>
                {device && (
                  <div className="row2" style={{ gap: 8 }}>
                    <span className="pillgray" style={{ color: 'rgb(var(--fs-text))' }}>
                      {device}
                    </span>
                    <span style={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))' }}>
                      {TONEMAP_LABELS[tonemap]} runs on {device === 'GPU' ? 'your GPU with libplacebo' : 'the CPU'}
                    </span>
                  </div>
                )}
                {op?.note && <span style={{ fontSize: 12, color: 'var(--fs-warn, #F5C3A3)', lineHeight: 1.5 }}>{op.note}</span>}
                <p style={{ margin: 0, fontSize: 13, lineHeight: 1.55, color: 'rgb(var(--fs-soft))' }}>{TONEMAP_DESCRIPTIONS[tonemap]}</p>
              </>
            )}
          </div>
        </div>
        {on && (
          <div className="sec">
            <div className="lbl" style={{ margin: 0 }}>
              Compare in the viewer
            </div>
            <Segmented
              label="Viewer compare"
              role="group"
              value={compare}
              onChange={onCompare}
              options={[
                ['split', 'Split'],
                ['off', 'Result only'],
              ]}
            />
            <span style={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))' }}>
              {compare === 'split'
                ? 'Pause, then drag the line in the viewer. Scrub the timeline to check bright and dark scenes.'
                : 'Pause to see the frame as the tone map makes it.'}
            </span>
          </div>
        )}
        <Note>
          {on
            ? `Applied when you save, as part of the render. Only what's in the edit is tone mapped: ${fmt(editLength)}, not the whole ${fmtShort(source.duration)}.`
            : cannot
              ? "This server's ffmpeg can't tone map (it has neither libplacebo nor zscale), so the edit keeps the HDR picture."
              : 'The edit keeps the HDR picture. Screens that cannot show HDR will show it washed out.'}
        </Note>
      </div>
    </>
  )
}

export default ColorPanel
