import React from 'react'
import { useEngine } from './media'

const FADE = 0.3 // as the render's (video_edit.TEXT_FADE)
const SHARE = { left: 0, center: 0.5, right: 1 }
export const MIN_SIZE = 24
export const MAX_SIZE = 160

const opacityAt = (text, t) => {
  if (text.fade === false) return 1
  const fade = Math.min(FADE, (text.end - text.start) / 2) || 1
  return Math.min(1, Math.max(0, Math.min((t - text.start) / fade, (text.end - t) / fade)))
}

/** The texts at the playhead over the picture, and, for the one selected in the Text tool,
 * dragging it about and pulling its corners to size it. */
const TextLayer = ({ engine, texts, images, size, selected, editable, onSelect, onChange }) => {
  const { t, playing } = useEngine(engine)
  const layer = React.useRef(null)

  const follow = (e, move) => {
    e.preventDefault()
    e.stopPropagation()
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
      window.removeEventListener('pointercancel', up)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
    window.addEventListener('pointercancel', up)
  }
  const drag = (e, text) => {
    if (!editable || e.button !== 0) return
    onSelect(text.id)
    const box = layer.current.getBoundingClientRect()
    const from = { x: e.clientX, y: e.clientY }
    // The middle of the frame holds on to it a little.
    const settle = (v) => (Math.abs(v - 0.5) < 0.012 ? 0.5 : Math.round(Math.min(1, Math.max(0, v)) * 1000) / 1000)
    follow(e, (ev) => {
      onChange(text.id, { x: settle(text.x + (ev.clientX - from.x) / box.width), y: settle(text.y + (ev.clientY - from.y) / box.height) }, `text-move-${text.id}`)
    })
  }
  const resize = (e, text) => {
    const box = e.currentTarget.parentElement.getBoundingClientRect()
    const reach = (ev) => Math.hypot(ev.clientX - (box.left + box.width / 2), ev.clientY - (box.top + box.height / 2))
    const from = Math.max(reach(e), 1)
    follow(e, (ev) => onChange(text.id, { size: Math.round(Math.min(MAX_SIZE, Math.max(MIN_SIZE, (text.size * reach(ev)) / from))) }, `text-size-${text.id}`))
  }

  return (
    <div className="vtexts" ref={layer}>
      {texts.map((text) => {
        const image = images[text.id]
        const on = selected === text.id
        const here = t >= text.start - 1e-3 && t <= text.end + 1e-3
        if (!image || !text.text.trim() || !here) return null
        return (
          <div
            key={text.id}
            className={`vtext${on ? ' on' : ''}${editable ? ' ed-text' : ''}`}
            style={{
              left: `${text.x * 100}%`,
              top: `${text.y * 100}%`,
              width: `${(image.width / size.width) * 100}%`,
              transform: `translate(${-SHARE[text.align] * 100}%, -50%)`,
            }}
            onPointerDown={(e) => drag(e, text)}
          >
            {/* Whole while it is being worked on, so one that is fading can still be seen. */}
            <img src={image.url} alt={text.text} draggable={false} style={{ opacity: on && !playing ? 1 : opacityAt(text, t) }} />
            {on && ['nw', 'ne', 'sw', 'se'].map((k) => <span key={k} className={`hd h-${k}`} onPointerDown={(e) => resize(e, text)} />)}
          </div>
        )
      })}
    </div>
  )
}

export default TextLayer
