import React from 'react'

/** The editor's dialog: a title, what it is about, and its buttons along the bottom.
 * Escape and a click outside it close it. Its middle scrolls when it is taller than the
 * window. */
const Dialog = ({ title, sub, width, foot, onClose, children }) => {
  const ref = React.useRef(null)
  const id = React.useId()
  const close = React.useRef(onClose)
  close.current = onClose
  React.useEffect(() => {
    const before = document.activeElement
    const first = ref.current.querySelector('[data-first]')
    first?.focus()
    first?.select?.()
    const onKey = (e) => {
      if (e.key !== 'Escape') return
      e.stopPropagation()
      close.current()
    }
    window.addEventListener('keydown', onKey, true)
    return () => {
      window.removeEventListener('keydown', onKey, true)
      before?.focus?.()
    }
  }, [])
  return (
    <div className="scrim" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="dlg flexdlg" role="dialog" aria-modal="true" aria-labelledby={id} style={width ? { width } : undefined} ref={ref}>
        <div className="dh">
          <h2 id={id}>{title}</h2>
          {sub && <p>{sub}</p>}
        </div>
        {children}
        <div className="df">{foot}</div>
      </div>
    </div>
  )
}

export default Dialog
