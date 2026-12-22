import React from 'react'
import Icon, { P as REAL } from '@app/components/editor/icons'
import { Note, Segmented, StepIcon, Switch, SwitchRow } from '@app/components/editor/ui'
import { SEGMENT_COLORS as COL, fmt, fmtShort } from '@app/components/editor/editModel'
import './editor-new.css'
import { GAMES, scene, wave } from './scene'

const P = {
  ...REAL,
  frame: 'M17 15h2V7c0-1.1-.9-2-2-2H9v2h8v8zM7 17V1H5v4H1v2h4v10c0 1.1.9 2 2 2h10v4h2v-4h4v-2H7z',
  speed: 'M20.38 8.57l-1.23 1.85a8 8 0 0 1-.22 7.58H5.07A8 8 0 0 1 15.58 6.85l1.85-1.23A10 10 0 0 0 3.35 19a2 2 0 0 0 1.72 1h13.85a2 2 0 0 0 1.74-1 10 10 0 0 0-.27-10.44zm-9.79 6.84a2 2 0 0 0 2.83 0l5.66-8.49-8.49 5.66a2 2 0 0 0 0 2.83z',
  text: 'M5 4v3h5.5v12h3V7H19V4z',
  library: 'M4 6H2v14c0 1.1.9 2 2 2h14v-2H4V6zm16-4H8c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm-1 9h-4v4h-2v-4H9V9h4V5h2v4h4v2z',
  search: 'M15.5 14h-.79l-.28-.27A6.471 6.471 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z',
}
const TOOLS = [['cut', 'Cut', P.cut], ['speed', 'Speed', P.speed], ['frame', 'Frame', P.frame], ['text', 'Text', P.text], ['audio', 'Audio', P.audio], ['color', 'Color', P.color], ['details', 'Details', P.info], ['access', 'Access', P.lock]]
const noop = () => {}
const DUR = 194
const SEGS = [
  { name: 'Opening push', in: 12, out: 31.5, n: 3 },
  { name: 'Bridge fight', in: 62, out: 88.4, n: 8 },
  { name: 'The grenade', in: 121, out: 157.2, n: 7 },
]
const lenOf = (s) => (s.out - s.in) / (s.speed || 1)
// The first join is a 0.5 s crossfade, which overlaps the two segments.
const total = (segs) => segs.reduce((a, s) => a + lenOf(s), 0) - (segs.length > 1 ? 0.5 : 0)

// ── The page ──

function Rail({ tool, off }) {
  return (
    <nav className="e-rail" aria-label="Editing tools">
      {TOOLS.map(([k, label, icon]) => (
        <button key={k} className={`e-tool${k === tool ? ' on' : ''}`} type="button" aria-pressed={k === tool} aria-disabled={off}>
          <Icon d={icon} />
          {label}
        </button>
      ))}
    </nav>
  )
}

export function Top({ title = 'Last ring clutch', sub = 'Original 3:14 · 1920×1080 · 60 fps · H.264 · uploaded by nova', changes = 4, right, save, poster = 7 }) {
  return (
    <header className="e-top">
      <button className="e-back" type="button"><Icon d={P.back} size={18} />Back</button>
      <span className="e-vsep" />
      <img className="e-poster" src={scene('ember', poster)} alt="" />
      <div className="grow">
        <div className="e-ttl">{title}</div>
        <div className="e-sub">{sub}</div>
      </div>
      <button className="ib2 ghost" type="button" aria-label="Undo"><Icon d={P.undo} size={20} /></button>
      <button className="ib2 ghost" type="button" aria-label="Redo" disabled><Icon d={P.redo} size={20} /></button>
      <button className="ib2 ghost" type="button" aria-label="Keyboard shortcuts"><Icon d={P.keyboard} size={20} /></button>
      <span className="e-vsep" />
      {right ?? (
        <>
          <span className="chg"><i />{changes} unsaved changes</span>
          <button className="obtn" type="button">Discard</button>
          {save ?? <SaveButton />}
        </>
      )}
    </header>
  )
}

/** Save, with the other ways to save behind its arrow. */
function SaveButton({ open: start = false, disabled, label = 'Save & render', locked, one, montage, onPick = noop }) {
  const [open, setOpen] = React.useState(start)
  const item = (key, name, desc, disabled, on) => (
    <button key={key} className="mi savemi" type="button" role="menuitem" disabled={disabled} onClick={() => onPick(key)}>
      <span className="grow">
        <b>{name}</b>
        <small>{desc}</small>
      </span>
      <span className="okm">{on ? <Icon d={P.check} size={18} /> : null}</span>
    </button>
  )
  return (
    <span className="savegrp">
      <button className="wbtn" type="button" disabled={disabled}>{label}<kbd>⌘S</kbd></button>
      <button className="wbtn more" type="button" disabled={disabled} aria-label="More ways to save" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon d={P.caret} size={20} />
      </button>
      {open && (
        <div className="menu" role="menu" style={{ top: 44, right: 0, width: 384 }}>
          {item('replace', 'Replace this video', montage ? 'A montage has no single original to replace.' : 'Same link, new version. The original is kept.', montage, !montage)}
          {item('new', 'Save as a new video…', locked ? 'Needs the Upload permission. Ask an administrator.' : montage ? 'The videos it’s made from stay as they are.' : 'This video and its current version stay as they are.', locked, montage)}
          {item('split', 'Save each segment as its own video…', locked ? 'Needs the Upload permission. Ask an administrator.' : one ? 'Add another segment to use this.' : montage ? 'Makes 5 videos, named after their segments.' : 'Makes 3 videos, named after their segments.', locked || one)}
        </div>
      )}
    </span>
  )
}

export function Viewer({ children, aspect = '16 / 9', img = scene('ember', 7), seg = 2, name = 'The grenade', src = 134.62, time = 59.02, len = 81.6, color = COL[2], chips, seek = 'Edit' }) {
  return (
    <section className="e-viewer">
      <div className="e-stage">
        <div className="e-frame" style={{ height: '100%', maxWidth: '100%', aspectRatio: aspect }}>
          {children ?? <img src={img} alt="" className="fillimg" />}
          <div className="e-ovl" style={{ left: 12, top: 12 }}>
            <span className="vchip"><span className="dot" style={{ background: color }} />{seg + 1} · {name}</span>
            {chips}
          </div>
          <div className="e-ovl" style={{ right: 12, top: 12 }}><span className="vchip tc">src {fmt(src)}</span></div>
        </div>
      </div>
      <div className="e-trans" style={{ maxWidth: 900 }}>
        <span className="tc tcbig">{fmt(time)}</span>
        <span className="tc tcsm">/ {fmt(len)}</span>
        <span className="grow" />
        <button className="tb" type="button" aria-label="Previous segment"><Icon d={P.prevSeg} /></button>
        <button className="tb fs" type="button" aria-label="Back one frame"><Icon d={P.frameBack} /></button>
        <button className="tb play" type="button" aria-label="Play"><Icon d={P.play} size={26} /></button>
        <button className="tb fs" type="button" aria-label="Forward one frame"><Icon d={P.frameFwd} /></button>
        <button className="tb" type="button" aria-label="Next segment"><Icon d={P.nextSeg} /></button>
        <span className="grow" />
        <button className="mk" type="button">Mark in<kbd>I</kbd></button>
        <button className="mk" type="button">Mark out<kbd>O</kbd></button>
        <button className="mk" type="button" aria-label="Add segment"><Icon d={P.plus} size={16} /><span className="mk-words">Add segment</span><kbd>⏎</kbd></button>
        <button className="tb" type="button" aria-label="Loop"><Icon d={P.loop} /></button>
        <button className="tb" type="button" aria-label="Volume"><Icon d={P.volume} /></button>
        <div className="seg2"><button className={seek === 'Edit' ? 'on' : ''} type="button">Edit</button><button type="button">Source</button></div>
      </div>
    </section>
  )
}

const Strip = ({ game = 'ember', from = 0, count, h }) => (
  <div className="strip" style={{ height: h }}>
    {Array.from({ length: count }, (_, i) => <i key={i} style={{ backgroundImage: `url("${scene(game, from + i)}")`, backgroundSize: 'cover', backgroundPosition: 'center' }} />)}
  </div>
)

/** The timeline, with the new lanes: text above the edit, and which video the source lane shows. */
export function Timeline({ segs = SEGS, sel = 2, dur = DUR, game = 'ember', from = 0, playAt = 134.6, seqAt = 0.725, texts, textSel = 0, sources, sourceOn = 0, summary, small, warn, wide = true }) {
  const all = total(segs)
  const onLane = segs.map((s, i) => ({ ...s, i })).filter((s) => !sources || s.src === sourceOn)
  const bars = wave(3 + from, 230)
  const hit = (t) => onLane.find((s) => t >= s.in && t <= s.out)
  const step = dur > 120 ? 30 : 15
  const rows = texts ? '24px 104px 10px 32px 112px' : undefined
  const extra = (texts ? 28 : 0) + (sources ? 38 : 0)
  return (
    <section className="e-tl" aria-label="Timeline" style={{ height: 318 + extra }}>
      <div className="e-tlbar">
        <div className="seg2"><button className="on" type="button">Select</button><button type="button">Blade</button></div>
        <button className="ib2 ghost" type="button" aria-label="Split at playhead"><Icon d={P.split} size={19} /></button>
        <button className="ib2 ghost" type="button" aria-label="Delete"><Icon d={P.trash} size={19} /></button>
        <button className="ib2 on" type="button" aria-label="Snap"><Icon d={P.magnet} size={18} /></button>
        <span className="grow" />
        <span className="sum">
          {summary ?? (<>Edit <b className="tc">{fmt(all)}</b> from {fmtShort(dur)}<i className="dot">·</i>{segs.length} segments<i className="dot">·</i>1 transition</>)}
        </span>
        <span className="e-vsep" style={{ height: 20, margin: '0 6px' }} />
        <Icon d={P.minus} size={18} style={{ color: '#FFFFFF99' }} />
        <input className="zoom" type="range" min="1" max="10" defaultValue="1" aria-label="Timeline zoom" />
        <Icon d={P.plus} size={18} style={{ color: '#FFFFFF99' }} />
      </div>
      {sources && (
        <div className="srctabs" role="tablist" aria-label="Videos in this montage">
          {sources.map((s, i) => (
            <button key={s.title} type="button" role="tab" aria-selected={i === sourceOn} className={`${i === sourceOn ? 'on' : ''}${s.gone ? ' gone' : ''}`}>
              {s.gone ? <Icon d={P.warn} size={15} /> : <img src={scene(s.game, s.n)} alt="" />}
              <span>{s.title}</span>
              <em>{s.count}</em>
            </button>
          ))}
          <button type="button" className="add"><Icon d={P.plus} size={16} />Add clips</button>
        </div>
      )}
      <div className="e-lanes">
        <div className="lanecol" style={{ gridTemplateRows: rows }}>
          <div />
          <div className="lh">Source<span>{sources ? `${fmtShort(dur)} · ${sourceOn + 1} of ${sources.length}` : `${fmtShort(dur)} · the whole file`}</span></div>
          <div />
          {texts && <div className="lh">Text</div>}
          <div className="lh">Edit<span>{fmt(all)} · in this order</span></div>
        </div>
        <div className="lscroll" style={{ overflow: 'hidden' }}>
          <div className="linner" style={{ gridTemplateRows: rows }}>
            <div className="ruler">
              {Array.from({ length: Math.floor((dur / step) * 4) + 1 }, (_, i) => (
                <span key={i} className="tick" style={{ left: `${((i * step) / 4 / dur) * 100}%`, height: i % 4 ? 5 : 10 }}>
                  {i % 4 === 0 && (i * step) / 4 / dur < 0.97 && <b className="tc">{fmtShort((i * step) / 4)}</b>}
                </span>
              ))}
            </div>
            <div className="src">
              <Strip game={game} from={from} count={small ? 9 : 14} h={50} />
              <div className="wave">
                {bars.map((v, i) => {
                  const s = hit((i / bars.length) * dur)
                  return <i key={i} style={{ height: 5 + v * (s ? 34 : 24), background: s ? COL[s.i] : 'rgba(255,255,255,.2)' }} />
                })}
              </div>
              {(() => {
                const gaps = []
                let last = 0
                onLane.slice().sort((a, b) => a.in - b.in).forEach((s) => { if (s.in > last) gaps.push([last, s.in]); last = s.out })
                if (last < dur) gaps.push([last, dur])
                return gaps.map(([a, b]) => <span key={a} className="dim" style={{ left: `${(a / dur) * 100}%`, width: `${((b - a) / dur) * 100}%`, background: 'rgba(2,13,26,.7)' }} />)
              })()}
              {onLane.map((s) => (
                <button key={s.i} className="rgn" type="button" aria-label={s.name} style={{ left: `${(s.in / dur) * 100}%`, width: `${((s.out - s.in) / dur) * 100}%`, zIndex: s.i === sel ? 3 : 2 }}>
                  <span className="fill" style={{ background: `${COL[s.i]}${s.i === sel ? '47' : '26'}`, boxShadow: s.i === sel ? `inset 0 0 0 2px ${COL[s.i]}` : `inset 0 2px 0 ${COL[s.i]}` }} />
                  <span className="num" style={{ background: COL[s.i] }}>{s.i + 1}</span>
                  {s.i === sel && (<><span className="h l" style={{ background: COL[s.i] }} /><span className="h r" style={{ background: COL[s.i] }} /></>)}
                </button>
              ))}
              <span className="ph" style={{ left: `${(playAt / dur) * 100}%`, top: -6, height: 98 }} />
            </div>
            <div />
            {texts && (
              <div className="txlane">
                {texts.length === 0 && <span className="txhint">Text you add shows here</span>}
                {texts.map((t, i) => (
                  <button key={t.text} type="button" className={i === textSel ? 'on' : ''} style={{ left: `${(t.start / all) * 100}%`, width: `${((t.end - t.start) / all) * 100}%` }}>
                    <Icon d={P.text} size={13} />
                    <span>{t.text}</span>
                  </button>
                ))}
              </div>
            )}
            <div className="seqwrap">
              <div className="seq">
                {segs.map((s, i) => (
                  <button key={s.name} className={`card${i === sel ? ' sel' : ''}`} type="button" style={{ flex: `${lenOf(s)} 1 0px` }}>
                    <span className="th">
                      <span className="thf">
                        {Array.from({ length: Math.max(1, Math.round((lenOf(s) / all) * (small ? 5 : 9))) }, (_, k) => (
                          <i key={k} style={{ backgroundImage: s.gone ? 'none' : `url("${scene(s.game || 'ember', s.n + k)}")`, backgroundSize: 'cover', backgroundPosition: 'center' }} />
                        ))}
                      </span>
                      <span className="bar" style={{ background: COL[i] }} />
                      <span className="badge2" style={{ background: COL[i] }}>{i + 1}</span>
                      <Icon d={P.grip} className="mic grip" size={18} />
                      {(s.speed || s.mute) && (
                        <span className="cardtag">
                          {s.speed && <b>{s.speed}×</b>}
                          {s.mute && <Icon d={P.mutedSpeaker} size={13} />}
                        </span>
                      )}
                      {s.srcName && <span className={`cardtag src2${s.gone ? ' bad' : ''}`}>{s.gone && <Icon d={P.warn} size={12} />}{s.srcName}</span>}
                    </span>
                    <span className="meta"><span className="n">{s.name}</span><span className="d tc">{fmt(lenOf(s))}</span></span>
                  </button>
                ))}
                {wide && <button className="trx" type="button" style={{ left: `${(lenOf(segs[0]) / all) * 100}%` }}><Icon d={P.swap} />Crossfade 0.5s</button>}
                <span className="ph" style={{ left: `${seqAt * 100}%`, top: -4, height: 100 }} />
              </div>
              <div className="addcol">
                <button className="addseg" type="button"><Icon d={P.plus} size={18} />Add segment</button>
                <button className="addseg" type="button"><Icon d={P.library} size={17} />Add clips</button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}

export function Ed({ top, tool = 'cut', viewer, panel, timeline, off, children }) {
  return (
    <div className="ed">
      {top ?? <Top />}
      <div className="e-body">
        <Rail tool={tool} off={off} />
        <div className="e-center">
          {viewer ?? <Viewer />}
          {timeline ?? <Timeline />}
        </div>
        <aside className="e-insp" aria-label="Inspector">{panel ?? <SegmentPanel />}</aside>
      </div>
      {children}
    </div>
  )
}

const Tc = ({ label, value }) => (
  <div className="grow">
    <div className="lbl">{label}</div>
    <div className="tcf">
      <span className="tc grow" style={{ fontSize: 15 }}>{fmt(value)}</span>
      <button className="ib2" type="button" aria-label={`${label} one frame earlier`}>−</button>
      <button className="ib2" type="button" aria-label={`${label} one frame later`}>+</button>
    </div>
  </div>
)

const Head = ({ i, count = 3, title }) => (
  <div className="e-ih">
    <span className="segbadge" style={{ background: COL[i] }}>{i + 1}</span>
    <h2>{title || `Segment ${i + 1} of ${count}`}</h2>
    <button className="ib2 ghost" type="button" aria-label="Move earlier"><Icon d={P.back} size={20} /></button>
    <button className="ib2 ghost" type="button" aria-label="Move later"><Icon d={P.back} size={20} style={{ transform: 'scaleX(-1)' }} /></button>
  </div>
)

function SegmentPanel({ s = SEGS[2], i = 2, count = 3, before, at = 45.4, note }) {
  return (
    <>
      <Head i={i} count={count} />
      <div className="e-ib">
        {before}
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>Name</div>
          <input className="inp2" defaultValue={s.name} aria-label="Name" />
        </div>
        <div className="sec">
          <div className="row2"><Tc label="In" value={s.in} /><Tc label="Out" value={s.out} /></div>
          <div className="row2"><button className="obtn sm grow" type="button">Set in to playhead</button><button className="obtn sm grow" type="button">Set out to playhead</button></div>
          <dl className="kv" style={{ margin: '4px 0 0' }}>
            <dt>Length</dt><dd className="tc">{fmt(lenOf(s))}</dd>
            <dt>Plays in the edit</dt><dd className="tc">{fmt(at)} – {fmt(at + lenOf(s))}</dd>
          </dl>
        </div>
        <div className="hr2" />
        <SwitchRow label="Keep this segment's audio" hint="Off mutes it; the transitions still fade in and out of the silence." on onChange={noop} />
        {note}
        <div className="hr2" />
        <div className="row2">
          <button className="obtn sm grow" type="button">Duplicate</button>
          <button className="obtn sm grow" type="button">Split at playhead</button>
          <button className="obtn sm danger" type="button">Delete</button>
        </div>
      </div>
    </>
  )
}

const Dlg = ({ width = 560, title, sub, foot, children }) => (
  <div className="scrim">
    <div className="dlg flexdlg" role="dialog" aria-label={title} style={{ width }}>
      <div className="dh"><h2>{title}</h2><p>{sub}</p></div>
      {children}
      <div className="df">{foot}</div>
    </div>
  </div>
)
const Est = ({ rows }) => (
  <div className="est">{rows.map(([l, v, s]) => <div key={l}><div className="lbl">{l}</div><div className="v">{v}</div><div className="s">{s}</div></div>)}</div>
)
const Notify = () => { const [on, set] = React.useState(true); return <SwitchRow label="Tell me when it's done" hint="A browser notification, even if you've left this page" on={on} onChange={set} /> }

// ── B. Saving ──

function SaveMenu({ state, go }) {
  const one = state === 'one'
  return (
    <Ed
      top={<Top save={<SaveButton key={state} open={state !== 'default'} locked={state === 'locked'} one={one} onPick={(k) => k === 'new' ? go('save-new') : k === 'split' && go('save-split')} />} />}
      timeline={one ? <Timeline segs={[SEGS[2]]} sel={0} wide={false} seqAt={0.38} summary={<>Edit <b className="tc">0:36.20</b> from 3:14<i className="dot">·</i>1 segment</>} /> : undefined}
      viewer={one ? <Viewer seg={0} color={COL[0]} time={13.62} len={36.2} /> : undefined}
      panel={one ? <SegmentPanel i={0} count={1} at={0} /> : undefined}
    />
  )
}

function SaveNew({ state }) {
  const [vis, setVis] = React.useState('public')
  const plain = state === 'copy'
  const full = state === 'full'
  if (state === 'done')
    return (
      <Ed
        off
        top={<Top right={<><span className="chg"><i />Saved in 1:12</span><button className="obtn" type="button">Keep editing</button><button className="wbtn" type="button">Watch it</button></>} />}
        panel={
          <>
            <div className="e-ih"><h2>Saved as a new video</h2></div>
            <div className="e-ib">
              <div className="row2" style={{ gap: 14 }}>
                <span className="bigok"><Icon d={P.check} size={26} /></span>
                <div><div style={{ fontSize: 17, fontWeight: 800 }}>Last ring clutch, the short cut</div><div style={{ fontSize: 13, color: '#FFFFFF99', marginTop: 3 }}>1:22 · 148 MB · in Emberfall</div></div>
              </div>
              <div className="thumbbox"><img src={scene('ember', 7)} alt="" /></div>
              <div className="linkf tc" style={{ flex: "none" }}><span className="grow">https://clips.example.com/w/b71d04</span><button className="sq sm" type="button" aria-label="Copy link"><Icon d={P.copy} size={16} /></button></div>
              <Note>“Last ring clutch” wasn’t changed. Your segments are still here, so you can keep cutting from it.</Note>
            </div>
          </>
        }
      />
    )
  return (
    <Ed>
      <Dlg
        title="Save as a new video"
        sub="“Last ring clutch” and its current version stay as they are."
        foot={<><button className="obtn" type="button">Keep editing</button><button className="wbtn" type="button" disabled={full}>{plain ? 'Save' : 'Render'}</button></>}
      >
        <div className="db">
          <div className="sec"><div className="lbl" style={{ margin: 0 }}>Title</div><input className="inp2" aria-label="Title" defaultValue="Last ring clutch, the short cut" /></div>
          <div className="sec">
            <div className="lbl" style={{ margin: 0 }}>Visibility</div>
            <Segmented label="Visibility" value={vis} onChange={setVis} options={[['public', 'Public feed'], ['private', 'Private']]} />
          </div>
          <div className="sec">
            <div className="lbl" style={{ margin: 0 }}>Carried over</div>
            <div className="carry">
              <span className="chipw2"><img src={GAMES.ember.icon_url} alt="" />Emberfall</span>
              <span className="chipw2"><i style={{ background: '#B48CFF' }} />ranked</span>
              <span className="chipw2"><i style={{ background: '#4FD1C5' }} />clutch</span>
              <span className="faint" style={{ fontSize: 12.5 }}>Saved in the same folder, Emberfall</span>
            </div>
          </div>
          <Est rows={plain ? [['Rendering', 'None', 'a plain cut, takes seconds'], ['New file', '91 MB', 'same quality'], ['Length', '0:36', 'from 3:14']] : [['Rendering', '1:10', 'about, on this server'], ['New file', '148 MB', full ? 'you have 90 MB left' : 'about'], ['Length', '1:22', 'from 3:14']]} />
          {full ? <div className="failbox" role="alert"><b>Not enough space for this video</b><span className="muted" style={{ fontSize: 13, lineHeight: 1.5 }}>It needs about 148 MB and your account has 90 MB left. Delete something first, or replace this video instead.</span></div> : <Notify />}
        </div>
      </Dlg>
    </Ed>
  )
}

const SPLIT = [['Opening push', 19.5, 3, '49 MB'], ['Bridge fight', 26.4, 8, '66 MB'], ['The grenade', 36.2, 7, '91 MB']]

function SaveSplit() {
  return (
    <Ed>
      <Dlg
        width={620}
        title="Save each segment as its own video"
        sub="Each one is saved separately, so the transitions between them aren’t used. “Last ring clutch” stays as it is."
        foot={<><span className="grow muted" style={{ fontSize: 13, alignSelf: 'center' }}>206 MB in all</span><button className="obtn" type="button">Keep editing</button><button className="wbtn" type="button">Save 3 videos</button></>}
      >
        <div className="db">
          <div className="splitlist">
            {SPLIT.map(([name, len, n, size], i) => (
              <div key={name}>
                <img src={scene('ember', n)} alt="" />
                <span className="segbadge" style={{ background: COL[i] }}>{i + 1}</span>
                <input className="inp2" aria-label={`Title of video ${i + 1}`} defaultValue={name} />
                <span className="tc">{fmtShort(len)}</span>
                <span className="muted sz">{size}</span>
              </div>
            ))}
          </div>
          <div className="carry">
            <span className="chipw2"><img src={GAMES.ember.icon_url} alt="" />Emberfall</span>
            <span className="chipw2"><i style={{ background: '#B48CFF' }} />ranked</span>
            <span className="chipw2"><i style={{ background: '#4FD1C5' }} />clutch</span>
            <span className="faint" style={{ fontSize: 12.5 }}>and its visibility are carried over to all three</span>
          </div>
          <Notify />
        </div>
      </Dlg>
    </Ed>
  )
}

function SplitProgress({ state }) {
  const st = { running: ['done', 'running', 'queued'], failed: ['done', 'failed', 'done'], done: ['done', 'done', 'done'] }[state]
  const running = state === 'running'
  const ok = st.filter((x) => x === 'done').length
  return (
    <Ed
      off
      top={
        <Top
          right={
            running ? <><button className="chg" type="button"><span className="ic run sm" />Saving 2 of 3</button><button className="wbtn" type="button" disabled>Saving…</button></>
            : state === 'failed' ? <><button className="chg bad" type="button"><i />1 of 3 wasn’t saved</button><button className="obtn" type="button">Keep editing</button><button className="wbtn" type="button">Try it again</button></>
            : <><span className="chg"><i />3 videos saved</span><button className="obtn" type="button">Keep editing</button><button className="wbtn" type="button">See them</button></>
          }
        />
      }
      panel={
        <>
          <div className="e-ih"><h2>{running ? 'Saving 3 videos' : `${ok} of 3 saved`}</h2>{running && <span className="tc" style={{ fontSize: 12, color: '#FFFFFF99' }}>0:41 elapsed</span>}</div>
          <div className="e-ib">
            {running && (
              <div className="sec" style={{ gap: 8 }}>
                <div className="row2" style={{ alignItems: 'baseline' }}><span className="grow" style={{ fontSize: 26, fontWeight: 800, letterSpacing: '-.02em' }}>47%</span><span style={{ fontSize: 13, color: '#FFFFFFB3' }}>about 45 s left</span></div>
                <div className="prog"><i style={{ width: '47%' }} /></div>
              </div>
            )}
            <div className="steps vids">
              {SPLIT.map(([name, len, n, size], i) => (
                <div className="step" key={name}>
                  <img src={scene('ember', n)} alt="" />
                  <div className="grow">
                    <div className="t1">{name}</div>
                    <div className="t2">
                      {st[i] === 'done' && `${fmtShort(len)} · ${size}`}
                      {st[i] === 'running' && 'Rendering, 58%'}
                      {st[i] === 'queued' && 'Next'}
                      {st[i] === 'failed' && <span style={{ color: '#F5A37C' }}>Not saved</span>}
                    </div>
                    {st[i] === 'running' && <div className="prog" style={{ marginTop: 8, height: 4 }}><i style={{ width: '58%' }} /></div>}
                  </div>
                  {st[i] === 'done' ? <button className="obtn sm" type="button">Watch</button> : <StepIcon status={st[i]} />}
                </div>
              ))}
            </div>
            {state === 'failed' && (
              <div className="failbox"><b>“Bridge fight” wasn’t saved</b><span className="muted" style={{ fontSize: 13, lineHeight: 1.5 }}>The encoder stopped partway. The other two are finished and stay in your library.</span></div>
            )}
            <Note>{running ? 'You don’t need to wait here. Finished videos are already in your library.' : '“Last ring clutch” wasn’t changed.'}</Note>
          </div>
          {running && <div className="e-if"><button className="obtn full" type="button">Stop the rest</button></div>}
        </>
      }
    />
  )
}

// ── D. Speed ──

const STOPS = [0.25, 0.5, 0.75, 1, 1.5, 2, 4]

function Speed({ state, size }) {
  const [v, setV] = React.useState({ default: 1, slow: 0.5, slowest: 0.25, fast: 2 }[state])
  const [sound, setSound] = React.useState(state === 'fast' ? 'mute' : 'pitch')
  const segs = SEGS.map((s, i) => (i === 2 ? { ...s, speed: v === 1 ? undefined : v, mute: sound === 'mute' && v !== 1 } : s))
  const cur = segs[2]
  const all = total(segs)
  const at = STOPS.indexOf(v)
  const share = (45.4 + lenOf(cur) * 0.38) / all
  return (
    <Ed
      tool="speed"
      viewer={<Viewer time={all * share} len={all} chips={v !== 1 && <span className="vchip">{v}×</span>} />}
      timeline={<Timeline segs={segs} seqAt={share} small={size === 'narrow'} />}
      panel={
        <>
          <Head i={2} title="Speed · The grenade" />
          <div className="e-ib">
            <div className="sec" style={{ gap: 14 }}>
              <div className="row2" style={{ alignItems: 'baseline' }}>
                <span className="grow bigval">{v}×</span>
                <span style={{ fontSize: 13, color: '#FFFFFFB3' }}>{v === 1 ? 'Normal speed' : v < 1 ? 'Slow motion' : 'Sped up'}</span>
              </div>
              <div>
                <input className="range" type="range" min="0" max={STOPS.length - 1} step="1" value={at} onChange={(e) => setV(STOPS[e.target.value])} aria-label="Speed" aria-valuetext={`${v} times`} />
                <div className="stops">{STOPS.map((s, i) => <button key={s} type="button" className={s === v ? 'on' : ''} onClick={() => setV(s)} style={{ left: `calc(8px + (100% - 16px) * ${i / (STOPS.length - 1)})` }}>{s}×</button>)}</div>
              </div>
            </div>
            <div className="hr2" />
            <div className="sec">
              <div className="lbl" style={{ margin: 0 }}>Sound</div>
              <Segmented label="Sound" value={sound} onChange={setSound} options={[['pitch', 'Keep its pitch', v === 1], ['mute', 'Mute', v === 1]]} />
              <span style={{ fontSize: 12.5, color: '#FFFFFF99', lineHeight: 1.5 }}>{v === 1 ? 'Choose a speed first.' : sound === 'pitch' ? 'Voices play slower or faster without sounding deeper or higher.' : 'This segment plays without sound.'}</span>
            </div>
            <dl className="kv boxed">
              <dt>Before</dt><dd className="tc">{fmt(36.2)}</dd>
              <dt>Now</dt><dd className="tc">{fmt(lenOf(cur))}</dd>
              <dt>Whole edit</dt><dd className="tc">{fmt(all)}</dd>
            </dl>
            {v < 0.5 && <Note>This video is 60 fps, which stays smooth down to 0.5×. Slower than that repeats frames.</Note>}
            <button className="obtn sm" type="button" style={{ alignSelf: 'flex-start' }}>Use for every segment</button>
          </div>
        </>
      }
    />
  )
}

// ── D. Frame ──

const SHAPES = { '16:9': ['Wide', 16 / 9, '1920 × 1080'], '9:16': ['Vertical', 9 / 16, '1080 × 1920'], '1:1': ['Square', 1, '1080 × 1080'], '4:5': ['Portrait', 4 / 5, '1080 × 1350'] }

function Frame({ state, size }) {
  const [shape, setShape] = React.useState({ wide: '16:9', square: '1:1' }[state] || '9:16')
  const [mode, setMode] = React.useState(state === 'fit' ? 'fit' : 'fill')
  const [x, setX] = React.useState(0.61)
  const box = React.useRef(null)
  const ratio = SHAPES[shape][1]
  const wide = shape === '16:9'
  const w = ratio / (16 / 9)
  const left = Math.min(1 - w, Math.max(0, x - w / 2))
  const drag = (e) => {
    e.currentTarget.setPointerCapture(e.pointerId)
    const r = box.current.getBoundingClientRect()
    const el = e.currentTarget
    const move = (ev) => setX(Math.min(1 - w / 2, Math.max(w / 2, (ev.clientX - r.left) / r.width)))
    const up = () => { el.removeEventListener('pointermove', move); el.removeEventListener('pointerup', up) }
    el.addEventListener('pointermove', move)
    el.addEventListener('pointerup', up)
  }
  const pic = scene('ember', 7)
  const result = (
    <div className="result" style={{ aspectRatio: ratio, ...(ratio >= 1 ? { width: 132 } : { height: 164 }) }}>
      {mode === 'fit' && !wide ? <><img src={pic} alt="" className="blur" /><img src={pic} alt="" className="fit" /></> : <img src={pic} alt="" className="cropped" style={{ objectPosition: `${wide ? 50 : (left / (1 - w)) * 100}% 50%` }} />}
    </div>
  )
  return (
    <Ed
      tool="frame"
      timeline={<Timeline small={size === 'narrow'} />}
      viewer={
        mode === 'fit' && !wide ? (
          <Viewer aspect={String(ratio)} name="The grenade"><img src={pic} alt="" className="fillimg blur" /><img src={pic} alt="" className="fillimg fitimg" /></Viewer>
        ) : (
          <Viewer chips={!wide && <span className="vchip">{shape}</span>}>
            <div ref={box} style={{ position: 'absolute', inset: 0 }}>
              <img src={pic} alt="" className="fillimg" />
              {!wide && (
                <>
                  <span className="cropdim" style={{ left: 0, width: `${left * 100}%` }} />
                  <span className="cropdim" style={{ left: `${(left + w) * 100}%`, right: 0 }} />
                  <div className="cropwin" onPointerDown={drag} style={{ left: `${left * 100}%`, width: `${w * 100}%` }}>
                    <span className="focus" role="slider" tabIndex={0} aria-label="Focus point" aria-valuenow={Math.round(x * 100)} />
                  </div>
                </>
              )}
            </div>
          </Viewer>
        )
      }
      panel={
        <>
          <div className="e-ih"><h2>Frame</h2></div>
          <div className="e-ib">
            <div className="sec">
              <div className="lbl" style={{ margin: 0 }}>Shape of the video</div>
              <div className="shapes" role="radiogroup" aria-label="Shape">
                {Object.entries(SHAPES).map(([k, [name, r]]) => (
                  <button key={k} type="button" role="radio" aria-checked={k === shape} className={`tt${k === shape ? ' on' : ''}`} onClick={() => setShape(k)}>
                    <span className="shp"><i style={r >= 1 ? { width: 34, aspectRatio: r } : { height: 34, aspectRatio: r }} /></span>
                    <span className="nm">{k}</span>
                    <span className="ff">{name}</span>
                  </button>
                ))}
              </div>
            </div>
            {wide ? (
              <Note>This is the shape of the original, so nothing is cropped.</Note>
            ) : (
              <>
                <div className="sec">
                  <div className="lbl" style={{ margin: 0 }}>How the picture fits</div>
                  <Segmented label="Fit" value={mode} onChange={setMode} options={[['fill', 'Fill'], ['fit', 'Fit']]} />
                  <span style={{ fontSize: 12.5, color: '#FFFFFF99', lineHeight: 1.5 }}>{mode === 'fill' ? 'Fills the frame and crops the sides. Drag the frame on the video to choose what stays.' : 'Shows the whole picture over a blurred copy of itself.'}</span>
                </div>
                {mode === 'fill' && (
                  <div className="sec">
                    <div className="row2"><span className="segbadge" style={{ background: COL[2] }}>3</span><span className="grow" style={{ fontSize: 13.5 }}>Position in The grenade</span><button className="obtn sm" type="button" onClick={() => setX(0.5)}>Center</button></div>
                    <input className="range" type="range" min={w / 2} max={1 - w / 2} step="0.005" value={x} onChange={(e) => setX(Number(e.target.value))} aria-label="Position, left to right" />
                    <button className="obtn sm" type="button" style={{ alignSelf: 'flex-start' }}>Use for every segment</button>
                  </div>
                )}
              </>
            )}
            <div className="hr2" />
            <div className="sec">
              <div className="lbl" style={{ margin: 0 }}>Result</div>
              <div className="row2" style={{ gap: 16, alignItems: 'flex-start' }}>
                {result}
                <dl className="kv" style={{ gridTemplateColumns: '1fr', gap: '3px' }}>
                  <dt>Size</dt><dd className="l">{SHAPES[shape][2]}</dd>
                  <dt style={{ marginTop: 8 }}>Applies to</dt><dd className="l">The whole edit</dd>
                </dl>
              </div>
            </div>
          </div>
        </>
      }
    />
  )
}

// ── D. Text ──

const SWATCH = [['#FFFFFF', 'White'], ['#041223', 'Navy'], ['#FFDC48', 'Yellow'], ['#FF7A3C', 'Orange'], ['#FF5C7A', 'Red'], ['#4FD1C5', 'Teal'], ['#66B2FF', 'Blue']]
const TEXTS = [{ text: 'RANKED, GAME 7', start: 1, end: 6.5 }, { text: '1 v 3, NO ARMOR', start: 47, end: 61 }]
const POS = [['8%', '14%'], ['50%', '14%'], ['92%', '14%'], ['8%', '50%'], ['50%', '50%'], ['92%', '50%'], ['8%', '84%'], ['50%', '84%'], ['92%', '84%']]

function Text({ state, size }) {
  const empty = state === 'empty'
  const [text, setText] = React.useState('1 v 3, NO ARMOR')
  const [px, setPx] = React.useState(64)
  const [color, setColor] = React.useState('#FFFFFF')
  const [bg, setBg] = React.useState(state === 'box' ? 'box' : 'outline')
  const [pos, setPos] = React.useState(state === 'box' ? 6 : 7)
  const texts = empty ? [] : [TEXTS[0], { ...TEXTS[1], text: text || 'Empty text' }]
  const [l, t] = POS[pos]
  const tx = ['0%', '-50%', '-100%'][pos % 3]
  const dark = color === '#041223'
  return (
    <Ed
      tool="text"
      timeline={<Timeline texts={texts} textSel={1} small={size === 'narrow'} />}
      viewer={
        <Viewer>
          <img src={scene('ember', 7)} alt="" className="fillimg" />
          {!empty && (
            <div className={`vtext ${bg}`} style={{ left: l, top: t, transform: `translate(${tx}, -50%)`, color, fontSize: `calc(${px} / 1080 * 100cqh)`, '--o': dark ? '#fff' : '#041223', textAlign: ['left', 'center', 'right'][pos % 3] }}>
              {text || ' '}
              {['nw', 'ne', 'sw', 'se'].map((k) => <span key={k} className={`hd h-${k}`} />)}
            </div>
          )}
        </Viewer>
      }
      panel={
        <>
          <div className="e-ih"><h2>Text</h2>{!empty && <button className="obtn sm" type="button"><Icon d={P.plus} size={16} />Add text</button>}</div>
          {empty ? (
            <div className="e-ib">
              <div className="emptyp">
                <span><Icon d={P.text} size={26} /></span>
                <b>Put words on the video</b>
                <p>A title, a score, a joke. Text starts at the playhead and you can drag it anywhere on the picture.</p>
                <button className="wbtn" type="button"><Icon d={P.plus} size={18} />Add text</button>
              </div>
            </div>
          ) : (
            <div className="e-ib">
              <div className="txlist">
                {texts.map((x, i) => <button key={i} type="button" className={i === 1 ? 'on' : ''}><Icon d={P.text} size={16} /><span className="grow">{x.text}</span><span className="tc">{fmtShort(x.start)}</span></button>)}
              </div>
              <div className="sec"><div className="lbl" style={{ margin: 0 }}>Text</div><textarea className="inp2" rows={2} value={text} onChange={(e) => setText(e.target.value)} aria-label="Text" /></div>
              <div className="sec">
                <div className="row2"><span className="grow lbl" style={{ margin: 0 }}>Size</span><span className="tc" style={{ fontSize: 13 }}>{px}</span></div>
                <input className="range" type="range" min="24" max="160" value={px} onChange={(e) => setPx(Number(e.target.value))} aria-label="Size" />
              </div>
              <div className="row2" style={{ alignItems: 'flex-start', gap: 18 }}>
                <div className="sec grow">
                  <div className="lbl" style={{ margin: 0 }}>Color</div>
                  <div className="swatches" role="radiogroup" aria-label="Color">{SWATCH.map(([c, n]) => <button key={c} type="button" role="radio" aria-checked={c === color} aria-label={n} title={n} style={{ background: c }} onClick={() => setColor(c)} />)}</div>
                </div>
                <div className="sec">
                  <div className="lbl" style={{ margin: 0 }}>Position</div>
                  <div className="posgrid" role="radiogroup" aria-label="Position">{POS.map((_, i) => <button key={i} type="button" role="radio" aria-checked={i === pos} aria-label={`${['Top', 'Middle', 'Bottom'][Math.floor(i / 3)]} ${['left', 'center', 'right'][i % 3]}`} onClick={() => setPos(i)} />)}</div>
                </div>
              </div>
              <div className="sec"><div className="lbl" style={{ margin: 0 }}>Behind the text</div><Segmented label="Behind the text" value={bg} onChange={setBg} options={[['none', 'Nothing'], ['outline', 'Outline'], ['box', 'Box']]} /></div>
              <div className="row2"><Tc label="Start" value={47} /><Tc label="End" value={61} /></div>
              <SwitchRow label="Fade in and out" on onChange={noop} />
              <button className="obtn sm danger" type="button" style={{ alignSelf: 'flex-start' }}><Icon d={P.trash} size={16} />Delete text</button>
            </div>
          )}
        </>
      }
    />
  )
}

// ── D. Montage ──

const LIB = [
  ['Squad wipe on the bridge', 'ember', 108, 134, 'nova', 'Dec 20'],
  ['Photo finish', 'drift', 8, 88, 'nova', 'Dec 19', 'HDR'],
  ['He never looked up', 'ember', 113, 22, 'kestrel', 'Dec 19', null, true],
  ['Wall ride on lap 7', 'drift', 14, 41, 'nova', 'Dec 16'],
  ['The bridge was a trap', 'ember', 219, 75, 'nova', 'Dec 17'],
  ['Chat called it', 'ember', 125, 30, 'mika', 'Dec 17', null, true],
  ['Night run, no map', 'ember', 131, 203, 'nova', 'Dec 14'],
  ['Last to first', 'drift', 21, 118, 'nova', 'Dec 12'],
]

function AddClips({ state, size }) {
  const [picked, setPicked] = React.useState(state === 'picked' ? [0, 1, 2] : [])
  const none = state === 'none'
  const loading = state === 'loading'
  const sum = picked.reduce((a, i) => a + LIB[i][3], 0)
  return (
    <Ed timeline={<Timeline small={size === 'narrow'} />}>
      <Dlg
        width={920}
        title="Add clips"
        sub="They join the end of your edit in the order you pick them. The result is always saved as a new video."
        foot={
          <>
            <span className="grow" style={{ fontSize: 13, alignSelf: 'center', color: '#FFFFFF99' }}>{picked.length ? <><b style={{ color: '#fff' }}>{picked.length} picked</b> · {fmtShort(sum)}</> : 'Nothing picked yet'}</span>
            <button className="obtn" type="button">Cancel</button>
            <button className="wbtn" type="button" disabled={!picked.length}>{picked.length ? `Add ${picked.length} clip${picked.length > 1 ? 's' : ''}` : 'Add clips'}</button>
          </>
        }
      >
        <div className="db" style={{ gap: 16, minHeight: 0 }}>
          <div className="row2">
            <div className="tcf" style={{ flex: 1 }}><Icon d={P.search} size={18} style={{ color: '#FFFFFF66' }} /><input placeholder="Search your library" aria-label="Search your library" defaultValue={none ? 'emberfal boss' : ''} /></div>
            <select className="inp2" aria-label="Game" style={{ width: 160 }}><option>All games</option><option>Emberfall</option><option>Drift Protocol</option></select>
            <select className="inp2" aria-label="Sort" style={{ width: 130 }}><option>Newest</option><option>Oldest</option><option>Longest</option></select>
          </div>
          {none ? (
            <div className="emptyp" style={{ padding: '56px 0' }}><b>No videos match “emberfal boss”</b><p>Check the spelling, or search by game or #tag.</p></div>
          ) : (
            <div className="libgrid">
              {loading ? Array.from({ length: 8 }, (_, i) => <div key={i} className="skel"><i /><b /><b /></div>) : LIB.map(([title, game, n, dur, by, date, tag, other], i) => {
                const k = picked.indexOf(i)
                return (
                  <button key={title} type="button" aria-pressed={k >= 0} className={k >= 0 ? 'on' : ''} onClick={() => setPicked(k >= 0 ? picked.filter((x) => x !== i) : [...picked, i])}>
                    <span className="pic"><img src={scene(game, n)} alt="" /><em className="tc">{fmtShort(dur)}</em><span className="no">{k >= 0 ? k + 1 : <Icon d={P.plus} size={16} />}</span>{tag && <span className="hdr">{tag}</span>}</span>
                    <strong>{title}</strong>
                    <small>{by} · {date}{other && ' · as viewers see it'}</small>
                  </button>
                )
              })}
            </div>
          )}
        </div>
      </Dlg>
    </Ed>
  )
}

const M_SRC = [
  { title: 'Last ring clutch', game: 'ember', n: 7, count: 2 },
  { title: 'Squad wipe on the bridge', game: 'ember', n: 108, count: 2 },
  { title: 'Photo finish', game: 'drift', n: 8, count: 1 },
]
const M_SEGS = [
  { name: 'Opening push', in: 12, out: 31.5, n: 3, src: 0, srcName: 'Last ring clutch' },
  { name: 'First two down', in: 18, out: 39, n: 108, src: 1, srcName: 'Squad wipe on the bridge' },
  { name: 'Photo finish', in: 61, out: 84, n: 8, game: 'drift', src: 2, srcName: 'Photo finish' },
  { name: 'Last man', in: 88, out: 112.5, n: 113, src: 1, srcName: 'Squad wipe on the bridge' },
  { name: 'The grenade', in: 121, out: 157.2, n: 7, src: 0, srcName: 'Last ring clutch' },
]

function Montage({ state, size }) {
  const gone = state === 'gone'
  const menu = state === 'save'
  const small = size === 'narrow'
  const src = gone ? M_SRC.map((s, i) => (i === 2 ? { ...s, gone: true } : s)) : M_SRC
  const segs = gone ? M_SEGS.map((s) => (s.src === 2 ? { ...s, gone: true, srcName: 'Deleted video' } : s)) : M_SEGS
  const sel = gone ? 2 : 3
  const all = total(segs)
  const start = total(segs.slice(0, sel))
  return (
    <Ed
      top={<Top title="Untitled montage" sub={`3 videos · ${fmtShort(all)} · 1920×1080 · 60 fps`} changes={7} save={<SaveButton key={state} montage open={menu} disabled={gone} label="Save as new" />} />}
      viewer={
        gone ? (
          <Viewer seg={2} name="Photo finish" color={COL[2]} src={68} time={start + 7} len={all}><div className="vmsg"><div style={{ textAlign: 'center' }}><Icon d={P.warn} size={28} style={{ color: '#F0824A' }} /><div style={{ marginTop: 8 }}>“Photo finish” was deleted from the library</div></div></div></Viewer>
        ) : (
          <Viewer img={scene('ember', 113)} seg={3} name="Last man" color={COL[3]} src={97.3} time={start + 9.3} len={all} />
        )
      }
      timeline={
        <Timeline
          segs={segs} sel={sel} sources={src} sourceOn={gone ? 0 : 1} dur={gone ? 194 : 134} from={gone ? 0 : 104} playAt={gone ? -20 : 97.3} seqAt={(start + (gone ? 7 : 9.3)) / all} small={small}
          summary={<>Edit <b className="tc">{fmt(all)}</b> from 3 videos<i className="dot">·</i>5 segments<i className="dot">·</i>1 transition</>}
        />
      }
      panel={
        gone ? (
          <>
            <Head i={2} count={5} />
            <div className="e-ib">
              <div className="failbox" role="alert">
                <b>This clip’s video is gone</b>
                <span className="muted" style={{ fontSize: 13, lineHeight: 1.5 }}>“Photo finish” was deleted from the library, so this segment can’t be used. Remove it to save the montage.</span>
                <button className="obtn sm danger" type="button" style={{ alignSelf: 'flex-start', marginTop: 4 }}>Remove segment</button>
              </div>
            </div>
          </>
        ) : (
          <SegmentPanel
            s={segs[sel]} i={sel} count={5} at={start}
            before={<button className="fromv" type="button"><img src={scene('ember', 108)} alt="" /><span className="grow"><small>From</small><b>Squad wipe on the bridge</b></span><span className="faint" style={{ fontSize: 12.5 }}>Open</span></button>}
            note={<Note>Every clip is fitted to 1920×1080 at 60 fps. “Photo finish” is HDR and becomes SDR to match the others.</Note>}
          />
        )
      }
    />
  )
}

const WIDE = ['desktop', 'narrow']
export const EDITOR = [
  {
    id: 'save-menu', title: 'Save menu', sizes: WIDE,
    note: 'Save keeps doing what it does today. The arrow beside it holds the two new ways to save.',
    states: [['open', 'Open'], ['default', 'Closed'], ['one', 'One segment', 'With a single segment there is nothing to split, so that choice says what it needs.'], ['locked', 'No upload permission', 'An account that can edit but not upload can only replace.']],
    render: ({ go, ...p }) => <SaveMenu {...p} go={(id) => go(id)} />,
  },
  {
    id: 'save-new', title: 'Save as a new video', sizes: WIDE,
    note: 'Built on today’s render dialog, with a title and visibility for the new video.',
    states: [['default', 'Default'], ['copy', 'Plain cut', 'One segment with no other changes is copied rather than rendered, so it takes seconds and says so.'], ['full', 'No space left'], ['done', 'Saved']],
    render: (p) => <SaveNew {...p} />,
  },
  {
    id: 'save-split', title: 'Save each segment', sizes: WIDE,
    note: 'Titles start as the segment names and can be changed here.',
    states: [['default', 'Default']],
    render: (p) => <SaveSplit {...p} />,
  },
  {
    id: 'split-progress', title: 'Saving several videos', sizes: WIDE,
    note: 'Each video is ready as soon as its own render ends.',
    states: [['running', 'Saving'], ['failed', 'One failed', 'A failure names the video and leaves the finished ones alone.'], ['done', 'Finished']],
    render: (p) => <SplitProgress {...p} />,
  },
  {
    id: 'speed', title: 'Speed', sizes: WIDE,
    note: 'Set per segment. The speed shows on the segment’s card, and the card’s width follows its new length. Try the slider.',
    states: [['slow', 'Half speed'], ['default', 'Normal'], ['slowest', 'Quarter speed'], ['fast', 'Double, muted']],
    render: (p) => <Speed {...p} />,
  },
  {
    id: 'frame', title: 'Frame', sizes: WIDE,
    note: 'The shape is for the whole edit; what stays in frame is set per segment. Drag the frame on the video.',
    states: [['fill', 'Vertical, fill'], ['fit', 'Vertical, fit'], ['square', 'Square'], ['wide', 'Original shape']],
    render: (p) => <Frame {...p} />,
  },
  {
    id: 'text', title: 'Text', sizes: WIDE,
    note: 'Text gets its own lane above the edit. Everything in the panel works, so try the text, size, color and position.',
    states: [['outline', 'Outline'], ['box', 'Box'], ['empty', 'No text yet']],
    render: (p) => <Text {...p} />,
  },
  {
    id: 'add-clips', title: 'Add clips', sizes: WIDE,
    note: 'Opened from the timeline. For a video you can’t edit, the montage uses the version viewers see, and the card says so.',
    states: [['picked', 'Picking'], ['start', 'Nothing picked'], ['none', 'No results'], ['loading', 'Loading']],
    render: (p) => <AddClips {...p} />,
  },
  {
    id: 'montage', title: 'Montage timeline', sizes: WIDE,
    note: 'Tabs pick which video the source lane shows. Each card in the edit names the video it came from.',
    states: [['default', 'Default'], ['save', 'Save menu'], ['gone', 'A video was deleted']],
    render: (p) => <Montage {...p} />,
  },
]
