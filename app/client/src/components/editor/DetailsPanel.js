import React from 'react'
import Icon, { P } from './icons'
import { fmt } from './editModel'
import GameSearch from '../game/GameSearch'
import { UploaderSelect } from '../user/UploaderPicker'
import { newTagOptions, sortTagsForGame, tagKey, tagNamed } from '../../common/tagGroups'

const tagName = (name) => (name || '').replace(/_/g, ' ')

/** Tags as chips, with a box to add more: an existing tag from the list, or a new one. */
const TagBox = ({ tags, allTags, game, onChange }) => {
  const [text, setText] = React.useState('')
  const [open, setOpen] = React.useState(false)
  const [active, setActive] = React.useState(0)
  const has = (name) => tags.some((t) => tagKey(t.name) === tagKey(name))
  const query = text.trim().toLowerCase()
  // The video's game's tags first, then general ones, then other games'.
  const matches = sortTagsForGame(allTags, game?.id)
    .filter((t) => !has(t.name) && (!query || t.name.toLowerCase().includes(query) || tagName(t.name).toLowerCase().includes(query)))
    .slice(0, 8)
  const options = [...matches, ...newTagOptions(text, [...allTags, ...tags], game)]
  const add = (name) => {
    if (name.trim() && !has(name)) onChange([...tags, tagNamed(name, allTags)])
  }
  const pick = (option) => (option.create ? onChange([...tags, option]) : add(option.name))
  const commit = () => {
    const option = open ? options[active] : null
    if (option && query && (option.create || option.name.toLowerCase().startsWith(query))) pick(option)
    else text.split(',').forEach(add)
    setText('')
    setActive(0)
  }
  return (
    <div className="tagbox">
      {tags.map((t) => {
        const c = t.color || 'rgb(var(--fs-accent))'
        return (
          <span key={t.id ?? `new-${t.name}`} className="chipw" style={{ background: `${c}26`, color: 'rgb(var(--fs-text))', boxShadow: `inset 3px 0 0 ${c}`, height: 24 }}>
            {tagName(t.name)}
            <button type="button" aria-label={`Remove the tag ${tagName(t.name)}`} onClick={() => onChange(tags.filter((x) => x !== t))}>
              ×
            </button>
          </span>
        )
      })}
      <input
        aria-label="Add a tag"
        placeholder={tags.length ? '' : 'Add a tag…'}
        value={text}
        maxLength={12}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 120)}
        onChange={(e) => {
          if (e.target.value.includes(',')) {
            e.target.value.split(',').slice(0, -1).forEach(add)
            setText(e.target.value.split(',').pop())
          } else setText(e.target.value)
          setOpen(true)
          setActive(0)
        }}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            e.preventDefault()
            if (open && options[active] && !query) pick(options[active])
            else commit()
          } else if (e.key === 'Backspace' && !text && tags.length) onChange(tags.slice(0, -1))
          else if (e.key === 'ArrowDown') {
            e.preventDefault()
            setActive((a) => Math.min(a + 1, options.length - 1))
          } else if (e.key === 'ArrowUp') {
            e.preventDefault()
            setActive((a) => Math.max(a - 1, 0))
          } else if (e.key === 'Escape') setOpen(false)
        }}
      />
      {open && options.length > 0 && (
        <div className="menu" role="listbox" aria-label="Tags">
          {options.map((t, i) => (
            <button
              key={t.id ?? t.create}
              className="mi"
              type="button"
              role="option"
              aria-selected={i === active}
              style={i === active ? { background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)' } : undefined}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                pick(t)
                setText('')
              }}
            >
              {!t.create && <span style={{ width: 8, height: 8, borderRadius: 2, background: t.color || 'rgb(var(--fs-accent))', flex: 'none' }} />}
              {t.create || tagName(t.name)}
              {t.game && !t.create && <span style={{ marginLeft: 'auto', paddingLeft: 12, fontSize: 11, color: 'rgb(var(--fs-text) / max(0.451, var(--fs-least, 0)))' }}>{t.game.name}</span>}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

/** The video's details. Nothing here is sent until Save. */
const DetailsPanel = ({ details, allTags, uploaders, posterUrl, thumbnail, onChange, onThumbnailFromPlayhead, onThumbnailFile, onThumbnailClear, hasCustomPoster, onError }) => {
  const fileRef = React.useRef(null)
  return (
    <>
      <div className="e-ih">
        <h2>Details</h2>
      </div>
      <div className="e-ib">
        <div className="sec">
          <label className="lbl" htmlFor="dt" style={{ margin: 0 }}>
            Title
          </label>
          <input id="dt" className="inp2" value={details.title} maxLength={500} onChange={(e) => onChange({ title: e.target.value })} />
        </div>
        <div className="sec">
          <label className="lbl" htmlFor="dd" style={{ margin: 0 }}>
            Description
          </label>
          <textarea id="dd" className="inp2" rows={4} value={details.description} placeholder="Add a description…" onChange={(e) => onChange({ description: e.target.value })} />
        </div>
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>
            Game
          </div>
          {details.game ? (
            <div className="gamebox">
              {details.game.icon_url ? (
                <img src={details.game.icon_url} alt="" onError={(e) => (e.currentTarget.style.visibility = 'hidden')} />
              ) : (
                <span style={{ width: 24, height: 24, borderRadius: 4, background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)', flex: 'none' }} aria-hidden="true" />
              )}
              <span className="grow" style={{ fontSize: 14, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                {details.game.name}
              </span>
              <button className="ib2 ghost" type="button" aria-label="Unlink game" style={{ width: 30, height: 30 }} onClick={() => onChange({ game: null })}>
                <Icon d={P.close} size={16} />
              </button>
            </div>
          ) : (
            <div className="gamesearch">
              <GameSearch onGameLinked={(game) => onChange({ game })} onError={onError} placeholder="Search for a game…" sx={{ width: '100%' }} />
            </div>
          )}
        </div>
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>
            Tags
          </div>
          <TagBox tags={details.tags} allTags={allTags} game={details.game} onChange={(tags) => onChange({ tags })} />
        </div>
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>
            Recorded
          </div>
          <div className="row2">
            <input className="inp2" type="date" value={details.date} aria-label="Recorded date" style={{ colorScheme: 'var(--fs-scheme, dark)' }} onChange={(e) => onChange({ date: e.target.value })} />
            <input
              className="inp2"
              type="time"
              value={details.time}
              aria-label="Recorded time"
              disabled={!details.date}
              style={{ colorScheme: 'var(--fs-scheme, dark)', width: 130, flex: 'none' }}
              onChange={(e) => onChange({ time: e.target.value })}
            />
          </div>
        </div>
        {uploaders && (
          <div className="sec">
            <div className="lbl" style={{ margin: 0 }}>
              Uploader
            </div>
            <UploaderSelect users={uploaders} value={details.uploader} onChange={(uploader) => onChange({ uploader })} />
          </div>
        )}
        <div className="hr2" />
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>
            Thumbnail
          </div>
          <div className="thumbbox" role="img" aria-label="Thumbnail">
            <img src={thumbnail?.preview || posterUrl} alt="" />
            {thumbnail?.at !== undefined && thumbnail?.at !== null && <span className="vchip">Frame at {fmt(thumbnail.at)}</span>}
            {thumbnail?.clear && <span className="vchip">Goes back to the generated poster when you save</span>}
          </div>
          <div className="row2">
            <button className="obtn sm grow" type="button" onClick={onThumbnailFromPlayhead}>
              <Icon d={P.camera} size={16} />
              Use the playhead frame
            </button>
            <button className="obtn sm grow" type="button" onClick={() => fileRef.current?.click()}>
              <Icon d={P.upload} size={16} />
              Upload image
            </button>
          </div>
          {(thumbnail?.file || (hasCustomPoster && !thumbnail?.clear)) && (
            <button className="obtn sm" type="button" style={{ alignSelf: 'flex-start' }} onClick={onThumbnailClear}>
              {thumbnail?.file ? 'Undo the new thumbnail' : 'Use the generated poster'}
            </button>
          )}
          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            hidden
            onChange={(e) => {
              const file = e.target.files?.[0]
              if (file) onThumbnailFile(file)
              e.target.value = ''
            }}
          />
        </div>
      </div>
    </>
  )
}

export default DetailsPanel
