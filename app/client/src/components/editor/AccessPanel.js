import React from 'react'
import Icon, { P } from './icons'
import { Segmented } from './ui'
import { fmt } from './editModel'
import { getPublicWatchUrl } from '../../common/utils'
import PasswordCollectionsNote from '../modal/PasswordCollectionsNote'

/** Who can watch: the feed, the link, a password; the saved edit; deleting the video.
 * Visibility waits for Save; a password and deleting act at once, as they say. */
const AccessPanel = ({
  videoId,
  isPrivate,
  onPrivate,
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
            Visibility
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
          <span style={{ fontSize: 12.5, color: '#FFFFFF99', lineHeight: 1.5 }}>
            {isPrivate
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
              <Icon d={P.lock} size={16} style={{ color: '#FFFFFFB3' }} />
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
          <span style={{ fontSize: 12.5, color: '#FFFFFF99', lineHeight: 1.5 }}>
            {revealedPassword
              ? 'Copy it now: it is not shown again. The poster and preview clip stay public, so a shared link still shows a card.'
              : 'Takes effect at once. The poster and preview clip stay public, so a shared link still shows a card.'}
          </span>
          {hasPassword && passwordCollections?.length > 0 && <PasswordCollectionsNote collections={passwordCollections} />}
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
                <span style={{ fontSize: 12.5, color: '#FFFFFF80', lineHeight: 1.5 }}>
                  Viewers see the {fmt(edit.length)} edit. The original {fmt(edit.sourceLength)} file is kept, untouched.
                </span>
                <button className="obtn sm" type="button" style={{ alignSelf: 'flex-start' }} onClick={onRevert} disabled={reverting}>
                  Revert to original…
                </button>
              </>
            ) : (
              <>
                <span style={{ fontSize: 13.5 }}>No saved edit yet. This video plays the original.</span>
                <span style={{ fontSize: 12.5, color: '#FFFFFF80', lineHeight: 1.5 }}>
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
