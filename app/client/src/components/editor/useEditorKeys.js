import React from 'react'

export const KEYS = [
  ['Play or pause', 'Space'],
  ['Back 5 s, stop, play faster', 'J K L'],
  ['Step one frame', ', .'],
  ['Mark in, mark out', 'I O'],
  ['Add a segment from in to out', '⏎'],
  ['Split at the playhead', 'S'],
  ['Blade, select', 'B V'],
  ['Delete the selection', '⌫'],
  ['Move a segment earlier, later', '⌥← ⌥→'],
  ['Previous, next segment', '↑ ↓'],
  ['Undo, redo', '⌘Z ⇧⌘Z'],
  ['Save and render', '⌘S'],
]

const editingTarget = (el) => el && (el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName))

/** The editor's keyboard shortcuts, KEYS above. `on` is what each does as the page is now. */
export const useEditorKeys = (on) => {
  const ref = React.useRef(null)
  ref.current = (e) => {
    if (on.dialog || editingTarget(e.target)) return
    const mod = e.metaKey || e.ctrlKey
    const k = e.key
    if (mod && k.toLowerCase() === 's') {
      e.preventDefault()
      on.save()
      return
    }
    if (mod && k.toLowerCase() === 'z') {
      e.preventDefault()
      if (!on.editing) return
      if (e.shiftKey) on.redo()
      else on.undo()
      return
    }
    if (mod && k.toLowerCase() === 'y') {
      e.preventDefault()
      if (on.editing) on.redo()
      return
    }
    if (mod || (e.altKey && !['ArrowLeft', 'ArrowRight'].includes(k))) return
    const handled = () => e.preventDefault()
    switch (k) {
      case ' ':
        handled()
        on.engine.toggle()
        return
      case 'k':
      case 'K':
        on.engine.pause()
        on.engine.setRate(1)
        return
      case 'l':
      case 'L':
        if (on.engine.playing) on.engine.setRate(on.engine.rate >= 4 ? 4 : on.engine.rate * 2)
        else {
          on.engine.setRate(1)
          on.engine.play()
        }
        return
      case 'j':
      case 'J':
        on.engine.setRate(1)
        on.engine.seek(on.engine.snapshot().t - 5)
        return
      case ',':
        on.engine.step(-1)
        return
      case '.':
        on.engine.step(1)
        return
      case 'Escape':
        on.blade(false)
        return
      case 'ArrowUp':
        handled()
        on.jump(-1)
        return
      case 'ArrowDown':
        handled()
        on.jump(1)
        return
      default:
    }
    if (!on.editing) return
    switch (k) {
      case 'i':
      case 'I':
        on.markIn()
        return
      case 'o':
      case 'O':
        on.markOut()
        return
      case 'Enter':
        // Return adds the segment even while a segment on the Source lane or a mark button
        // has focus, as clicking them gives them; any other button keeps Return.
        if (e.target.tagName === 'BUTTON' && !e.target.closest('.src .rgn, .e-trans .mk')) return
        handled()
        on.addSegment()
        return
      case 's':
      case 'S':
        on.split()
        return
      case 'b':
      case 'B':
        on.blade(true)
        return
      case 'v':
      case 'V':
        on.blade(false)
        return
      case 'Backspace':
      case 'Delete':
        handled()
        on.remove()
        return
      case 'ArrowLeft':
      case 'ArrowRight':
        if (e.altKey) {
          handled()
          on.move(k === 'ArrowLeft' ? -1 : 1)
        }
        return
      default:
    }
  }
  React.useEffect(() => {
    const onKey = (e) => ref.current(e)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
}
