import React from 'react'
import { useEngine } from './media'
import { cropWindow } from './editModel'

/** The Frame tool's window over the whole picture: what of the segment at the playhead
 * stays in the frame. Dragged, or moved with the arrow keys. */
const CropLayer = ({ engine, lay, ratios, ratio, onFocus }) => {
  const { itemId } = useEngine(engine)
  const box = React.useRef(null)
  const item = lay.items.find((it) => it.id === itemId)
  if (!item) return null
  const win = cropWindow(ratios[item.source || ''] || 16 / 9, ratio, item.focus)
  if (win.size >= 0.99) return null
  const middle = win.across ? win.x + win.w / 2 : win.y + win.h / 2
  const move = (value) => onFocus(item.id, Math.min(1 - win.size / 2, Math.max(win.size / 2, value)))
  const drag = (e) => {
    if (e.button !== 0) return
    e.preventDefault()
    const el = e.currentTarget
    el.setPointerCapture(e.pointerId)
    const r = box.current.getBoundingClientRect()
    const place = (ev) => (win.across ? (ev.clientX - r.left) / r.width : (ev.clientY - r.top) / r.height)
    const held = place(e) - middle
    const onMove = (ev) => move(place(ev) - held)
    const up = () => {
      el.removeEventListener('pointermove', onMove)
      el.removeEventListener('pointerup', up)
      el.removeEventListener('pointercancel', up)
    }
    el.addEventListener('pointermove', onMove)
    el.addEventListener('pointerup', up)
    el.addEventListener('pointercancel', up)
  }
  const onKeyDown = (e) => {
    const by = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[e.key]
    if (!by || e.altKey) return
    e.preventDefault()
    e.stopPropagation()
    move(middle + by * (e.shiftKey ? 0.05 : 0.01))
  }
  const pct = (n) => `${n * 100}%`
  const before = win.across ? { left: 0, top: 0, bottom: 0, width: pct(win.x) } : { left: 0, right: 0, top: 0, height: pct(win.y) }
  const after = win.across ? { left: pct(win.x + win.w), top: 0, bottom: 0, right: 0 } : { left: 0, right: 0, top: pct(win.y + win.h), bottom: 0 }
  return (
    <div className="cropbox" ref={box}>
      <span className="cropdim" style={before} />
      <span className="cropdim" style={after} />
      <div className={`cropwin${win.across ? '' : ' down'}`} onPointerDown={drag} style={{ left: pct(win.x), width: pct(win.w), top: pct(win.y), height: pct(win.h) }}>
        <span
          className="focus"
          role="slider"
          tabIndex={0}
          aria-label="Focus point"
          aria-orientation={win.across ? 'horizontal' : 'vertical'}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(middle * 100)}
          onKeyDown={onKeyDown}
        />
      </div>
    </div>
  )
}

export default CropLayer
