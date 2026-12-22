// The editor's edit list, as the server keeps it (fireshare/video_edit.py), and the
// arithmetic the viewer and timeline share: where each segment plays in the edit,
// which segment plays at a moment of it, and what changed since the last save.
//
//   { segments: [{ id, name, in, out, audio }], transitions: [{ type, duration, audio }],
//     audio: null | { mode, tracks: [{ index, on, db }], one, loudnorm, keep_originals } }
//
// and, only when used: frame: { shape, mode }, texts: [{ id, text, x, y, align, size, color,
// back, start, end, fade }], and on a segment speed, focus and source (another video's id,
// which makes the edit a montage).

export const MIN_SEGMENT = 0.5
export const MIN_TRANSITION = 0.1
export const MAX_TRANSITION = 5
export const MIN_DB = -30
export const MAX_DB = 12
export const MAX_SEGMENTS = 50
export const MAX_TEXTS = 30
export const MAX_TEXT_LENGTH = 300
export const MIN_TEXT_TIME = 0.1
export const SPEEDS = [0.25, 0.5, 0.75, 1, 1.5, 2, 4]
/** The shapes an edit can be given, as width over height. */
export const SHAPES = { '16:9': 16 / 9, '9:16': 9 / 16, '1:1': 1, '4:5': 4 / 5 }
const MAX_SIDE = 2160

// Each segment keeps its colour wherever it moves, picked from these in turn.
export const SEGMENT_COLORS = ['#3399FF', '#B48CFF', '#F0A04A', '#F06FA8', '#4FD1C5', '#F5D04A', '#7CC4FF', '#FF8A80']

const A = '#2E6FB8'
const B = '#F0A04A'
// [xfade name, label, the tile's picture of it]
export const TRANSITIONS = [
  ['cut', 'Cut', `linear-gradient(90deg,${A} 50%,${B} 50%)`],
  ['fade', 'Crossfade', `linear-gradient(90deg,${A} 12%,${B} 88%)`],
  ['fadeblack', 'Dip to black', `linear-gradient(90deg,${A} 8%,#000 50%,${B} 92%)`],
  ['fadewhite', 'Dip to white', `linear-gradient(90deg,${A} 8%,#fff 50%,${B} 92%)`],
  ['dissolve', 'Dissolve', `conic-gradient(${A} 25%,${B} 0 50%,${A} 0 75%,${B} 0) 0 0/5px 5px`],
  ['fadegrays', 'Through gray', `linear-gradient(90deg,${A} 8%,#8A9098 50%,${B} 92%)`],
  ['wipeleft', 'Wipe left', `linear-gradient(90deg,${A} 62%,${B} 62%)`],
  ['wiperight', 'Wipe right', `linear-gradient(90deg,${B} 38%,${A} 38%)`],
  ['slideleft', 'Slide left', `linear-gradient(90deg,${A} 54%,#000 54% 57%,${B} 57%)`],
  ['slideright', 'Slide right', `linear-gradient(90deg,${B} 43%,#000 43% 46%,${A} 46%)`],
  ['smoothleft', 'Smooth left', `linear-gradient(90deg,${A} 42%,${B} 68%)`],
  ['circleopen', 'Circle open', `radial-gradient(circle,${B} 36%,${A} 37%)`],
  ['circleclose', 'Circle close', `radial-gradient(circle,${A} 36%,${B} 37%)`],
  ['radial', 'Clock wipe', `conic-gradient(${B} 0 140deg,${A} 140deg)`],
  ['pixelize', 'Pixelate', `conic-gradient(${A} 25%,${B} 0 50%,${A} 0 75%,${B} 0) 0 0/16px 16px`],
  ['zoomin', 'Zoom in', `radial-gradient(circle,${B} 0 22%,${A} 64%)`],
  ['hblur', 'Blur', `linear-gradient(90deg,${A},#7C86A6,${B})`],
  ['squeezeh', 'Squeeze', `linear-gradient(90deg,${A} 30%,${B} 30% 70%,${A} 70%)`],
]
export const TRANSITION_NAMES = Object.fromEntries(TRANSITIONS.map(([id, name]) => [id, name]))

const round3 = (x) => Math.round(x * 1000) / 1000

/** "1:24.85", or "1:02:03.50" past an hour. */
export const fmt = (seconds) => {
  const s = Math.max(0, seconds || 0)
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const r = (s - h * 3600 - m * 60).toFixed(2).padStart(5, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${r}` : `${m}:${r}`
}

/** "12:04", without the hundredths. */
export const fmtShort = (seconds) => {
  const s = Math.max(0, Math.round(seconds || 0))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const r = String(s % 60).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${r}` : `${m}:${r}`
}

/** "about 38 s", "about 6 min", "about 1 h 10 min". */
export const fmtAbout = (seconds) => {
  if (!Number.isFinite(seconds) || seconds < 0) return null
  if (seconds < 50) return `${Math.max(1, Math.round(seconds / 5) * 5)} s`
  if (seconds < 90) return '1 min'
  if (seconds < 3600) return `${Math.round(seconds / 60)} min`
  const h = Math.floor(seconds / 3600)
  const m = Math.round((seconds % 3600) / 60)
  return m ? `${h} h ${m} min` : `${h} h`
}

export const dbText = (v) => (v === 0 ? '0.0 dB' : `${v > 0 ? '+' : '−'}${Math.abs(v).toFixed(1)} dB`)

export const newId = () => Math.random().toString(36).slice(2, 10)

export const speedOf = (s) => s.speed || 1
/** How long a segment plays, at its speed. */
export const segmentLength = (s) => (s.out - s.in) / speedOf(s)
/** Whether nothing is done to a segment but cutting it from the video. */
export const isPlainSegment = (s) => s.audio !== false && speedOf(s) === 1 && !s.source

// ── The picture ──────────────────────────────────────────────────────────────

const near = (a, b) => Math.abs(a / b - 1) < 0.01
export const sameShape = near
/** The shape in SHAPES a picture of this width over height has, or null. */
export const shapeOf = (ratio) => Object.keys(SHAPES).find((k) => near(SHAPES[k], ratio)) || null

/** The size the edit of a video this large comes out at, as the server works it out. */
export const frameSize = (edit, width, height) => {
  const even = (n) => Math.round(n / 2) * 2
  if (!edit?.frame) return { width: Math.floor(width / 2) * 2, height: Math.floor(height / 2) * 2 }
  const shape = SHAPES[edit.frame.shape]
  const side = Math.min(width, height, MAX_SIDE)
  return shape >= 1 ? { width: even(side * shape), height: even(side) } : { width: even(side), height: even(side / shape) }
}

/** The part of a picture (of shape `from`) that fills a frame (of shape `to`) around its
 * focus, as shares of the picture. */
export const cropWindow = (from, to, focus = 0.5) => {
  const across = from >= to
  const size = across ? to / from : from / to
  const start = Math.min(Math.max(focus - size / 2, 0), 1 - size)
  return across ? { across, size, x: start, y: 0, w: size, h: 1 } : { across, size, x: 0, y: start, w: 1, h: size }
}

export const isMontage = (edit) => edit.segments.some((s) => s.source)
/** The videos an edit takes segments from, '' for the one being edited, which is first. */
export const sourceKeys = (edit) => ['', ...new Set(edit.segments.map((s) => s.source).filter(Boolean))]

/** Where each segment plays: its place in the edit (progStart), its place in the strip
 * of cards laid end to end (rawStart), and the transition into and out of it. */
export const layout = (edit) => {
  let raw = 0
  let prog = 0
  const items = edit.segments.map((seg, i) => {
    const dur = segmentLength(seg)
    const into = i > 0 ? edit.transitions[i - 1] : null
    const outOf = i < edit.segments.length - 1 ? edit.transitions[i] : null
    const item = { ...seg, i, num: i + 1, dur, rawStart: raw, progStart: prog, into, outOf }
    raw += dur
    prog += dur - (outOf ? outOf.duration : 0)
    return item
  })
  return { items, rawTotal: raw, total: Math.max(prog, 0) }
}

/** The segment playing at time t of the edit, and how far into it. Where two overlap in
 * a transition, the earlier one, with the later one as `next`. */
export const locate = (lay, t) => {
  const { items } = lay
  if (!items.length) return null
  let index = 0
  for (let i = 0; i < items.length; i += 1) if (t >= items[i].progStart - 1e-6) index = i
  // In the overlap of a transition the outgoing segment is still the current one.
  if (index > 0) {
    const prev = items[index - 1]
    if (t < prev.progStart + prev.dur - 1e-6) index -= 1
  }
  const item = items[index]
  const offset = Math.min(Math.max(t - item.progStart, 0), item.dur)
  const next = items[index + 1]
  const overlapStart = next ? next.progStart : Infinity
  const inTransition = next && item.outOf && item.outOf.type !== 'cut' && t >= overlapStart - 1e-6
  return {
    item,
    offset,
    source: item.in + offset * speedOf(item),
    raw: item.rawStart + offset,
    next: inTransition ? next : null,
    progress: inTransition ? Math.min(1, (t - overlapStart) / item.outOf.duration) : 0,
  }
}

/** Where second t of a segment's video plays in the edit. */
export const programTime = (item, t) => item.progStart + Math.min(Math.max((t - item.in) / speedOf(item), 0), Math.max(item.dur - 0.001, 0))

/** A time of the edit as a place in the strip of cards laid end to end, and back. The two
 * differ by the transitions, which overlap the cards. */
export const toRaw = (lay, t) => (t >= lay.total ? lay.rawTotal : (locate(lay, t)?.raw ?? 0))
export const fromRaw = (lay, raw) => {
  const item = lay.items.findLast((it) => raw >= it.rawStart) || lay.items[0]
  return item ? Math.min(item.progStart + Math.max(raw - item.rawStart, 0), lay.total) : 0
}

/** The longest a transition between segments a and b may be: half the shorter one. */
export const maxTransition = (a, b) =>
  Math.max(MIN_TRANSITION, Math.min(MAX_TRANSITION, Math.floor((Math.min(segmentLength(a), segmentLength(b)) / 2) * 10) / 10))

/** The edit with every transition held to what its segments now allow. Trimming a
 * segment shorter than twice a transition beside it shortens that transition. */
export const fitTransitions = (edit) => {
  const transitions = edit.transitions.map((t, i) => {
    if (t.type === 'cut') return t
    const max = maxTransition(edit.segments[i], edit.segments[i + 1])
    // Too short, sped up, for any overlap at all.
    if (Math.min(segmentLength(edit.segments[i]), segmentLength(edit.segments[i + 1])) / 2 < MIN_TRANSITION) return { type: 'cut', duration: 0, audio: true }
    return t.duration > max ? { ...t, duration: max } : t
  })
  return { ...edit, transitions }
}

/** Audio settings as the editor shows them, for any edit: null (the track the original
 * plays) becomes that track alone. */
export const audioView = (audio, tracks) => {
  const defaultIndex = Math.max(0, tracks.findIndex((t) => t.default))
  const base = {
    mode: tracks.length > 1 ? 'one' : 'mix',
    tracks: tracks.map((t) => ({ index: t.index, on: true, db: 0 })),
    one: defaultIndex,
    loudnorm: false,
    keep_originals: false,
  }
  if (!audio) return base
  return {
    ...base,
    ...audio,
    tracks: base.tracks.map((t) => audio.tracks?.find((x) => x.index === t.index) || t),
  }
}

/** The audio settings to send: null when they play just what the original plays. */
export const audioForServer = (view, tracks) => {
  if (!tracks.length || !view) return null
  if (view.loudnorm || view.keep_originals) return view
  const defaultIndex = Math.max(0, tracks.findIndex((t) => t.default))
  if (view.mode === 'one' && view.one === defaultIndex) return null
  if (tracks.length === 1 && view.mode === 'mix' && view.tracks[0].on && view.tracks[0].db === 0) return null
  return view
}

const segmentKey = (s) => ({
  id: s.id,
  name: (s.name || '').trim(),
  in: round3(s.in),
  out: round3(s.out),
  audio: s.audio !== false,
  speed: speedOf(s) === 1 ? undefined : speedOf(s),
  focus: (s.focus ?? 0.5) === 0.5 ? undefined : round3(s.focus),
  source: s.source || undefined,
})
const textKey = (t) => JSON.stringify([t.text, t.x, t.y, t.align, t.size, t.color, t.back, round3(t.start), round3(t.end), t.fade !== false])

/** The edit as the server would keep it, for comparing two edits. */
export const canonical = (edit, tracks) =>
  JSON.stringify({
    segments: edit.segments.map(segmentKey),
    frame: edit.frame ? [edit.frame.shape, edit.frame.mode] : undefined,
    texts: edit.texts?.length ? edit.texts.map(textKey) : undefined,
    transitions: edit.transitions.map((t) =>
      t.type === 'cut' ? { type: 'cut' } : { type: t.type, duration: round3(t.duration), audio: t.audio !== false },
    ),
    audio: audioForServer(edit.audio, tracks),
  })

/** How many things differ between two edits, for the "unsaved changes" chip: each
 * segment added, removed, trimmed, renamed, muted, sped up or moved in the frame, the
 * order, each transition, the shape, each text, and the audio settings. */
export const countChanges = (saved, edit, tracks) => {
  let n = 0
  const before = Object.fromEntries(saved.segments.map((s) => [s.id, s]))
  const after = Object.fromEntries(edit.segments.map((s) => [s.id, s]))
  for (const s of edit.segments) {
    const b = before[s.id]
    if (!b) n += 1
    else if (JSON.stringify(segmentKey(b)) !== JSON.stringify(segmentKey(s))) n += 1
  }
  for (const s of saved.segments) if (!after[s.id]) n += 1
  const kept = edit.segments.filter((s) => before[s.id]).map((s) => s.id)
  const keptBefore = saved.segments.filter((s) => after[s.id]).map((s) => s.id)
  if (kept.join() !== keptBefore.join()) n += 1
  const tKey = (t) => (t.type === 'cut' ? 'cut' : `${t.type}:${round3(t.duration)}:${t.audio !== false}`)
  const pairs = (e) => e.transitions.map((t, i) => [`${e.segments[i].id}>${e.segments[i + 1].id}`, tKey(t)])
  const savedPairs = Object.fromEntries(pairs(saved))
  for (const [pair, key] of pairs(edit)) {
    if ((savedPairs[pair] ?? 'cut') !== key && !(savedPairs[pair] === undefined && key === 'cut')) n += 1
  }
  if ((saved.frame?.shape || '') !== (edit.frame?.shape || '') || (saved.frame && edit.frame && saved.frame.mode !== edit.frame.mode)) n += 1
  const textsBefore = Object.fromEntries((saved.texts || []).map((t) => [t.id, textKey(t)]))
  const textsNow = Object.fromEntries((edit.texts || []).map((t) => [t.id, textKey(t)]))
  for (const [id, key] of Object.entries(textsNow)) if (textsBefore[id] !== key) n += 1
  for (const id of Object.keys(textsBefore)) if (!textsNow[id]) n += 1
  if (JSON.stringify(audioForServer(saved.audio, tracks)) !== JSON.stringify(audioForServer(edit.audio, tracks))) n += 1
  return n
}

/** The edit with segment `id` cut in two at source time t. */
export const splitAt = (edit, id, t) => {
  const i = edit.segments.findIndex((s) => s.id === id)
  if (i < 0) return null
  const seg = edit.segments[i]
  if (t - seg.in < MIN_SEGMENT || seg.out - t < MIN_SEGMENT) return null
  if (edit.segments.length >= MAX_SEGMENTS) return null
  const first = { ...seg, out: round3(t) }
  const second = { ...seg, id: newId(), name: seg.name ? `${seg.name} (2)` : '', in: round3(t) }
  const segments = [...edit.segments.slice(0, i), first, second, ...edit.segments.slice(i + 1)]
  const transitions = [...edit.transitions.slice(0, i), { type: 'cut', duration: 0, audio: true }, ...edit.transitions.slice(i)]
  return fitTransitions({ ...edit, segments, transitions })
}

/** The edit without segment `id`, dropping the transition that joined it to the next
 * (or, for the last segment, the previous). */
export const removeSegment = (edit, id) => {
  const i = edit.segments.findIndex((s) => s.id === id)
  if (i < 0 || edit.segments.length < 2) return null
  const segments = edit.segments.filter((s) => s.id !== id)
  const transitions = edit.transitions.slice()
  transitions.splice(Math.min(i, transitions.length - 1), 1)
  return fitTransitions({ ...edit, segments, transitions })
}

/** The edit with segment `from` moved to position `to`. The transitions stay where they
 * are, between whichever segments are now there. */
export const moveSegment = (edit, from, to) => {
  if (from === to || from < 0 || to < 0 || from >= edit.segments.length || to >= edit.segments.length) return null
  const segments = edit.segments.slice()
  const [moved] = segments.splice(from, 1)
  segments.splice(to, 0, moved)
  return fitTransitions({ ...edit, segments })
}

/** The edit with a new segment from source time a to b, after position `after` (the end
 * when null). `extra` is what else it has: its name, or the video it is from. */
export const insertSegment = (edit, a, b, after = null, extra = {}) => {
  if (edit.segments.length >= MAX_SEGMENTS || b - a < MIN_SEGMENT) return null
  const seg = { id: newId(), name: '', audio: true, ...extra, in: round3(a), out: round3(b) }
  const at = after === null ? edit.segments.length : after + 1
  const segments = [...edit.segments.slice(0, at), seg, ...edit.segments.slice(at)]
  const transitions = edit.transitions.slice()
  if (segments.length > 1) transitions.splice(Math.min(Math.max(at - 1, 0), transitions.length), 0, { type: 'cut', duration: 0, audio: true })
  return { edit: fitTransitions({ ...edit, segments, transitions }), id: seg.id }
}

/** Colours for segments: each keeps the one it has, and a new one takes the first free. */
export const assignColors = (segments, previous = {}) => {
  const colors = {}
  const used = new Set()
  for (const s of segments) {
    if (previous[s.id]) {
      colors[s.id] = previous[s.id]
      used.add(previous[s.id])
    }
  }
  let next = 0
  for (const s of segments) {
    if (colors[s.id]) continue
    let pick = SEGMENT_COLORS.find((c) => !used.has(c))
    if (!pick) pick = SEGMENT_COLORS[next++ % SEGMENT_COLORS.length]
    colors[s.id] = pick
    used.add(pick)
  }
  return colors
}

export const segmentName = (seg, num) => (seg.name || '').trim() || `Segment ${num}`

/** Labels like the transition chips': "Crossfade 0.5s", or "Cut". */
export const transitionLabel = (t) => (!t || t.type === 'cut' ? 'Cut' : `${TRANSITION_NAMES[t.type]} ${t.duration.toFixed(1)}s`)

// ── Undo and redo ─────────────────────────────────────────────────────────────

/** History of edits. A change with the same `key` as the one before it, within a
 * moment, is folded into it, so dragging a slider is one step to undo. */
export const historyReducer = (state, action) => {
  switch (action.type) {
    case 'reset':
      return { past: [], present: action.edit, future: [], lastKey: null, lastAt: 0 }
    case 'set': {
      const now = Date.now()
      const next = typeof action.edit === 'function' ? action.edit(state.present) : action.edit
      if (!next || next === state.present) return state
      const fold = action.key && action.key === state.lastKey && now - state.lastAt < 800
      return {
        past: fold ? state.past : [...state.past.slice(-199), state.present],
        present: next,
        future: [],
        lastKey: action.key || null,
        lastAt: now,
      }
    }
    case 'undo':
      if (!state.past.length) return state
      return {
        past: state.past.slice(0, -1),
        present: state.past[state.past.length - 1],
        future: [state.present, ...state.future],
        lastKey: null,
        lastAt: 0,
      }
    case 'redo':
      if (!state.future.length) return state
      return {
        past: [...state.past, state.present],
        present: state.future[0],
        future: state.future.slice(1),
        lastKey: null,
        lastAt: 0,
      }
    default:
      return state
  }
}

/** A step for the timeline's ruler: the smallest of these that puts labels at least
 * `minPx` apart. */
export const rulerStep = (duration, widthPx, minPx = 90) => {
  const steps = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600]
  const perSecond = widthPx / Math.max(duration, 1)
  return steps.find((s) => s * perSecond >= minPx) || steps[steps.length - 1]
}

/** The overall share done of a render job, 0 to 100, and its running step. Each step
 * counts for about the time it takes; the encoding ones most. */
const STEP_WEIGHTS = { save: 0, check: 2, render: 64, cut: 8, library: 4, tonemap: 18, poster: 3, copies: 13 }
// A job saving each segment as its own video has a step for each (video-0, video-1).
const stepWeight = (s) => (s.key.startsWith('video-') ? 64 : (STEP_WEIGHTS[s.key] ?? 5))
export const jobProgress = (job) => {
  const steps = job?.steps || []
  const total = steps.reduce((sum, s) => sum + stepWeight(s), 0) || 1
  let done = 0
  let running = null
  steps.forEach((s, i) => {
    const w = stepWeight(s)
    if (s.status === 'done' || s.status === 'failed' || s.status === 'skipped') done += w
    else if (s.status === 'running') {
      running = { ...s, number: i + 1 }
      const pct = job.progress?.percent
      if (Number.isFinite(pct)) done += (w * Math.min(pct, 100)) / 100
    }
  })
  const percent = job?.status === 'done' ? 100 : Math.min(99, Math.round((done / total) * 100))
  return { percent, running, count: steps.length }
}

/** Seconds a running job has left, from how long it has taken so far, or null. */
export const jobSecondsLeft = (job, percent) => {
  if (!job?.started_at || !percent || percent < 4) return null
  const elapsed = (Date.now() - new Date(job.started_at).getTime()) / 1000
  if (elapsed <= 0) return null
  return (elapsed / percent) * (100 - percent)
}

/** What a render came to: 'done', 'failed', or 'cancelled' with nothing to show for it.
 * One that saves several videos has done what it could even when stopped or when some
 * failed, and says so itself. */
export const jobOutcome = (job) => {
  const results = job.output === 'replace' ? [] : job.results || []
  if (results.some((r) => r.status === 'failed')) return 'failed'
  if (job.status === 'cancelled') return results.some((r) => r.status === 'done') ? 'done' : job.error?.startsWith('Stopped after') ? 'failed' : 'cancelled'
  return job.status
}

export const isActive = (job) => job && (job.status === 'queued' || job.status === 'running')
