import React from 'react'
import Icon, { P } from './icons'
import { WaveCanvas, cellAt, useEngine, useWidth } from './media'
import { MIN_SEGMENT, MIN_TEXT_TIME, fmt, fmtShort, fromRaw, programTime, rulerStep, segmentName, speedOf, toRaw, transitionLabel } from './editModel'

// The filmstrip's frames are 16:9; a lane shows as many as fit at that shape.
const FRAME_ASPECT = 16 / 9
const CARD_THUMB_H = 46
const frameCount = (width, height) => Math.max(1, Math.round((width || 0) / (height * FRAME_ASPECT)))
/** `count` frames from source time `from` to `to`, each the one at its middle. */
const framesAt = (cells, from, to, count, duration) =>
  Array.from({ length: count }, (_, i) => cellAt(cells, from + ((to - from) * (i + 0.5)) / count, duration))
const frameStyle = (url) => (url ? { backgroundImage: `url(${url})`, backgroundSize: 'cover', backgroundPosition: 'center' } : undefined)

const SNAP_PX = 8

// Waveforms are drawn in decibels from FLOOR_DB to 0, so quiet tracks (a voice chat, a
// microphone) still show their shape; `db` is a track's level in the mix.
const FLOOR_DB = 48
const level = (peak, db = 0) => (peak > 0 ? Math.min(1, Math.max(0, (20 * Math.log10(peak) + db + FLOOR_DB) / FLOOR_DB)) : 0)

/** The playheads: on the ruler and source lane at the source time, and on the edit lane
 * at the edit's time. Their own component, so only they move as the video plays. */
const Playheads = ({ engine, sourceKey, duration, rawTotal, scrollRef, follow, editTop }) => {
  const s = useEngine(engine)
  const here = s.sourceKey === sourceKey
  const srcPct = (s.source / Math.max(duration, 0.001)) * 100
  const rawPct = s.raw === null ? null : (s.raw / Math.max(rawTotal, 0.001)) * 100
  // Keep the playhead in view while it plays on a zoomed timeline.
  React.useEffect(() => {
    const el = scrollRef.current
    if (!el || !follow || !s.playing || !here) return
    const x = (srcPct / 100) * el.scrollWidth
    if (x < el.scrollLeft + 40 || x > el.scrollLeft + el.clientWidth - 40) el.scrollLeft = x - el.clientWidth / 3
  }, [srcPct, s.playing, follow, scrollRef, here])
  return (
    <>
      {here && <span className="ph" style={{ left: `${srcPct}%`, top: 2, height: 24 + 104 - 6 }} />}
      {rawPct !== null && (
        <span className="ph" style={{ left: `calc(${rawPct}% * var(--seqw))`, top: editTop - 6, height: 96 + 10 }} />
      )}
    </>
  )
}

/** The texts, each where and for as long as it shows, on the scale of the cards below. */
const TextLane = ({ lay, texts, selected, readOnly, onSelect, onChange, onSeek }) => {
  const lane = React.useRef(null)
  const pct = (t) => (toRaw(lay, t) / Math.max(lay.rawTotal, 0.001)) * 100
  const start = (e, text, part) => {
    if (e.button !== 0 || readOnly) return
    e.preventDefault()
    e.stopPropagation()
    onSelect(text.id)
    const r = lane.current.getBoundingClientRect()
    const at = (ev) => fromRaw(lay, (Math.min(Math.max(ev.clientX - r.left, 0), r.width) / r.width) * lay.rawTotal)
    const from = at(e)
    let moved = false
    const move = (ev) => {
      const by = at(ev) - from
      if (!moved && Math.abs(ev.clientX - e.clientX) < 3) return
      moved = true
      const length = text.end - text.start
      if (part === 'start') onChange(text.id, { start: Math.min(text.start + by, text.end - MIN_TEXT_TIME) }, `text-start-${text.id}`)
      else if (part === 'end') onChange(text.id, { end: Math.max(text.end + by, text.start + MIN_TEXT_TIME) }, `text-end-${text.id}`)
      else {
        const next = Math.min(Math.max(text.start + by, 0), Math.max(lay.total - length, 0))
        onChange(text.id, { start: next, end: next + length }, `text-slide-${text.id}`)
      }
    }
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
      if (!moved) onSeek(Math.min(text.start + Math.min(0.31, (text.end - text.start) / 2), lay.total))
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }
  return (
    <div className="txlane" ref={lane}>
      {!texts.length && <span className="txhint">Text you add shows here</span>}
      {texts.map((t) => (
        <button
          key={t.id}
          type="button"
          className={t.id === selected ? 'on' : ''}
          style={{ left: `${pct(t.start)}%`, width: `${Math.max(pct(Math.min(t.end, lay.total)) - pct(t.start), 0.4)}%` }}
          aria-label={`Text ${t.text.trim() || 'with nothing in it'}, ${fmt(t.start)} to ${fmt(t.end)}`}
          onPointerDown={(e) => start(e, t, 'all')}
          onClick={(e) => e.detail === 0 && onSelect(t.id)}
        >
          <Icon d={P.text} size={13} />
          <span>{t.text.trim() || 'Empty text'}</span>
          {!readOnly && (
            <>
              <i className="tl" onPointerDown={(e) => start(e, t, 'start')} />
              <i className="tr" onPointerDown={(e) => start(e, t, 'end')} />
            </>
          )}
        </button>
      ))}
    </div>
  )
}

/** The sound of one segment, along the foot of its card in the edit lane. */
const CARD_WAVE_H = 20
const cardWaveColor = () => ['rgb(var(--fs-tint, var(--fs-text)) / .75)', true]
const cardWaveHeight = (v) => Math.round(1 + level(v) * (CARD_WAVE_H - 3))
const CardWave = ({ peaks, from, to, duration }) => {
  const part = React.useMemo(() => {
    if (!peaks?.length) return null
    const at = (t) => (t / Math.max(duration, 0.001)) * peaks.length
    const start = Math.min(peaks.length - 1, Math.floor(at(from)))
    return peaks.slice(start, Math.max(start + 1, Math.ceil(at(to))))
  }, [peaks, from, to, duration])
  if (!part) return null
  return <WaveCanvas className="cwave" height={CARD_WAVE_H} peaks={part} colorAt={cardWaveColor} heightOf={cardWaveHeight} />
}

const Timeline = ({
  engine,
  duration,
  source,
  sources,
  clips,
  strips,
  texts,
  textSelected,
  showTexts,
  edit,
  lay,
  colors,
  cells,
  peaks,
  trackPeaks,
  tracks,
  trackAudible,
  tool,
  view,
  selection,
  marks,
  snap,
  blade,
  zoom,
  rendering,
  renderedSeconds,
  readOnly,
  onSelect,
  onSeekSource,
  onSeekProgram,
  onTrim,
  onReorder,
  onSplitAt,
  onAddSegment,
  canAdd,
  onAddClips,
  canAddClips,
  onSource,
  onText,
  onTextChange,
}) => {
  const scrollRef = React.useRef(null)
  const srcRef = React.useRef(null)
  const seqRef = React.useRef(null)
  const laneWidth = useWidth(srcRef)
  const [drag, setDrag] = React.useState(null)
  const [over, setOver] = React.useState(null)
  const selId = selection?.kind === 'seg' ? selection.id : null
  const selTr = selection?.kind === 'tr' ? selection.index : null
  const D = Math.max(duration, 0.001)
  const pct = (t) => (t / D) * 100
  const audioTool = tool === 'audio' && tracks.length > 1
  // The source lane shows one video at a time: the segments cut from it.
  const onLane = lay.items.filter((it) => (it.source || '') === source)
  const montage = sources.length > 1

  // ── Ruler ──
  const step = rulerStep(duration, laneWidth || 800)
  const ticks = []
  for (let t = 0; t <= duration + 1e-6; t += step / 4) {
    const major = Math.abs(t / step - Math.round(t / step)) < 1e-6
    ticks.push({ t, major, label: major && pct(t) < 97 })
  }

  // ── Source lane ──
  const timeAt = (clientX) => {
    const r = srcRef.current.getBoundingClientRect()
    return Math.min(Math.max(((clientX - r.left) / r.width) * duration, 0), duration)
  }
  const sorted = onLane.slice().sort((a, b) => a.in - b.in)
  const gaps = []
  let last = 0
  for (const it of sorted) {
    if (it.in > last) gaps.push([last, it.in])
    last = Math.max(last, it.out)
  }
  if (last < duration) gaps.push([last, duration])

  const scrub = (e, seek) => {
    if (e.button !== 0) return
    e.preventDefault()
    seek(timeAt(e.clientX))
    const move = (ev) => seek(timeAt(ev.clientX))
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }

  const snapPoints = (exceptId) => {
    const now = engine.snapshot()
    const pts = [0, duration]
    if (now.sourceKey === source) pts.push(now.source)
    if (marks.in !== null) pts.push(marks.in)
    if (marks.out !== null) pts.push(marks.out)
    for (const it of onLane) if (it.id !== exceptId) pts.push(it.in, it.out)
    return pts
  }

  const startTrim = (e, item, side) => {
    e.stopPropagation()
    e.preventDefault()
    onSelect({ kind: 'seg', id: item.id })
    const pts = snap ? snapPoints(item.id) : []
    const pxPerSec = (srcRef.current.getBoundingClientRect().width || 1) / D
    const move = (ev) => {
      let t = timeAt(ev.clientX)
      for (const p of pts) if (Math.abs(p - t) * pxPerSec <= SNAP_PX) t = p
      if (side === 'in') t = Math.min(t, item.out - MIN_SEGMENT)
      else t = Math.max(t, item.in + MIN_SEGMENT)
      onTrim(item.id, side, t)
    }
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }

  const colorAt = React.useCallback(
    (frac) => {
      const t = frac * duration
      const hit = lay.items.find((it) => (it.source || '') === source && t >= it.in && t <= it.out)
      return hit ? [colors[hit.id], true] : ['rgb(var(--fs-tint, var(--fs-text)) / .2)', false]
    },
    [lay, colors, duration, source],
  )
  const mainHeight = React.useCallback((v, inside) => Math.round(5 + level(v) * (inside ? 34 : 24)), [])
  const trackColor = (index) => (frac) => {
    const t = frac * duration
    const hit = onLane.find((it) => t >= it.in && t <= it.out)
    return hit && trackAudible(index) ? [colors[hit.id], true] : ['rgb(var(--fs-tint, var(--fs-text)) / .28)', false]
  }
  const laneH = Math.max(14, Math.floor(60 / Math.max(tracks.length, 1)))
  const trackHeight = (db) => (v) => Math.max(1, Math.round(level(v, db) * (laneH - 2)))

  // ── Edit lane ──
  const renderedAt = renderedSeconds ?? 0
  const cardProgress = (it) =>
    rendering ? Math.min(100, Math.max(0, ((renderedAt - it.progStart) / Math.max(it.dur, 0.001)) * 100)) : 0

  const dropOn = (index) => (e) => {
    e.preventDefault()
    if (drag !== null && drag !== index) onReorder(drag, index)
    setDrag(null)
    setOver(null)
  }

  const stripH = audioTool ? 32 : 50
  const dimBg = audioTool ? 'rgb(var(--fs-well) / 0.45)' : 'rgb(var(--fs-well) / 0.7)'
  // The edit lane is narrower than the source lane by the Add segment button.
  const seqShare = laneWidth ? Math.max(0, (laneWidth - 130) / laneWidth) : 1

  const rows = showTexts ? { gridTemplateRows: '24px 104px 10px 32px 112px' } : undefined

  return (
    <>
    {montage && (
      <div className="srctabs" role="tablist" aria-label="Videos in this montage">
        {sources.map((key) => {
          const clip = clips[key]
          const on = key === source
          return (
            <button key={key || 'own'} type="button" role="tab" aria-selected={on} className={`${on ? 'on' : ''}${clip?.gone ? ' gone' : ''}`} onClick={() => onSource(key)}>
              {clip?.gone ? <Icon d={P.warn} size={15} /> : <img src={clip?.poster} alt="" />}
              <span>{(clip?.gone && lay.items.find((it) => it.source === key)?.name) || clip?.title || '…'}</span>
              <em>{lay.items.filter((it) => (it.source || '') === key).length}</em>
            </button>
          )
        })}
        <button type="button" className="add" onClick={onAddClips} disabled={!canAddClips}>
          <Icon d={P.plus} size={16} />
          Add clips
        </button>
      </div>
    )}
    <div className="e-lanes">
      <div className="lanecol" style={rows}>
        <div />
        <div className="lh">
          Source<span>{fmtShort(duration)} · {montage ? `${sources.indexOf(source) + 1} of ${sources.length}` : 'the whole file'}</span>
        </div>
        <div />
        {showTexts && <div className="lh">Text</div>}
        <div className="lh">
          Edit<span>{fmt(lay.total)} · in this order</span>
        </div>
      </div>
      <div className="lscroll" ref={scrollRef}>
        <div className="linner" style={{ width: `${zoom * 100}%`, '--seqw': seqShare, ...rows }}>
          <div className="ruler" aria-hidden="true" onPointerDown={(e) => scrub(e, onSeekSource)}>
            {ticks.map((k) => (
              <span key={k.t} className="tick" style={{ left: `${pct(k.t)}%`, height: k.major ? 10 : 5 }}>
                {k.label && <b className="tc">{fmtShort(k.t)}</b>}
              </span>
            ))}
          </div>

          <div
            className={`src${blade ? ' blade' : ''}`}
            ref={srcRef}
            onPointerDown={(e) => {
              if (e.target !== e.currentTarget && !e.target.closest('.strip,.wave,.trlanes')) return
              if (blade) {
                const t = timeAt(e.clientX)
                const hit = onLane.find((it) => it.id === selId && t > it.in && t < it.out) || onLane.find((it) => t > it.in && t < it.out)
                if (hit) onSplitAt(hit.id, t)
                return
              }
              scrub(e, onSeekSource)
            }}
          >
            <div className="strip" aria-hidden="true" style={{ height: stripH }}>
              {framesAt(cells, 0, duration, frameCount(laneWidth, stripH), duration).map((c, i) => (
                <i key={i} style={frameStyle(c)} />
              ))}
            </div>
            {audioTool ? (
              <div className="trlanes" aria-hidden="true" style={{ borderRadius: '0 0 6px 6px', overflow: 'hidden' }}>
                {tracks.map((t) => (
                  <WaveCanvas
                    key={t.index}
                    className="trl"
                    height={laneH}
                    peaks={trackPeaks[t.index]}
                    colorAt={trackColor(t.index)}
                    heightOf={trackHeight(t.db ?? 0)}
                    style={{ opacity: trackAudible(t.index) ? 1 : 0.35, height: laneH }}
                  >
                    <span>
                      {t.index + 1} {t.name}
                    </span>
                  </WaveCanvas>
                ))}
              </div>
            ) : (
              <WaveCanvas className="wave" height={42} peaks={peaks[source]} colorAt={colorAt} heightOf={mainHeight} style={{ position: 'relative' }} />
            )}
            {gaps.map(([a, b]) => (
              <span key={`${a}-${b}`} className="dim" style={{ left: `${pct(a)}%`, width: `${pct(b - a)}%`, background: dimBg }} />
            ))}
            {onLane.map((it) => {
              const sel = it.id === selId
              const c = colors[it.id]
              return (
                <button
                  key={it.id}
                  className="rgn"
                  type="button"
                  style={{ left: `${pct(it.in)}%`, width: `${pct(it.out - it.in)}%`, zIndex: sel ? 3 : 2 }}
                  aria-label={`Segment ${it.num}, ${segmentName(it, it.num)}, ${fmt(it.in)} to ${fmt(it.out)}`}
                  onPointerDown={(e) => {
                    if (e.button !== 0 || e.target.classList.contains('h')) return
                    const t = timeAt(e.clientX)
                    if (blade) {
                      e.preventDefault()
                      onSplitAt(it.id, t)
                      return
                    }
                    onSelect({ kind: 'seg', id: it.id })
                    if (view === 'program') onSeekProgram(programTime(it, t))
                    else onSeekSource(t)
                  }}
                >
                  <span
                    className="fill"
                    style={{ background: `${c}${sel ? '47' : '26'}`, boxShadow: sel ? `inset 0 0 0 2px ${c}` : `inset 0 2px 0 ${c}` }}
                  />
                  <span className="num" style={{ background: c }}>
                    {it.num}
                  </span>
                  {sel && !blade && (
                    <>
                      <span className="h l" style={{ background: c }} onPointerDown={(e) => startTrim(e, it, 'in')} title="Drag to trim the start" />
                      <span className="h r" style={{ background: c }} onPointerDown={(e) => startTrim(e, it, 'out')} title="Drag to trim the end" />
                    </>
                  )}
                </button>
              )
            })}
            {marks.in !== null && marks.out !== null && marks.out > marks.in && (
              <span className="mark" aria-hidden="true" style={{ left: `${pct(marks.in)}%`, width: `${pct(marks.out - marks.in)}%` }} />
            )}
            {marks.in !== null && (
              <span className="mkline in" aria-hidden="true" style={{ left: `${pct(marks.in)}%` }}>
                <b>In</b>
              </span>
            )}
            {marks.out !== null && (
              <span className="mkline out" aria-hidden="true" style={{ left: `${pct(marks.out)}%` }}>
                <b>Out</b>
              </span>
            )}
          </div>

          <div />

          {showTexts && (
            <TextLane lay={lay} texts={texts} selected={textSelected} readOnly={readOnly} onSelect={onText} onChange={onTextChange} onSeek={onSeekProgram} />
          )}
          <div className="seqwrap">
            <div className="seq" ref={seqRef}>
              {lay.items.map((it, i) => {
                const prog = cardProgress(it)
                const cls = [
                  'card',
                  it.id === selId && 'sel',
                  over === i && drag !== null && drag !== i && 'drop',
                  drag === i && 'drag',
                ]
                  .filter(Boolean)
                  .join(' ')
                const cardWidth = (laneWidth * seqShare * it.dur) / Math.max(lay.total, 0.001)
                const clip = clips[it.source || '']
                const pace = speedOf(it) === 1 ? null : `${speedOf(it)}×`
                const silent = it.audio === false
                return (
                  <button
                    key={it.id}
                    className={cls}
                    type="button"
                    style={{ flex: `${it.dur} 1 0px` }}
                    draggable={!readOnly}
                    onClick={() => {
                      onSelect({ kind: 'seg', id: it.id })
                      if (view === 'program') onSeekProgram(it.progStart)
                    }}
                    onDragStart={(e) => {
                      try {
                        e.dataTransfer.effectAllowed = 'move'
                        e.dataTransfer.setData('text/plain', it.id)
                      } catch {
                        // Some browsers refuse setData on drag start; the state carries it.
                      }
                      setDrag(i)
                    }}
                    onDragOver={(e) => {
                      e.preventDefault()
                      if (over !== i) setOver(i)
                    }}
                    onDrop={dropOn(i)}
                    onDragEnd={() => {
                      setDrag(null)
                      setOver(null)
                    }}
                    aria-label={`Segment ${it.num}, ${segmentName(it, it.num)}, ${fmt(it.dur)}. Drag to reorder.`}
                  >
                    <span className="th">
                      <span className="thf" aria-hidden="true">
                        {framesAt(strips[it.source || ''] || [], it.in, it.out, frameCount(cardWidth, CARD_THUMB_H), clip?.duration || 1).map((c, k) => (
                          <i key={k} style={frameStyle(c)} />
                        ))}
                      </span>
                      {!silent && <CardWave peaks={peaks[it.source || '']} from={it.in} to={it.out} duration={clip?.duration || 1} />}
                      <span className="bar" style={{ background: colors[it.id] }} />
                      <span className="badge2" style={{ background: colors[it.id] }}>
                        {it.num}
                      </span>
                      <Icon d={P.grip} className="mic grip" size={18} />
                      {(pace || silent || montage) && (
                        <span className={`cardtag${montage ? ' src2' : ''}${clip?.gone ? ' bad' : ''}`}>
                          {clip?.gone && <Icon d={P.warn} size={12} />}
                          {pace && <b>{pace}</b>}
                          {silent && <Icon d={P.mutedSpeaker} size={13} />}
                          {montage && <span>{clip?.title || '…'}</span>}
                        </span>
                      )}
                      {rendering && (
                        <>
                          <span className="rdim" style={{ width: `${100 - prog}%` }} />
                          <span className="rprog" style={{ width: `${prog}%` }} />
                        </>
                      )}
                    </span>
                    <span className="meta">
                      <span className="n">{segmentName(it, it.num)}</span>
                      <span className="d tc">{fmt(it.dur)}</span>
                    </span>
                  </button>
                )
              })}
              {edit.transitions.map((t, i) => (
                <button
                  key={`tr-${edit.segments[i].id}-${edit.segments[i + 1].id}`}
                  className={`trx${selTr === i ? ' sel' : ''}`}
                  type="button"
                  style={{ left: `${(lay.items[i + 1].rawStart / Math.max(lay.rawTotal, 0.001)) * 100}%` }}
                  onClick={() => onSelect({ kind: 'tr', index: i })}
                  aria-label={`Transition from segment ${i + 1} to ${i + 2}: ${transitionLabel(t)}`}
                >
                  <Icon d={P.swap} />
                  {transitionLabel(t)}
                </button>
              ))}
            </div>
            <div className="addcol">
              <button className="addseg" type="button" onClick={onAddSegment} disabled={!canAdd} title="Add a segment from the in and out marks (⏎)">
                <Icon d={P.plus} size={18} />
                Add segment
              </button>
              <button className="addseg" type="button" onClick={onAddClips} disabled={!canAddClips} title={canAddClips ? 'Add other videos from your library' : 'Needs the Upload permission, as the result is a new video'}>
                <Icon d={P.library} size={17} />
                Add clips
              </button>
            </div>
          </div>

          <Playheads
            engine={engine}
            sourceKey={source}
            duration={duration}
            rawTotal={lay.rawTotal}
            scrollRef={scrollRef}
            follow={zoom > 1}
            editTop={24 + 104 + 4 + (showTexts ? 10 + 32 : 14)}
          />
        </div>
      </div>
    </div>
    </>
  )
}

export default Timeline
