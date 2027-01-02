import React from 'react'
import Dialog from './Dialog'
import { MemoryNote, NotifyRow } from './ui'

/**
 * "Render this edit?": what the render will make, about how long it takes and how big
 * it is, and when it starts. items: [[bold, rest], ...]. stats: three
 * {label, value, sub}. notify: NotifyRow's props. memory: the server's answer on whether it
 * has enough to render this (EditorService.checkRender).
 */
const RenderConfirm = ({ items, stats, memory, notify, onCancel, onRender, busy }) => (
  <Dialog
    title="Render this edit?"
    sub="Fireshare makes a new file from your changes. The original stays as it is."
    onClose={onCancel}
    foot={
      <>
        <button className="obtn" type="button" onClick={onCancel}>
          Keep editing
        </button>
        <button className="wbtn" type="button" data-first onClick={onRender} disabled={busy || Boolean(memory?.refused)}>
          {busy ? 'Starting…' : 'Render'}
        </button>
      </>
    }
  >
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
      <MemoryNote {...memory} />
      {!memory?.refused && (
        <>
          <NotifyRow {...notify} />
          <div className="note" style={{ color: 'rgb(var(--fs-soft))' }}>
            You don't need to wait here. Viewers keep seeing the current version until the new one is ready, and you can follow it from any page.
          </div>
        </>
      )}
    </div>
  </Dialog>
)

export default RenderConfirm
