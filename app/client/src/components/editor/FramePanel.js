import React from 'react'
import { SHAPES, cropWindow, segmentName, shapeOf } from './editModel'
import { Note, Segmented } from './ui'

const NAMES = { '16:9': 'Wide', '9:16': 'Vertical', '1:1': 'Square', '4:5': 'Portrait' }

/** The shape of the whole edit, and what of the selected segment stays in it. `own` is the
 * original's width over height, `ratio` the selected segment's own. */
const FramePanel = ({ frame, own, size, item, color, ratio, picture, count, montage, onFrame, onFocus, onApplyAll }) => {
  const natural = shapeOf(own)
  const shape = frame?.shape || natural || 'own'
  const plain = !frame
  const mode = frame?.mode || 'fill'
  const out = size.width / size.height
  const win = cropWindow(ratio, out, item.focus)
  const middle = win.across ? win.x + win.w / 2 : win.y + win.h / 2
  const crops = !plain && mode === 'fill'
  const tiles = [...(natural ? [] : [['own', 'Original', own]]), ...Object.entries(SHAPES).map(([k, r]) => [k, NAMES[k], r])]
  const pick = (k) => onFrame(k === 'own' || k === natural ? null : { shape: k, mode })
  const fitted = montage && plain ? 'fit' : mode
  const share = win.size < 1 ? ((win.x + win.y) / (1 - win.size)) * 100 : 50
  const sides = win.across ? 'sides' : 'top and bottom'
  return (
    <>
      <div className="e-ih">
        <h2>Frame</h2>
      </div>
      <div className="e-ib">
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>
            Shape of the video
          </div>
          <div className="shapes" role="radiogroup" aria-label="Shape" style={tiles.length > 4 ? { gridTemplateColumns: 'repeat(5,minmax(0,1fr))' } : undefined}>
            {tiles.map(([k, name, r]) => (
              <button key={k} type="button" role="radio" aria-checked={k === shape} className={`tt${k === shape ? ' on' : ''}`} onClick={() => pick(k)}>
                <span className="shp">
                  <i style={r >= 1 ? { width: 34, aspectRatio: r } : { height: 34, aspectRatio: r }} />
                </span>
                <span className="nm">{k === 'own' ? name : k}</span>
                <span className="ff">{k === 'own' ? 'as it is' : name}</span>
              </button>
            ))}
          </div>
        </div>
        {plain ? (
          <Note>
            {montage
              ? 'Clips of another shape are shown whole, over a blurred copy of themselves.'
              : 'This is the shape of the original, so nothing is cropped.'}
          </Note>
        ) : (
          <>
            <div className="sec">
              <div className="lbl" style={{ margin: 0 }}>
                How the picture fits
              </div>
              <Segmented
                label="Fit"
                value={mode}
                onChange={(m) => onFrame({ ...frame, mode: m })}
                options={[
                  ['fill', 'Fill'],
                  ['fit', 'Fit'],
                ]}
              />
              <span style={{ fontSize: 12.5, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))', lineHeight: 1.5 }}>
                {crops ? `Fills the frame and crops the ${sides}. Drag the frame on the video to choose what stays.` : 'Shows the whole picture over a blurred copy of itself.'}
              </span>
            </div>
            {crops && win.size < 0.99 && (
              <div className="sec">
                <div className="row2">
                  <span className="segbadge" style={{ background: color }}>
                    {item.num}
                  </span>
                  <span className="grow" style={{ fontSize: 13.5 }}>
                    Position in {segmentName(item, item.num)}
                  </span>
                  <button className="obtn sm" type="button" onClick={() => onFocus(0.5)}>
                    Center
                  </button>
                </div>
                <input
                  className="range"
                  type="range"
                  min={win.size / 2}
                  max={1 - win.size / 2}
                  step="0.005"
                  value={middle}
                  onChange={(e) => onFocus(Number(e.target.value))}
                  aria-label={win.across ? 'Position, left to right' : 'Position, top to bottom'}
                />
                {count > 1 && (
                  <button className="obtn sm" type="button" style={{ alignSelf: 'flex-start' }} onClick={onApplyAll}>
                    Use for every segment
                  </button>
                )}
              </div>
            )}
          </>
        )}
        <div className="hr2" />
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>
            Result
          </div>
          <div className="row2" style={{ gap: 16, alignItems: 'flex-start' }}>
            <div className="result" style={{ aspectRatio: out, ...(out >= 1 ? { width: 132 } : { height: 164 }) }}>
              {picture && fitted === 'fit' && <img src={picture} alt="" className="blur" />}
              {picture && (
                <img
                  src={picture}
                  alt=""
                  className={fitted === 'fit' ? 'fit' : undefined}
                  style={crops ? { objectPosition: win.across ? `${share}% 50%` : `50% ${share}%` } : undefined}
                />
              )}
            </div>
            <dl className="kv" style={{ gridTemplateColumns: '1fr', gap: '3px' }}>
              <dt>Size</dt>
              <dd className="l">
                {size.width} × {size.height}
              </dd>
              <dt style={{ marginTop: 8 }}>Applies to</dt>
              <dd className="l">The whole edit</dd>
            </dl>
          </div>
        </div>
      </div>
    </>
  )
}

export default FramePanel
