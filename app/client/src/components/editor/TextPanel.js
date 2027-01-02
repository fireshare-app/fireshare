import React from 'react'
import Icon, { P } from './icons'
import { TcField } from './CutPanels'
import { MAX_TEXTS, MAX_TEXT_LENGTH, fmtShort } from './editModel'
import { MAX_SIZE, MIN_SIZE } from './TextLayer'
import { Note, Segmented, SwitchRow } from './ui'

const COLORS = [
  ['#FFFFFF', 'White'],
  ['rgb(var(--fs-panel))', 'Navy'],
  ['#FFDC48', 'Yellow'],
  ['#FF7A3C', 'Orange'],
  ['#FF5C7A', 'Red'],
  ['#4FD1C5', 'Teal'],
  ['rgb(var(--fs-link))', 'Blue'],
]
const ALIGNS = ['left', 'center', 'right']
/** The nine places: along the edges, a little in, and the middle. */
const PLACES = [0.14, 0.5, 0.84].flatMap((y) => [0.08, 0.5, 0.92].map((x, i) => ({ x, y, align: ALIGNS[i] })))
const placeName = (i) => `${['Top', 'Middle', 'Bottom'][Math.floor(i / 3)]} ${ALIGNS[i % 3]}`

/** What a new text looks like, until one has been made to take after. */
export const NEW_TEXT = { text: 'Your text', ...PLACES[7], size: 64, color: '#FFFFFF', back: 'outline', fade: true }

const TextPanel = ({ texts, selected, frame, undrawable, onSelect, onAdd, onChange, onDelete }) => {
  const text = texts.find((t) => t.id === selected)
  const input = React.useRef(null)
  // One just added has its words picked out, to be typed over.
  const known = React.useRef(new Set(texts.map((t) => t.id)))
  React.useEffect(() => {
    if (selected && !known.current.has(selected)) {
      input.current?.focus()
      input.current?.select()
    }
    known.current = new Set(texts.map((t) => t.id))
  }, [selected, texts])
  const set = (patch, key) => onChange(text.id, patch, key && `text-${key}-${text.id}`)
  if (!texts.length)
    return (
      <>
        <div className="e-ih">
          <h2>Text</h2>
        </div>
        <div className="e-ib">
          <div className="emptyp">
            <span>
              <Icon d={P.text} size={26} />
            </span>
            <b>Put words on the video</b>
            <p>A title, a score, a joke. Text starts at the playhead and you can drag it anywhere on the picture.</p>
            <button className="wbtn" type="button" onClick={onAdd}>
              <Icon d={P.plus} size={18} />
              Add text
            </button>
          </div>
        </div>
      </>
    )
  return (
    <>
      <div className="e-ih">
        <h2>Text</h2>
        <button className="obtn sm" type="button" onClick={onAdd} disabled={texts.length >= MAX_TEXTS}>
          <Icon d={P.plus} size={16} />
          Add text
        </button>
      </div>
      <div className="e-ib">
        <div className="txlist">
          {texts.map((t) => (
            <button key={t.id} type="button" className={t.id === selected ? 'on' : ''} aria-pressed={t.id === selected} onClick={() => onSelect(t.id)}>
              <Icon d={P.text} size={16} />
              <span className="grow">{t.text.trim() || 'Empty text'}</span>
              <span className="tc">{fmtShort(t.start)}</span>
            </button>
          ))}
        </div>
        {text && (
          <>
            <div className="sec">
              <label className="lbl" htmlFor="edtext" style={{ margin: 0 }}>
                Text
              </label>
              <textarea id="edtext" ref={input} className="inp2" rows={2} value={text.text} maxLength={MAX_TEXT_LENGTH} onChange={(e) => set({ text: e.target.value }, 'words')} />
            </div>
            {undrawable > 0 && <Note icon={P.warn}>Some of these characters, such as emoji, can’t be drawn and show as boxes.</Note>}
            <div className="sec">
              <div className="row2">
                <label className="grow lbl" htmlFor="edtextsize" style={{ margin: 0 }}>
                  Size
                </label>
                <span className="tc" style={{ fontSize: 13 }}>
                  {text.size}
                </span>
              </div>
              <input id="edtextsize" className="range" type="range" min={MIN_SIZE} max={MAX_SIZE} value={text.size} onChange={(e) => set({ size: Number(e.target.value) }, 'size')} />
            </div>
            <div className="row2" style={{ alignItems: 'flex-start', gap: 18 }}>
              <div className="sec grow">
                <div className="lbl" style={{ margin: 0 }}>
                  Color
                </div>
                <div className="swatches" role="radiogroup" aria-label="Color">
                  {COLORS.map(([c, n]) => (
                    <button key={c} type="button" role="radio" aria-checked={c === text.color} aria-label={n} title={n} style={{ background: c }} onClick={() => set({ color: c })} />
                  ))}
                </div>
              </div>
              <div className="sec">
                <div className="lbl" style={{ margin: 0 }}>
                  Position
                </div>
                <div className="posgrid" role="radiogroup" aria-label="Position">
                  {PLACES.map((place, i) => (
                    <button
                      key={i}
                      type="button"
                      role="radio"
                      aria-checked={place.x === text.x && place.y === text.y && place.align === text.align}
                      aria-label={placeName(i)}
                      onClick={() => set(place)}
                    />
                  ))}
                </div>
              </div>
            </div>
            <div className="sec">
              <div className="lbl" style={{ margin: 0 }}>
                Behind the text
              </div>
              <Segmented
                label="Behind the text"
                value={text.back}
                onChange={(back) => set({ back })}
                options={[
                  ['none', 'Nothing'],
                  ['outline', 'Outline'],
                  ['box', 'Box'],
                ]}
              />
            </div>
            <div className="row2">
              <TcField label="Start" value={text.start} onMinus={() => set({ start: text.start - frame }, 'start')} onPlus={() => set({ start: text.start + frame }, 'start')} />
              <TcField label="End" value={text.end} onMinus={() => set({ end: text.end - frame }, 'end')} onPlus={() => set({ end: text.end + frame }, 'end')} />
            </div>
            <SwitchRow label="Fade in and out" on={text.fade !== false} onChange={(fade) => set({ fade })} />
            <button className="obtn sm danger" type="button" style={{ alignSelf: 'flex-start' }} onClick={() => onDelete(text.id)}>
              <Icon d={P.trash} size={16} />
              Delete text
            </button>
          </>
        )}
      </div>
    </>
  )
}

export default TextPanel
