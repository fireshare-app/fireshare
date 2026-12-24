import React from 'react'
import Dialog from './Dialog'
import { MemoryNote, NotifyRow, Segmented, countWord, fmtBytes } from './ui'
import { fmtAbout, fmtShort, segmentLength, segmentName } from './editModel'
import { getPosterUrl } from '../../common/utils'

/** The game and tags a new video starts with. */
const Carried = ({ game, tags, children }) => (
  <div className="carry">
    {game && (
      <span className="chipw2">
        {game.icon_url && <img src={game.icon_url} alt="" onError={(e) => e.currentTarget.remove()} />}
        {game.name}
      </span>
    )}
    {tags.map((t) => (
      <span className="chipw2" key={t.id}>
        <i style={{ background: t.color }} />
        {t.name}
      </span>
    ))}
    <span className="faint" style={{ fontSize: 12.5 }}>
      {children}
    </span>
  </div>
)

const NoSpace = ({ many, size, room, children }) => (
  <div className="failbox" role="alert">
    <b>Not enough space for {many ? 'these videos' : 'this video'}</b>
    <span className="muted" style={{ fontSize: 13, lineHeight: 1.5 }}>
      {many ? 'They need' : 'It needs'} about {fmtBytes(size)} and there {room > 0 ? `is ${fmtBytes(room)} left` : 'is none left'}. Delete something first{children}.
    </span>
  </div>
)

/** "Save as a new video": its title and who sees it, and what it will take. */
export const SaveNewDialog = ({ source, title, isPrivate, game, tags, folder, est, plain, length, sourceLength, room, memory, videos, notify, busy, onCancel, onSave }) => {
  const [name, setName] = React.useState(videos ? 'Untitled montage' : `${title} (edit)`)
  const [visibility, setVisibility] = React.useState(isPrivate ? 'private' : 'public')
  const full = room !== null && est.size > room
  const refused = Boolean(memory?.refused)
  const submit = (e) => {
    e.preventDefault()
    if (!full && !refused && !busy) onSave({ title: name.trim() || title, private: visibility === 'private' })
  }
  return (
    <Dialog
      title="Save as a new video"
      sub={videos ? 'The videos it’s made from stay as they are.' : `“${source}” and its current version stay as they are.`}
      onClose={onCancel}
      foot={
        <>
          <button className="obtn" type="button" onClick={onCancel}>
            Keep editing
          </button>
          <button className="wbtn" type="submit" form="save-new" disabled={full || refused || busy}>
            {busy ? 'Starting…' : plain ? 'Save' : 'Render'}
          </button>
        </>
      }
    >
      <form className="db" id="save-new" onSubmit={submit}>
        <div className="sec">
          <label className="lbl" htmlFor="save-new-title" style={{ margin: 0 }}>
            Title
          </label>
          <input className="inp2" id="save-new-title" data-first value={name} maxLength={256} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>
            Visibility
          </div>
          <Segmented
            label="Visibility"
            value={visibility}
            onChange={setVisibility}
            options={[
              ['public', 'Public feed'],
              ['private', 'Private'],
            ]}
          />
        </div>
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>
            Carried over
          </div>
          <Carried game={game} tags={tags}>
            Saved in the same folder{folder ? `, ${folder}` : ''}
          </Carried>
        </div>
        <div className="est">
          <div>
            <div className="lbl">Rendering</div>
            <div className="v">{plain ? 'None' : fmtAbout(est.seconds)}</div>
            <div className="s">{plain ? 'a plain cut, takes seconds' : 'about, on this server'}</div>
          </div>
          <div>
            <div className="lbl">New file</div>
            <div className="v">{fmtBytes(est.size) || '—'}</div>
            <div className="s">{full ? `you have ${fmtBytes(room) || 'nothing'} left` : plain ? 'same quality' : 'about'}</div>
          </div>
          <div>
            <div className="lbl">Length</div>
            <div className="v">{fmtShort(length)}</div>
            <div className="s">from {videos ? `${videos} videos` : fmtShort(sourceLength)}</div>
          </div>
        </div>
        <MemoryNote {...memory} />
        {full ? (
          <NoSpace size={est.size} room={room}>
            {videos ? '' : ', or replace this video instead'}
          </NoSpace>
        ) : (
          !refused && <NotifyRow {...notify} />
        )}
      </form>
    </Dialog>
  )
}

/** "Save each segment as its own video": what each is called. */
export const SaveSplitDialog = ({ videoId, source, title, segments, sizes, colors, frameOf, montage, game, tags, room, memory, notify, busy, onCancel, onSave }) => {
  const [names, setNames] = React.useState(() => segments.map((s, i) => (s.name.trim() ? segmentName(s, i + 1) : `${title} (${i + 1})`)))
  const total = sizes.reduce((sum, s) => sum + (s || 0), 0)
  const full = room !== null && total > room
  const refused = Boolean(memory?.refused)
  const count = segments.length
  const submit = (e) => {
    e.preventDefault()
    if (!full && !refused && !busy) onSave({ titles: names.map((n) => n.trim()) })
  }
  return (
    <Dialog
      width={620}
      title="Save each segment as its own video"
      sub={`Each one is saved separately, so the transitions between them aren’t used. ${montage ? 'The videos they’re from stay as they are.' : `“${source}” stays as it is.`}`}
      onClose={onCancel}
      foot={
        <>
          <span className="grow muted" style={{ fontSize: 13, alignSelf: 'center' }}>
            {total ? `${fmtBytes(total)} in all` : ''}
          </span>
          <button className="obtn" type="button" onClick={onCancel}>
            Keep editing
          </button>
          <button className="wbtn" type="submit" form="save-split" disabled={full || refused || busy}>
            {busy ? 'Starting…' : `Save ${count} videos`}
          </button>
        </>
      }
    >
      <form className="db" id="save-split" onSubmit={submit}>
        <div className="splitlist">
          {segments.map((s, i) => (
            <div key={s.id}>
              <img src={frameOf(s) || getPosterUrl(s.source || videoId)} alt="" />
              <span className="segbadge" style={{ background: colors[s.id] }}>
                {i + 1}
              </span>
              <input
                className="inp2"
                aria-label={`Title of video ${i + 1}`}
                data-first={i === 0 ? true : undefined}
                value={names[i]}
                maxLength={256}
                onChange={(e) => setNames(names.map((n, k) => (k === i ? e.target.value : n)))}
              />
              <span className="tc">{fmtShort(segmentLength(s))}</span>
              <span className="muted sz">{fmtBytes(sizes[i]) || '—'}</span>
            </div>
          ))}
        </div>
        <Carried game={game} tags={tags}>
          {game || tags.length ? 'and its visibility are' : 'Its visibility is'} carried over to {count === 2 ? 'both' : `all ${countWord(count)}`}
        </Carried>
        <MemoryNote {...memory} />
        {full ? <NoSpace many size={total} room={room} /> : !refused && <NotifyRow {...notify} />}
      </form>
    </Dialog>
  )
}
