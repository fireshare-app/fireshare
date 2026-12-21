import React from 'react'
import Icon, { P } from './icons'
import { WaveCanvas, cellAt, useEngine, useWidth } from './media'
import { MIN_SEGMENT, fmt, fmtShort, rulerStep, segmentName, transitionLabel } from './editModel'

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
const Playheads = ({ engine, duration, rawTotal, scrollRef, follow }) => {
  const s = useEngine(engine)
  const srcPct = (s.source / Math.max(duration, 0.001)) * 100
  const rawPct = s.raw === null ? null : (s.raw / Math.max(rawTotal, 0.001)) * 100
  // Keep the playhead in view while it plays on a zoomed timeline.
  React.useEffect(() => {
    const el = scrollRef.current
    if (!el || !follow || !s.playing) return
    const x = (srcPct / 100) * el.scrollWidth
    if (x < el.scrollLeft + 40 || x > el.scrollLeft + el.clientWidth - 40) el.scrollLeft = x - el.clientWidth / 3
  }, [srcPct, s.playing, follow, scrollRef])
  return (
    <>
      <span className="ph" style={{ left: `${srcPct}%`, top: 2, height: 24 + 104 - 6 }} />
      {rawPct !== null && (
        <span className="ph" style={{ left: `calc(${rawPct}% * var(--seqw))`, top: 24 + 104 + 14 + 4 - 6, height: 96 + 10 }} />
      )}
    </>
  )
}

const Timeline = ({
  engine,
  duration,
  edit,
  lay,
  colors,
  cells,
  peaks,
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
  const sorted = lay.items.slice().sort((a, b) => a.in - b.in)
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
    const pts = [0, duration, engine.snapshot().source]
    if (marks.in !== null) pts.push(marks.in)
    if (marks.out !== null) pts.push(marks.out)
    for (const it of lay.items) if (it.id !== exceptId) pts.push(it.in, it.out)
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
      const hit = lay.items.find((it) => t >= it.in && t <= it.out)
      return hit ? [colors[hit.id], true] : ['rgba(255,255,255,.2)', false]
    },
    [lay, colors, duration],
  )
  const mainHeight = React.useCallback((v, inside) => Math.round(5 + level(v) * (inside ? 34 : 24)), [])
  const trackColor = (index) => (frac) => {
    const t = frac * duration
    const hit = lay.items.find((it) => t >= it.in && t <= it.out)
    return hit && trackAudible(index) ? [colors[hit.id], true] : ['rgba(255,255,255,.28)', false]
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
  const dimBg = audioTool ? 'rgba(2,13,26,.45)' : 'rgba(2,13,26,.7)'
  // The edit lane is narrower than the source lane by the Add segment button.
  const seqShare = laneWidth ? Math.max(0, (laneWidth - 130) / laneWidth) : 1

  return (
    <div className="e-lanes">
      <div className="lanecol">
        <div />
        <div className="lh">
          Source<span>{fmtShort(duration)} · the whole file</span>
        </div>
        <div />
        <div className="lh">
          Edit<span>{fmt(lay.total)} · in this order</span>
        </div>
      </div>
      <div className="lscroll" ref={scrollRef}>
        <div className="linner" style={{ width: `${zoom * 100}%`, '--seqw': seqShare }}>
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
                const hit = lay.items.find((it) => it.id === selId && t > it.in && t < it.out) ||
                  lay.items.find((it) => t > it.in && t < it.out)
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
                    peaks={peaks.tracks[t.index]}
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
              <WaveCanvas className="wave" height={42} peaks={peaks.main} colorAt={colorAt} heightOf={mainHeight} style={{ position: 'relative' }} />
            )}
            {gaps.map(([a, b]) => (
              <span key={`${a}-${b}`} className="dim" style={{ left: `${pct(a)}%`, width: `${pct(b - a)}%`, background: dimBg }} />
            ))}
            {lay.items.map((it) => {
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
                    if (view === 'program') onSeekProgram(it.progStart + Math.min(t - it.in, it.dur - 0.001))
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
                        {framesAt(cells, it.in, it.out, frameCount(cardWidth, CARD_THUMB_H), duration).map((c, k) => (
                          <i key={k} style={frameStyle(c)} />
                        ))}
                      </span>
                      <span className="bar" style={{ background: colors[it.id] }} />
                      <span className="badge2" style={{ background: colors[it.id] }}>
                        {it.num}
                      </span>
                      <Icon d={P.grip} className="mic grip" size={18} />
                      {it.audio === false && <Icon d={P.mutedSpeaker} className="mic muteic" />}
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
            <button className="addseg" type="button" onClick={onAddSegment} disabled={!canAdd} title="Add a segment from the in and out marks (⏎)">
              <Icon d={P.plus} size={20} />
              Add segment<span>from in and out</span>
            </button>
          </div>

          <Playheads engine={engine} duration={duration} rawTotal={lay.rawTotal} scrollRef={scrollRef} follow={zoom > 1} />
        </div>
      </div>
    </div>
  )
}

export default Timeline
