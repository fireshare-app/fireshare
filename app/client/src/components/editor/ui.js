import React from 'react'
import Icon, { P } from './icons'

// Small pieces the editor's panels share.

export const Switch = ({ on, onChange, label, disabled }) => (
  <button
    className={`sw${on ? ' on' : ''}`}
    type="button"
    role="switch"
    aria-checked={Boolean(on)}
    aria-label={label}
    disabled={disabled}
    onClick={() => onChange(!on)}
  />
)

/** A labelled switch: the label, a line under it, the switch. */
export const SwitchRow = ({ label, hint, on, onChange, disabled }) => (
  <div className="swrow">
    <div className="x">
      {label}
      {hint && <small>{hint}</small>}
    </div>
    <Switch on={on} onChange={onChange} label={label} disabled={disabled} />
  </div>
)

/** "Tell me when it's done", in the dialogs that start a render. */
export const NotifyRow = ({ on, blocked, onChange }) => (
  <SwitchRow
    label="Tell me when it's done"
    hint={blocked ? 'Notifications are blocked for this site in your browser settings' : "A browser notification, even if you've left this page"}
    on={on && !blocked}
    disabled={blocked}
    onChange={onChange}
  />
)

export const Note = ({ children, icon = P.info }) => (
  <div className="note">
    <Icon d={icon} />
    <span>{children}</span>
  </div>
)

/** A choice of two or more, as the mocks' segmented control. */
export const Segmented = ({ options, value, onChange, label, role = 'radiogroup' }) => (
  <div className="seg2" role={role} aria-label={label} style={{ display: 'flex' }}>
    {options.map(([key, text, disabled]) => (
      <button
        key={key}
        className={value === key ? 'on' : ''}
        type="button"
        style={{ flex: 1 }}
        role={role === 'radiogroup' ? 'radio' : undefined}
        aria-checked={role === 'radiogroup' ? value === key : undefined}
        aria-pressed={role === 'radiogroup' ? undefined : value === key}
        disabled={disabled}
        onClick={() => onChange(key)}
      >
        {text}
      </button>
    ))}
  </div>
)

export const StepIcon = ({ status }) => {
  if (status === 'done')
    return (
      <span className="ic done">
        <Icon d={P.check} size={14} />
      </span>
    )
  if (status === 'running') return <span className="ic run" aria-label="In progress" />
  if (status === 'failed')
    return (
      <span className="ic fail">
        <Icon d={P.close} size={14} />
      </span>
    )
  return <span className="ic q" aria-label={status === 'cancelled' ? 'Cancelled' : 'Waiting'} />
}

/** "186 MB", "2.1 GB". */
export const fmtBytes = (bytes) => {
  if (!Number.isFinite(bytes) || bytes <= 0) return null
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(bytes >= 1e10 ? 0 : 1)} GB`
  if (bytes >= 1e6) return `${Math.round(bytes / 1e6)} MB`
  return `${Math.max(1, Math.round(bytes / 1e3))} kB`
}

/** "1:41", the length of a step or a render. */
export const fmtElapsed = (seconds) => {
  if (!Number.isFinite(seconds) || seconds < 0) return ''
  if (seconds < 10) return `${seconds.toFixed(1)} s`
  if (seconds < 60) return `${Math.round(seconds)} s`
  const s = Math.round(seconds)
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const r = String(s % 60).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${r}` : `${m}:${r}`
}

export const CODEC_NAMES = { h264: 'H.264', hevc: 'HEVC', av1: 'AV1', vp9: 'VP9', vp8: 'VP8', mpeg4: 'MPEG-4', prores: 'ProRes' }
export const codecName = (codec) => (codec ? CODEC_NAMES[codec] || codec.toUpperCase() : null)

/** "Stereo · AAC 320 kb/s", what an audio track is. */
export const trackSub = (t) => {
  const layout =
    t.channels === 1
      ? 'Mono'
      : t.channels === 2
        ? 'Stereo'
        : t.layout && /\d\.\d/.test(t.layout)
          ? t.layout.replace(/\(.*\)/, '')
          : t.channels
            ? `${t.channels} channels`
            : null
  const codec = t.codec ? t.codec.toUpperCase().replace('PCM_S16LE', 'PCM') : null
  const rate = t.bitrate ? `${Math.round(t.bitrate / 1000)} kb/s` : null
  return [layout, [codec, rate].filter(Boolean).join(' ')].filter(Boolean).join(' · ')
}

const WORDS = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine']
/** A small number as a word, for the middle of a sentence. */
export const countWord = (n) => WORDS[n] || String(n)

/** "Game, Microphone and Discord". */
export const andList = (names) =>
  names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`

/** What the server says about a render it hasn't the memory for: refused, or only a warning.
 * Nothing without a message. */
export const MemoryNote = ({ refused, message }) =>
  message ? (
    <div className="failbox" role="alert">
      <b>{refused ? 'Too large to edit on this server' : 'This server is short of memory for this edit'}</b>
      <span className="muted" style={{ fontSize: 13, lineHeight: 1.5 }}>
        {message}
      </span>
    </div>
  ) : null
