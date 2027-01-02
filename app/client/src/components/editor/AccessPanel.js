import React from 'react'
import Icon, { P } from './icons'
import { Segmented, SwitchRow, trackSub } from './ui'
import { fmt } from './editModel'
import { getPublicWatchUrl } from '../../common/utils'
import PasswordCollectionsNote from '../modal/PasswordCollectionsNote'

/** Whether viewers may change the audio track, and which: the one that plays by itself always,
 * the rest by hand, since a voice track is easily forgotten about. */
const TrackChoice = ({ tracks, picked, onPicked, mixed, montage, keepsTracks }) => {
  const first = tracks.find((t) => t.default) || tracks[0]
  const on = picked !== null
  // An edit plays its own mix first, and has the recording's tracks only if it keeps them.
  const lost = mixed && !keepsTracks
  const rows = mixed ? [{ index: 'mix', name: 'Mix', sub: 'This edit’s own, plays first' }, ...tracks] : [first, ...tracks.filter((t) => t !== first)]
  let hint = `This recording has ${tracks.length} tracks. Viewers hear only ${mixed ? 'this edit’s mix' : first.name}.`
  if (on && montage) hint = 'Clips joined from several videos have only their own mix to play.'
  else if (on) hint = lost ? 'This edit leaves the original tracks out. Keep them under Audio to offer them.' : 'Viewers find the tracks you tick in the player’s settings.'
  return (
    <>
      <SwitchRow label="Choose the audio track" hint={hint} on={on} onChange={(yes) => onPicked(yes ? [] : null)} />
      {on && !lost && (
        <div className="sec" style={{ gap: 8 }}>
          {rows.map((t, i) => {
            const ticked = i === 0 || picked.includes(t.index)
            return (
              <button
                key={t.index}
                type="button"
                role="checkbox"
                aria-checked={ticked}
                className={`pick1${ticked ? ' on' : ''}`}
                disabled={i === 0}
                onClick={() => onPicked(ticked ? picked.filter((n) => n !== t.index) : [...picked, t.index].sort((a, b) => a - b))}
              >
                <span className={`tickbox${ticked ? ' on' : ''}`} />
                <span className="grow">
                  <span style={{ display: 'block', fontSize: 13.5, fontWeight: 600 }}>{t.name}</span>
                  <span style={{ display: 'block', fontSize: 11.5, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))', marginTop: 1 }}>
                    {t.sub || `${trackSub(t).split(' · ')[0]}${i === 0 ? ', plays first' : ''}`}
                  </span>
                </span>
              </button>
            )
          })}
          <span style={{ fontSize: 12.5, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))', lineHeight: 1.5 }}>
            Listen to a voice track before you share it. It can hold more than you remember saying.
          </span>
        </div>
      )}
    </>
  )
}

/** Who can watch: the feed, the link, a password; the saved edit; deleting the video.
 * Visibility waits for Save; a password and deleting act at once, as they say. */
const AccessPanel = ({
  videoId,
  isPrivate,
  onPrivate,
  commentsOff,
  onCommentsOff,
  linksOnly,
  tracks,
  audioTracksAllowed = true,
  viewerTracks,
  onViewerTracks,
  mixed,
  montage,
  keepsTracks,
  hasPassword,
  passwordCollections,
  onSetPassword,
  onGeneratePassword,
  onRemovePassword,
  revealedPassword,
  onCopy,
  edit,
  onRevert,
  reverting,
  onDelete,
}) => {
  const [password, setPassword] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const link = `${getPublicWatchUrl()}${videoId}`
  const run = async (fn) => {
    setBusy(true)
    try {
      await fn()
      setPassword('')
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <div className="e-ih">
        <h2>Access</h2>
      </div>
      <div className="e-ib">
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>
            Who can see it
          </div>
          <Segmented
            label="Visibility"
            value={isPrivate ? 'private' : 'public'}
            onChange={(v) => onPrivate(v === 'private')}
            options={[
              ['public', 'Public feed'],
              ['private', 'Private'],
            ]}
          />
          <span style={{ fontSize: 12.5, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))', lineHeight: 1.5 }}>
            {isPrivate && linksOnly
              ? 'Only links you create under Share open it, and it’s off the public feed. Public feed opens it to anyone. Changes apply when you save.'
              : isPrivate
              ? 'Only people with the link can watch, and it leaves the public feed. Changes apply when you save.'
              : 'Shows on the public feed and its game and tag pages. Changes apply when you save.'}
          </span>
        </div>
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>
            Link
          </div>
          <div className="linkf tc">
            <span className="grow">{link}</span>
            <button className="sq sm" type="button" aria-label="Copy link" title="Copy link" onClick={() => onCopy(link)}>
              <Icon d={P.copy} size={16} />
            </button>
          </div>
        </div>
        <div className="sec">
          <label className="lbl" htmlFor="pw" style={{ margin: 0 }}>
            Password protection
          </label>
          {revealedPassword ? (
            <div className="tcf">
              <span className="tc grow" style={{ fontSize: 14 }}>
                {revealedPassword}
              </span>
              <button className="ib2" type="button" aria-label="Copy the password" title="Copy" onClick={() => onCopy(revealedPassword, 'Password copied')}>
                <Icon d={P.copy} size={16} />
              </button>
            </div>
          ) : hasPassword ? (
            <div className="tcf">
              <Icon d={P.lock} size={16} style={{ color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))' }} />
              <span className="grow" style={{ fontSize: 14 }}>
                A password is set
              </span>
              <button className="obtn sm" type="button" disabled={busy} onClick={() => run(onRemovePassword)} style={{ border: 0 }}>
                Remove
              </button>
            </div>
          ) : (
            <form
              className="tcf"
              onSubmit={(e) => {
                e.preventDefault()
                if (password.trim()) run(() => onSetPassword(password.trim()))
              }}
            >
              <input id="pw" placeholder="Set a password…" aria-label="Password" value={password} autoComplete="new-password" onChange={(e) => setPassword(e.target.value)} />
              <button className="ib2" type="button" aria-label="Generate a password" title="Generate one" disabled={busy} onClick={() => run(onGeneratePassword)}>
                <Icon d={P.refresh} size={16} />
              </button>
              <button className="ib2" type="submit" aria-label="Set password" title="Set password" disabled={busy || !password.trim()}>
                <Icon d={P.check} size={16} />
              </button>
            </form>
          )}
          <span style={{ fontSize: 12.5, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))', lineHeight: 1.5 }}>
            {revealedPassword
              ? 'Copy it now: it is not shown again. The poster and preview clip stay public, so a shared link still shows a card.'
              : 'Takes effect at once. The poster and preview clip stay public, so a shared link still shows a card.'}
          </span>
          {hasPassword && passwordCollections?.length > 0 && <PasswordCollectionsNote collections={passwordCollections} />}
        </div>
        <div className="hr2" />
        <div className="sec" style={{ gap: 14 }}>
          <div className="lbl" style={{ margin: 0 }}>
            What viewers can do
          </div>
          <SwitchRow
            label="Comment on it"
            hint={commentsOff ? 'Comments already made are hidden, not deleted.' : 'You can delete any comment here.'}
            on={!commentsOff}
            onChange={(on) => onCommentsOff(!on)}
          />
          {audioTracksAllowed && tracks.length > 1 && (
            <TrackChoice
              tracks={tracks}
              picked={viewerTracks}
              onPicked={onViewerTracks}
              mixed={mixed}
              montage={montage}
              keepsTracks={keepsTracks}
            />
          )}
        </div>
        <div className="hr2" />
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>
            Edits
          </div>
          <div className="card2" style={{ gap: 8 }}>
            {edit ? (
              <>
                <span style={{ fontSize: 13.5 }}>{edit.text}</span>
                <span style={{ fontSize: 12.5, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))', lineHeight: 1.5 }}>
                  Viewers see the {fmt(edit.length)} edit. The original {fmt(edit.sourceLength)} file is kept, untouched.
                </span>
                <button className="obtn sm" type="button" style={{ alignSelf: 'flex-start' }} onClick={onRevert} disabled={reverting}>
                  Revert to original…
                </button>
              </>
            ) : (
              <>
                <span style={{ fontSize: 13.5 }}>No saved edit yet. This video plays the original.</span>
                <span style={{ fontSize: 12.5, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))', lineHeight: 1.5 }}>
                  After you save, Revert to original appears here and in the video modal. The original file is never changed.
                </span>
              </>
            )}
          </div>
        </div>
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>
            Danger zone
          </div>
          <button className="obtn sm danger" type="button" style={{ alignSelf: 'flex-start' }} onClick={onDelete}>
            <Icon d={P.trash} size={16} />
            Delete video…
          </button>
        </div>
      </div>
    </>
  )
}

export default AccessPanel
