import React from 'react'
import Icon, { P } from './icons'
import { useEngine } from './media'
import { fmt, segmentName, speedOf } from './editModel'
import { getUrl } from '../../common/utils'

/** The frame size that fits aspect ratio `ar` inside the stage. */
const useFit = (ref, ar) => {
  const [size, setSize] = React.useState({ width: 0, height: 0 })
  React.useLayoutEffect(() => {
    const el = ref.current
    if (!el) return undefined
    const fit = () => {
      const w = el.clientWidth
      const h = el.clientHeight
      if (!w || !h) return
      const width = Math.min(w, h * ar, 1600)
      setSize({ width: Math.floor(width), height: Math.floor(width / ar) })
    }
    const ro = new ResizeObserver(fit)
    ro.observe(el)
    fit()
    return () => ro.disconnect()
  }, [ref, ar])
  return size
}

/** The HDR compare: the frame at the playhead as most screens show the original, and as
 * the chosen tone map makes it, either side of a line to drag. Frames come from the
 * server, so it shows while paused. */
const Compare = ({ engine, videoId, operator, mode }) => {
  const { source, sourceKey, playing } = useEngine(engine)
  const [split, setSplit] = React.useState(50)
  const [at, setAt] = React.useState(null)
  const [loaded, setLoaded] = React.useState({})
  const ref = React.useRef(null)
  React.useEffect(() => {
    if (playing) return undefined
    const id = setTimeout(() => setAt(Math.round(source * 10) / 10), 250)
    return () => clearTimeout(id)
  }, [source, playing])
  if (playing || at === null || sourceKey) {
    return (
      <div className="e-ovl note">
        <span className="vchip">{sourceKey ? 'Go to a segment of the video being edited to compare' : 'Pause to compare the tone map'}</span>
      </div>
    )
  }
  const url = (op) => `${getUrl()}/api/video/${videoId}/tonemap/preview?t=${at}&op=${op}&source=original`
  const stored = url('as_stored')
  const mapped = url(operator)
  const ready = loaded[mapped] && (mode !== 'split' || loaded[stored])
  const drag = (e) => {
    e.preventDefault()
    const move = (ev) => {
      const r = ref.current.getBoundingClientRect()
      setSplit(Math.min(95, Math.max(5, ((ev.clientX - r.left) / r.width) * 100)))
    }
    move(e)
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }
  const onLoad = (u) => () => setLoaded((l) => ({ ...l, [u]: true }))
  return (
    <div ref={ref} style={{ position: 'absolute', inset: 0, zIndex: 4 }} onPointerDown={mode === 'split' ? drag : undefined}>
      <img className="cmp" src={mapped} alt="" onLoad={onLoad(mapped)} style={{ opacity: ready ? 1 : 0 }} />
      {mode === 'split' && (
        <>
          <img
            className="cmp"
            src={stored}
            alt=""
            onLoad={onLoad(stored)}
            style={{ opacity: ready ? 1 : 0, clipPath: `inset(0 ${100 - split}% 0 0)` }}
          />
          <div aria-hidden="true" style={{ position: 'absolute', left: `${split}%`, top: 0, bottom: 0, width: 2, marginLeft: -1, background: '#fff', cursor: 'ew-resize' }} />
          <div
            aria-hidden="true"
            style={{ position: 'absolute', left: `${split}%`, top: '50%', width: 34, height: 34, margin: '-17px 0 0 -17px', borderRadius: '50%', background: 'rgb(var(--fs-text))', display: 'grid', placeItems: 'center', color: 'rgb(var(--fs-panel))', cursor: 'ew-resize' }}
          >
            <Icon d={P.swap} size={20} />
          </div>
          <div className="e-ovl" style={{ left: 12, bottom: 12 }}>
            <span className="vchip">
              <span className="hdr">HDR</span>Original, as most screens show it
            </span>
          </div>
        </>
      )}
      <div className="e-ovl" style={{ right: 12, bottom: 12 }}>
        <span className="vchip">{ready ? `SDR · ${operator === 'bt2390' ? 'bt.2390' : operator === 'bt2446a' ? 'bt.2446a' : operator}` : 'Making the frame…'}</span>
      </div>
    </div>
  )
}

const Clock = ({ engine }) => {
  const s = useEngine(engine)
  return (
    <>
      <span className="tc tcbig">{fmt(s.t)}</span>
      <span className="tc tcsm">/ {fmt(s.length)}</span>
    </>
  )
}

const PlayButton = ({ engine }) => {
  const s = useEngine(engine)
  return (
    <button className="tb play" type="button" aria-label={s.playing ? 'Pause' : 'Play'} title="Play or pause (Space)" onClick={() => engine.toggle()}>
      <Icon d={s.playing ? P.pause : P.play} />
    </button>
  )
}

const Viewer = ({
  engine,
  videoId,
  aspect,
  direct,
  gone,
  chip,
  over,
  lay,
  colors,
  mode,
  phase,
  renderNote,
  hdr,
  previewOptions,
  preview,
  onPreview,
  compare,
  marks,
  loop,
  volume,
  muted,
  onVolume,
  onMarkIn,
  onMarkOut,
  onAddSegment,
  canAdd,
  onToggleLoop,
  onView,
  onPrevSegment,
  onNextSegment,
}) => {
  const stageRef = React.useRef(null)
  const v0 = React.useRef(null)
  const v1 = React.useRef(null)
  const wash = React.useRef(null)
  const size = useFit(stageRef, aspect)
  const [pqOpen, setPqOpen] = React.useState(false)
  const [volOpen, setVolOpen] = React.useState(false)

  React.useEffect(() => {
    engine.attach([v0.current, v1.current], wash.current, direct)
  }, [engine, direct])

  const editing = phase === 'editing'
  const rendered = mode === 'rendered'
  const current = previewOptions.find((o) => o.key === preview)
  return (
    <section className="e-viewer" aria-label="Viewer">
      <div className="e-stage" ref={stageRef}>
        <div className="e-frame" style={{ width: size.width, height: size.height }}>
          {[v0, v1].map((ref, i) => (
            // New elements when `direct` changes: see the engine's attach.
            <div className="deck" key={`${i}${direct ? 'd' : ''}`}>
              <canvas aria-hidden="true" style={{ display: 'none' }} />
              <video ref={ref} />
            </div>
          ))}
          <div ref={wash} aria-hidden="true" style={{ position: 'absolute', inset: 0, zIndex: 3, opacity: 0, pointerEvents: 'none' }} />
          {gone && <GoneCover engine={engine} clips={gone} lay={lay} />}
          {over}
          {compare && <Compare engine={engine} videoId={videoId} operator={compare.operator} mode={compare.mode} />}

          <LiveChipsLeft engine={engine} lay={lay} colors={colors} mode={mode} chip={chip} />
          <div className="e-ovl" style={{ right: 12, top: 12, zIndex: 7 }}>
            {!rendered && size.width >= 420 && <SourceClock engine={engine} />}
            {!rendered && previewOptions.length > 1 && (
              <span style={{ position: 'relative', display: 'inline-flex' }}>
                <button
                  className="vchip"
                  type="button"
                  aria-haspopup="menu"
                  aria-expanded={pqOpen}
                  onClick={() => setPqOpen(!pqOpen)}
                  style={{ cursor: 'pointer', fontSize: 12, fontWeight: 600 }}
                >
                  Preview {current?.short}
                  <Icon d={P.caret} size={14} />
                </button>
                {pqOpen && (
                  <div className="menu" role="menu" style={{ right: 0, top: 34, width: 300 }}>
                    <div className="mh">Preview plays from</div>
                    {previewOptions.map((o) => (
                      <button
                        key={o.key}
                        className="mi"
                        type="button"
                        role="menuitemradio"
                        aria-checked={o.key === preview}
                        onClick={() => {
                          onPreview(o.key)
                          setPqOpen(false)
                        }}
                        style={{ alignItems: 'flex-start', padding: '8px 14px' }}
                      >
                        <span className="grow">
                          <span style={{ display: 'block', color: 'rgb(var(--fs-text))', fontWeight: 600 }}>{o.name}</span>
                          <span style={{ display: 'block', fontSize: 12, color: 'rgb(var(--fs-faint))', marginTop: 2, lineHeight: 1.4 }}>{o.desc}</span>
                        </span>
                        <span style={{ width: 16, flex: 'none', color: 'rgb(var(--fs-text))' }}>{o.key === preview ? '✓' : ''}</span>
                      </button>
                    ))}
                    <div className="msep" />
                    <div className="mnote">
                      Plays your segments in order with no rendering. Transitions are drawn by the browser, so they're close to,
                      not exactly, the final ffmpeg xfade.
                    </div>
                  </div>
                )}
              </span>
            )}
            {hdr && (
              <span className="vchip">
                <span className="hdr">HDR</span>
                {rendered ? (current?.sdr ? 'SDR' : 'As rendered') : current?.sdr ? 'SDR preview' : 'Original'}
              </span>
            )}
          </div>
          {phase === 'done' && rendered && (
            <div className="e-ovl note">
              <span className="vchip">
                <Icon d={P.check} size={16} />
                Playing the rendered file. This is what everyone sees now.
              </span>
            </div>
          )}
          {phase === 'rendering' && !compare && (
            <div className="e-ovl note">
              <span className="vchip">
                {renderNote}
              </span>
            </div>
          )}
        </div>
      </div>

      <div className="e-trans" aria-label="Transport" style={{ maxWidth: Math.max(size.width, 900) }}>
        <Clock engine={engine} />
        <span className="grow" />
        <button className="tb" type="button" aria-label="Previous segment" title="Previous segment (↑)" onClick={onPrevSegment} disabled={rendered}>
          <Icon d={P.prevSeg} />
        </button>
        <button className="tb fs" type="button" aria-label="Back one frame" title="Back one frame (,)" onClick={() => engine.step(-1)}>
          <Icon d={P.frameBack} />
        </button>
        <PlayButton engine={engine} />
        <button className="tb fs" type="button" aria-label="Forward one frame" title="Forward one frame (.)" onClick={() => engine.step(1)}>
          <Icon d={P.frameFwd} />
        </button>
        <button className="tb" type="button" aria-label="Next segment" title="Next segment (↓)" onClick={onNextSegment} disabled={rendered}>
          <Icon d={P.nextSeg} />
        </button>
        <span className="grow" />
        {editing && !rendered && (
          <>
            <button className={`mk${marks.in !== null ? ' set' : ''}`} type="button" onClick={onMarkIn} title={marks.in !== null ? `In at ${fmt(marks.in)}` : 'Mark in at the playhead'}>
              Mark in<kbd>I</kbd>
            </button>
            <button className={`mk${marks.out !== null ? ' set' : ''}`} type="button" onClick={onMarkOut} title={marks.out !== null ? `Out at ${fmt(marks.out)}` : 'Mark out at the playhead'}>
              Mark out<kbd>O</kbd>
            </button>
            <button className="mk" type="button" onClick={onAddSegment} disabled={!canAdd} aria-label="Add segment" title="Add segment from in and out (⏎)">
              <Icon d={P.plus} size={16} />
              <span className="mk-words">Add segment</span>
              <kbd>⏎</kbd>
            </button>
          </>
        )}
        <button
          className={`tb${loop ? ' on' : ''}`}
          type="button"
          aria-label="Loop the selection"
          aria-pressed={loop}
          title="Loop the selection"
          onClick={onToggleLoop}
          disabled={rendered}
        >
          <Icon d={P.loop} />
        </button>
        <span className="vol">
          <button className="tb" type="button" aria-label="Volume" aria-expanded={volOpen} onClick={() => setVolOpen(!volOpen)}>
            <Icon d={muted || volume === 0 ? P.volumeOff : P.volume} />
          </button>
          {volOpen && (
            <div className="menu" role="dialog" aria-label="Volume">
              <div className="row2">
                <button className="ib2 ghost" type="button" aria-label={muted ? 'Unmute' : 'Mute'} onClick={() => onVolume(volume, !muted)} style={{ width: 30, height: 30 }}>
                  <Icon d={muted ? P.volumeOff : P.volume} size={18} />
                </button>
                <input
                  className="range grow"
                  type="range"
                  min="0"
                  max="1"
                  step="0.01"
                  value={muted ? 0 : volume}
                  onChange={(e) => onVolume(Number(e.target.value), false)}
                  aria-label="Preview volume"
                />
              </div>
            </div>
          )}
        </span>
        {!rendered && (
          <div className="seg2" role="group" aria-label="Viewer shows">
            <button className={mode === 'program' ? 'on' : ''} type="button" onClick={() => onView('program')}>
              Edit
            </button>
            <button className={mode === 'source' ? 'on' : ''} type="button" onClick={() => onView('source')}>
              Source
            </button>
          </div>
        )}
      </div>
    </section>
  )
}

/** Over the picture while the playhead is in a video that has left the library. */
const GoneCover = ({ engine, clips, lay }) => {
  const { sourceKey, itemId } = useEngine(engine)
  if (!clips[sourceKey]?.gone) return null
  const name = lay.items.find((it) => it.id === itemId)?.name
  return (
    <div className="gonev">
      <Icon d={P.warn} size={28} style={{ color: 'var(--fs-warn, #F5834A)' }} />
      <span>{name ? `“${name}”` : 'This clip’s video'} was deleted from the library</span>
    </div>
  )
}

/** The segment label at the top left of the picture. */
const LiveChipsLeft = ({ engine, lay, colors, mode, chip }) => {
  const s = useEngine(engine)
  const item = mode === 'program' ? lay.items.find((it) => it.id === s.itemId) : null
  return (
    <div className="e-ovl" style={{ left: 12, top: 12, maxWidth: 'calc(100% - 24px)' }}>
      <span className="vchip">
        {item ? (
          <>
            <span className="dot" style={{ background: colors[item.id] }} />
            {item.num} · {segmentName(item, item.num)}
          </>
        ) : mode === 'rendered' ? (
          'The rendered edit'
        ) : (
          'Source · whole file'
        )}
      </span>
      {item && speedOf(item) !== 1 && <span className="vchip">{speedOf(item)}×</span>}
      {chip && <span className="vchip">{chip}</span>}
    </div>
  )
}

/** Where the playhead is in the original. */
const SourceClock = ({ engine }) => {
  const s = useEngine(engine)
  return <span className="vchip tc">src {fmt(s.source)}</span>
}

export default Viewer
