import React from 'react'
import { SwitchRow } from './ui'

/**
 * "Render this edit?": what the render will make, about how long it takes and how big
 * it is, and when it starts. items: [[bold, rest], ...]. stats: three
 * {label, value, sub}.
 */
const RenderConfirm = ({ items, stats, notify, onNotify, notifyBlocked, onCancel, onRender, busy }) => {
  const renderRef = React.useRef(null)
  React.useEffect(() => {
    renderRef.current?.focus()
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        onCancel()
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [onCancel])
  return (
    <div className="scrim" onMouseDown={(e) => e.target === e.currentTarget && onCancel()}>
      <div className="dlg" role="dialog" aria-modal="true" aria-labelledby="cfh">
        <div className="dh">
          <h2 id="cfh">Render this edit?</h2>
          <p>Fireshare makes a new file from your changes. The original stays as it is.</p>
        </div>
        <div className="db">
          <ul className="cf">
            {items.map(([bold, rest]) => (
              <li key={bold}>
                <span className="dot" />
                <span>
                  <b>{bold}</b>
                  {rest}
                </span>
              </li>
            ))}
          </ul>
          <div className="est">
            {stats.map((s) => (
              <div key={s.label}>
                <div className="lbl">{s.label}</div>
                <div className="v">{s.value}</div>
                <div className="s">{s.sub}</div>
              </div>
            ))}
          </div>
          <SwitchRow
            label="Tell me when it's done"
            hint={notifyBlocked ? 'Notifications are blocked for this site in your browser settings' : "A browser notification, even if you've left this page"}
            on={notify && !notifyBlocked}
            disabled={notifyBlocked}
            onChange={onNotify}
          />
          <div className="note" style={{ color: '#CDD2D7' }}>
            You don't need to wait here. Viewers keep seeing the current version until the new one is ready, and you can follow it from any page.
          </div>
        </div>
        <div className="df">
          <button className="obtn" type="button" onClick={onCancel}>
            Keep editing
          </button>
          <button className="wbtn" type="button" ref={renderRef} onClick={onRender} disabled={busy}>
            {busy ? 'Starting…' : 'Render'}
          </button>
        </div>
      </div>
    </div>
  )
}

export default RenderConfirm
