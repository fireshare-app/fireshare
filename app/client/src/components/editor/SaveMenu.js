import React from 'react'
import Icon, { P } from './icons'

const NEEDS_UPLOAD = 'Needs the Upload permission. Ask an administrator.'

/** The Save button, with the other ways to save behind its arrow. */
const SaveMenu = ({ label, canSave, canSaveNew, segments, montage, broken, busy, onSave, onSaveNew, onSplit }) => {
  const [open, setOpen] = React.useState(false)
  const ref = React.useRef(null)
  const close = (focus) => {
    setOpen(false)
    if (focus) ref.current?.querySelector('.more')?.focus()
  }
  React.useEffect(() => {
    if (!open) return undefined
    ref.current.querySelector('[role=menuitem]:not(:disabled)')?.focus()
    const onDown = (e) => !ref.current?.contains(e.target) && setOpen(false)
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
  }, [open])
  const onKeyDown = (e) => {
    if (e.key === 'Escape') {
      e.stopPropagation()
      close(true)
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      e.stopPropagation()
      const items = [...ref.current.querySelectorAll('[role=menuitem]:not(:disabled)')]
      const at = items.indexOf(document.activeElement)
      items[(at + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus()
    } else if (e.key === 'Tab') close()
  }
  const item = (name, desc, disabled, act, on) => (
    <button
      className="mi savemi"
      type="button"
      role="menuitem"
      disabled={disabled}
      onClick={() => {
        close(true)
        act()
      }}
    >
      <span className="grow">
        <b>{name}</b>
        <small>{desc}</small>
      </span>
      <span className="okm">{on && <Icon d={P.check} size={18} />}</span>
    </button>
  )
  return (
    <span className="savegrp" ref={ref}>
      <button className="wbtn" type="button" onClick={onSave} disabled={!canSave || busy || broken}>
        {label}
        <kbd>⌘S</kbd>
      </button>
      <button className="wbtn more" type="button" disabled={busy || broken} aria-label="More ways to save" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon d={P.caret} size={20} />
      </button>
      {open && (
        <div className="menu" role="menu" aria-label="Ways to save" style={{ top: 44, right: 0, width: 384 }} onKeyDown={onKeyDown}>
          {montage
            ? item('Replace this video', 'A montage has no single original to replace.', true, onSave)
            : item('Replace this video', 'Same link, new version. The original is kept.', !canSave, onSave, true)}
          {item(
            'Save as a new video…',
            !canSaveNew ? NEEDS_UPLOAD : montage ? 'The videos it’s made from stay as they are.' : 'This video and its current version stay as they are.',
            !canSaveNew,
            onSaveNew,
            montage,
          )}
          {item(
            'Save each segment as its own video…',
            !canSaveNew ? NEEDS_UPLOAD : segments < 2 ? 'Add another segment to use this.' : `Makes ${segments} videos, named after their segments.`,
            !canSaveNew || segments < 2,
            onSplit,
          )}
        </div>
      )}
    </span>
  )
}

export default SaveMenu
