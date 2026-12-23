import { cropWindow, locate, sameShape, speedOf } from './editModel'

// Plays the editor's preview with no rendering: the original (or a copy of it) in two
// <video> elements, jumping between segments and drawing each transition in CSS over
// the overlap. Two elements so the next segment is already loaded at its first frame
// when the cut comes, and so both can play through a transition.
//
// The sound goes through Web Audio once playback starts: each element's own track
// (the one the original plays), or, when the edit mixes other tracks of the file,
// each track's audio extract, kept in step with the picture. Levels, solo, muted
// segments and crossfades are gains on those; meters read them. Another video's segment
// plays the sound its own file has.
//
// Each element sits in a deck, which transitions move and fade as one: the video, and
// behind it a small canvas with the blurred copy a fitted picture is shown over.
//
// What each element plays is one of the engine's sources, by key: '' the video being
// edited, another video's id in a montage, 'rendered' the file the last render made.
// Where one is gone or can't be played, its time passes with no picture.
//
// Modes: program plays the edit from its sources; source plays one of them whole;
// rendered plays the file the last render made, whose time is the edit's.
// Times: in program and rendered mode, seconds of the edit; in source mode, of
// that source.

const EPS = 0.03
const SMOOTH = 0.015

const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi)
const dbToGain = (db) => Math.pow(10, db / 20)

/** The styles that draw transition `type` at progress p (0 to 1) between the outgoing
 * picture a and the incoming one b, and the colour laid over both, if any. */
export const transitionStyles = (type, p) => {
  const a = { zIndex: 1 }
  const b = { zIndex: 2, opacity: 1 }
  let wash = null
  switch (type) {
    case 'fadeblack':
      a.opacity = clamp(1 - 2 * p, 0, 1)
      b.opacity = clamp(2 * p - 1, 0, 1)
      break
    case 'fadewhite':
      a.opacity = p < 0.5 ? 1 : 0
      b.opacity = p < 0.5 ? 0 : 1
      wash = { background: '#fff', opacity: 1 - Math.abs(2 * p - 1) }
      break
    case 'fadegrays':
      a.filter = `grayscale(${clamp(2 * p, 0, 1)})`
      b.filter = `grayscale(${clamp(2 - 2 * p, 0, 1)})`
      b.opacity = p
      break
    case 'hblur':
      a.filter = `blur(${(p * 10).toFixed(1)}px)`
      b.filter = `blur(${((1 - p) * 10).toFixed(1)}px)`
      b.opacity = p
      break
    case 'wipeleft':
      b.clipPath = `inset(0 0 0 ${((1 - p) * 100).toFixed(2)}%)`
      break
    case 'wiperight':
      b.clipPath = `inset(0 ${((1 - p) * 100).toFixed(2)}% 0 0)`
      break
    case 'slideleft':
      a.transform = `translateX(${(-p * 100).toFixed(2)}%)`
      b.transform = `translateX(${((1 - p) * 100).toFixed(2)}%)`
      break
    case 'slideright':
      a.transform = `translateX(${(p * 100).toFixed(2)}%)`
      b.transform = `translateX(${(-(1 - p) * 100).toFixed(2)}%)`
      break
    case 'smoothleft': {
      const edge = (1 - p) * 120
      b.maskImage = `linear-gradient(90deg,transparent ${(edge - 20).toFixed(1)}%,#000 ${edge.toFixed(1)}%)`
      break
    }
    case 'circleopen':
      b.clipPath = `circle(${(p * 75).toFixed(2)}% at 50% 50%)`
      break
    case 'circleclose':
      a.zIndex = 2
      b.zIndex = 1
      a.clipPath = `circle(${((1 - p) * 75).toFixed(2)}% at 50% 50%)`
      break
    case 'radial':
      b.maskImage = `conic-gradient(#000 ${(p * 360).toFixed(1)}deg,transparent 0)`
      break
    case 'zoomin':
      a.zIndex = 2
      b.zIndex = 1
      a.transform = `scale(${(1 + p).toFixed(3)})`
      a.opacity = 1 - p
      break
    case 'squeezeh':
      a.zIndex = 2
      b.zIndex = 1
      a.transform = `scaleY(${(1 - p).toFixed(3)})`
      break
    default:
      // fade, dissolve, pixelize: a crossfade is as close as CSS gets.
      b.opacity = p
  }
  return [a, b, wash]
}

const CLEAR = {
  visibility: 'visible',
  opacity: '1',
  transform: '',
  clipPath: '',
  maskImage: '',
  webkitMaskImage: '',
  filter: '',
  zIndex: '1',
}

export default class PreviewEngine {
  constructor() {
    this.videos = [null, null]
    this.wash = null
    this.active = 0
    this.deckItem = [-1, -1]
    this.deckKey = ['', '']
    this.deckUrl = [null, null]
    // Where each element is to be once its file has loaded, or, for one that has none,
    // where it would be.
    this.pending = [null, null]
    this.sources = {}
    this.sourceKey = ''
    // The shape the edit is shown in ({ratio, mode}), or null to show pictures whole.
    this.frame = null
    this.mode = 'program'
    this.lay = { items: [], total: 0, rawTotal: 0 }
    this.fps = 30
    this.t = 0
    this.playing = false
    this.rate = 1
    this.loopRange = null
    this.lastTick = 0
    this.listeners = new Set()
    this.raf = null
    this.lastEmit = 0
    // Audio: the file's tracks, the editor's settings for them, the track to hear alone.
    this.tracks = []
    this.audioView = null
    this.solo = null
    this.extractUrl = null
    this.volume = 1
    this.muted = false
    // The video elements play from another origin (the S3 bucket), whose sound an
    // audio graph would only hear as silence: they keep their own, at their volume.
    this.direct = false
    this.ctx = null
    this.graph = null
    this.peaks = {}
  }

  // ── Wiring ──────────────────────────────────────────────────────────────────

  /** `direct`: some of the files are on another origin. New elements come with it, as
   * one whose sound is in the graph can't be taken out again. */
  attach(videos, wash, direct = false) {
    this.pause()
    if (this.ctx) {
      for (const deck of this.graph?.extracts || []) for (const el of deck) el?.pause()
      this.ctx.close().catch(() => {})
      this.ctx = null
      this.graph = null
    }
    this.direct = direct
    this.videos = videos
    this.wash = wash
    this.deckUrl = [null, null]
    this.pending = [null, null]
    videos.forEach((v, d) => {
      v.preload = 'auto'
      v.playsInline = true
      v.muted = true
      v.disablePictureInPicture = true
      v.addEventListener('loadedmetadata', () => {
        if (this.pending[d] === null || !this.deckUrl[d]) return
        v.currentTime = this.pending[d]
        this.pending[d] = null
        // A new file starts at the normal speed.
        this.setPace(d)
      })
      for (const event of ['seeked', 'loadeddata']) v.addEventListener(event, () => this.drawBack(d))
    })
    this.seek(this.t)
  }

  subscribe(fn) {
    this.listeners.add(fn)
    return () => this.listeners.delete(fn)
  }

  emit(force = false) {
    const now = performance.now()
    if (!force && now - this.lastEmit < 30) return
    this.lastEmit = now
    const snapshot = this.snapshot()
    for (const fn of this.listeners) fn(snapshot)
  }

  /** Whether one element plays straight through, as in source and rendered mode. */
  linear() {
    return this.mode !== 'program'
  }

  snapshot() {
    const loc = this.mode !== 'source' ? locate(this.lay, this.t) : null
    return {
      t: this.t,
      mode: this.mode,
      playing: this.playing,
      length: this.length(),
      source: loc ? loc.source : this.t,
      sourceKey: loc ? loc.item.source || '' : this.sourceKey,
      raw: loc ? loc.raw : null,
      itemId: loc ? loc.item.id : null,
      rate: this.rate,
    }
  }

  destroy() {
    this.pause()
    for (const deck of this.graph?.extracts || []) for (const el of deck) el?.pause()
    this.ctx?.close().catch(() => {})
    this.listeners.clear()
  }

  // ── What plays ──────────────────────────────────────────────────────────────

  /** The files to play from: {key: {url, duration, ratio}}. */
  setSources(sources) {
    this.sources = sources
    const stale = this.deckKey.some((key, d) => this.deckUrl[d] !== (sources[key]?.url || null))
    if (stale) this.seek(this.t)
    else this.repaint()
  }

  /** Which of them source mode plays. */
  setSourceKey(key, at = 0) {
    if (key === this.sourceKey) return
    this.sourceKey = key
    if (this.mode === 'source') this.seek(at)
  }

  setFrame(frame) {
    this.frame = frame
    this.repaint()
  }

  /** Put element d at second t of a source. */
  cue(d, key, t) {
    const v = this.videos[d]
    const url = this.sources[key]?.url || null
    this.deckKey[d] = key
    if (this.deckUrl[d] !== url) {
      this.deckUrl[d] = url
      if (url) v.src = url
      else v.removeAttribute('src')
      v.load()
    }
    if (this.plays(d) && v.readyState >= 1) {
      this.pending[d] = null
      v.currentTime = t
    } else this.pending[d] = t
  }

  /** Whether element d has a file that plays. */
  plays(d) {
    return Boolean(this.deckUrl[d]) && !this.videos[d].error
  }

  /** Where element d is in its source. */
  at(d) {
    return this.pending[d] ?? this.videos[d].currentTime
  }

  itemKey(item) {
    return item.source || ''
  }

  pace(d) {
    const item = this.linear() ? null : this.lay.items[this.deckItem[d]]
    return Math.min(this.rate * (item ? speedOf(item) : 1), 16)
  }

  setPace(d) {
    this.videos[d].playbackRate = this.pace(d)
  }

  setEdit(lay) {
    this.lay = lay
    if (this.mode === 'program') {
      const wasPlaying = this.playing
      this.seek(Math.min(this.t, this.length()))
      if (wasPlaying && !this.playing) this.play()
    }
  }

  setMode(mode, at) {
    if (mode === this.mode) return
    const wasPlaying = this.playing
    this.pause()
    this.mode = mode
    this.seek(at ?? 0)
    this.updateAudio(this.mode === 'program' ? locate(this.lay, this.t) : null)
    if (wasPlaying) this.play()
  }

  setFps(fps) {
    if (fps) this.fps = fps
  }

  setLoop(range) {
    this.loopRange = range && range.end - range.start > 0.2 ? range : null
  }

  setRate(rate) {
    this.rate = rate
    for (let d = 0; d < 2; d += 1) if (this.videos[d]) this.setPace(d)
    this.emit(true)
  }

  length() {
    if (this.mode === 'program') return this.lay.total
    return this.sources[this.linearKey()]?.duration || (this.mode === 'rendered' ? this.lay.total : 0)
  }

  linearKey() {
    return this.mode === 'rendered' ? 'rendered' : this.sourceKey
  }

  // ── Transport ───────────────────────────────────────────────────────────────

  seek(t) {
    const end = this.length()
    this.t = clamp(t || 0, 0, Math.max(end - (this.mode === 'program' ? 0.001 : 0), 0))
    const [v0, v1] = this.videos
    if (!v0 || !v1) return
    if (this.linear()) {
      this.cue(this.active, this.linearKey(), this.t)
      this.setPace(this.active)
      this.videos[1 - this.active].pause()
      this.deckItem = [-1, -1]
      this.paint(null)
      this.updateAudio(null)
      if (this.playing) this.playVideo(this.active)
      this.emit(true)
      return
    }
    const loc = locate(this.lay, this.t)
    if (!loc) {
      this.paint(null)
      this.emit(true)
      return
    }
    const d = this.active
    const o = 1 - d
    const items = this.lay.items
    this.deckItem[d] = loc.item.i
    this.cue(d, this.itemKey(loc.item), loc.source)
    this.setPace(d)
    if (this.playing) this.playVideo(d)
    if (loc.next) {
      this.load(o, loc.next, this.t)
      if (this.playing) this.playVideo(o)
    } else {
      this.videos[o].pause()
      this.load(o, items[loc.item.i + 1])
    }
    this.paint(loc)
    this.updateAudio(loc)
    this.emit(true)
  }

  /** Have element d ready to play a segment from second t of the edit, or from its start. */
  load(d, item, t = null) {
    this.deckItem[d] = item ? item.i : -1
    if (!item) return
    this.cue(d, this.itemKey(item), item.in + (t === null ? 0 : Math.max(0, t - item.progStart) * speedOf(item)))
    this.setPace(d)
  }

  step(frames) {
    this.pause()
    this.seek(this.t + frames / (this.fps || 30))
  }

  toggle() {
    if (this.playing) this.pause()
    else this.play()
  }

  play() {
    if (this.playing || !this.videos[0]) return
    if (this.t >= this.length() - 0.05) this.seek(this.loopRange ? this.loopRange.start : 0)
    this.ensureAudio()
    this.playing = true
    this.lastTick = 0
    this.playVideo(this.active)
    if (this.mode === 'program') {
      const loc = locate(this.lay, this.t)
      if (loc?.next) this.playVideo(1 - this.active)
    }
    this.syncExtracts()
    cancelAnimationFrame(this.raf)
    this.raf = requestAnimationFrame(this.tick)
    this.emit(true)
  }

  pause() {
    this.playing = false
    cancelAnimationFrame(this.raf)
    for (const v of this.videos) v?.pause()
    this.syncExtracts()
    this.emit(true)
  }

  playVideo(d) {
    this.setPace(d)
    if (!this.plays(d)) return
    const p = this.videos[d].play()
    if (p && p.catch) p.catch(() => {})
  }

  tick = (now) => {
    if (!this.playing) return
    const items = this.lay.items
    // One with nothing to play still takes its time.
    const passed = this.lastTick ? (now - this.lastTick) / 1000 : 0
    this.lastTick = now
    for (let d = 0; d < 2; d += 1) if (!this.plays(d) && this.pending[d] !== null) this.pending[d] += this.running(d) ? passed * this.pace(d) : 0
    if (this.linear()) {
      const v = this.videos[this.active]
      this.t = this.at(this.active)
      const end = this.length()
      if (this.loopRange && this.t >= this.loopRange.end - 0.01) this.seek(this.loopRange.start)
      else if (v.ended || this.t >= end - EPS) {
        this.t = end
        this.pause()
        return
      }
    } else {
      const d = this.active
      const o = 1 - d
      const item = items[this.deckItem[d]]
      if (!item) {
        this.pause()
        return
      }
      let t = item.progStart + (this.at(d) - item.in) / speedOf(item)
      if (this.loopRange && t >= this.loopRange.end - 0.01) {
        this.seek(this.loopRange.start)
        this.raf = requestAnimationFrame(this.tick)
        return
      }
      const next = items[item.i + 1]
      if (next && item.outOf && item.outOf.type !== 'cut' && t >= next.progStart - EPS) {
        // Into the transition: start the next segment under this one.
        if (this.deckItem[o] !== next.i) this.load(o, next, t)
        if (this.videos[o].paused) this.playVideo(o)
      }
      if (t >= item.progStart + item.dur - EPS || this.videos[d].ended) {
        if (!next) {
          this.t = this.lay.total
          this.pause()
          this.emit(true)
          return
        }
        if (this.deckItem[o] !== next.i) this.load(o, next, t)
        if (this.videos[o].paused) this.playVideo(o)
        this.videos[d].pause()
        this.active = o
        // Load the segment after next into the element just let go.
        this.load(d, items[next.i + 1])
        t = Math.max(t, next.progStart)
      }
      this.t = clamp(t, 0, this.lay.total)
      const loc = locate(this.lay, this.t)
      this.paint(loc)
      this.updateAudio(loc)
    }
    this.syncExtracts()
    this.emit()
    this.raf = requestAnimationFrame(this.tick)
  }

  /** Whether element d is playing its segment now: the current one, or the one a
   * transition is bringing in. */
  running(d) {
    if (d === this.active) return true
    return this.mode === 'program' && Boolean(locate(this.lay, this.t)?.next)
  }

  // ── Picture ─────────────────────────────────────────────────────────────────

  repaint() {
    this.paint(this.mode === 'program' ? locate(this.lay, this.t) : null)
  }

  /** The shape of what element d shows, as width over height. */
  ratio(d) {
    return this.sources[this.deckKey[d]]?.ratio || 16 / 9
  }

  /** How element d's picture sits in the frame: whole, filling it, or over a blur. */
  fit(d) {
    if (!this.frame || this.linear() || sameShape(this.ratio(d), this.frame.ratio)) return 'whole'
    return this.frame.mode
  }

  place(d) {
    const v = this.videos[d]
    const fit = this.fit(d)
    v.style.objectFit = fit === 'fill' ? 'cover' : 'contain'
    v.style.background = fit === 'fit' ? 'transparent' : ''
    if (fit === 'fill') {
      const win = cropWindow(this.ratio(d), this.frame.ratio, this.lay.items[this.deckItem[d]]?.focus)
      const share = win.size < 1 ? ((win.x + win.y) / (1 - win.size)) * 100 : 50
      v.style.objectPosition = win.across ? `${share.toFixed(2)}% 50%` : `50% ${share.toFixed(2)}%`
    } else v.style.objectPosition = ''
    this.drawBack(d)
  }

  drawBack(d) {
    const canvas = this.videos[d]?.previousElementSibling
    if (!canvas) return
    const on = this.fit(d) === 'fit'
    canvas.style.display = on ? '' : 'none'
    if (on) this.drawCover(canvas, d, 96, Math.max(2, Math.round(96 / this.frame.ratio)))
  }

  drawCover(canvas, d, width, height) {
    const v = this.videos[d]
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width
      canvas.height = height
    }
    if (!v.videoWidth || v.readyState < 2) return
    const win = cropWindow(v.videoWidth / v.videoHeight, width / height)
    canvas.getContext('2d').drawImage(v, win.x * v.videoWidth, win.y * v.videoHeight, win.w * v.videoWidth, win.h * v.videoHeight, 0, 0, width, height)
  }

  /** The picture on screen as the edit frames it, on a canvas of its own; null when there
   * is none. */
  capture(width, height) {
    const d = this.active
    const v = this.videos[d]
    if (!v?.videoWidth || v.readyState < 2) return null
    const canvas = document.createElement('canvas')
    const fit = this.fit(d)
    if (fit === 'whole') {
      canvas.width = v.videoWidth
      canvas.height = v.videoHeight
      canvas.getContext('2d').drawImage(v, 0, 0)
      return canvas
    }
    canvas.width = width
    canvas.height = height
    const ctx = canvas.getContext('2d')
    if (fit === 'fill') {
      const win = cropWindow(this.ratio(d), width / height, this.lay.items[this.deckItem[d]]?.focus)
      ctx.drawImage(v, win.x * v.videoWidth, win.y * v.videoHeight, win.w * v.videoWidth, win.h * v.videoHeight, 0, 0, width, height)
      return canvas
    }
    const back = document.createElement('canvas')
    this.drawCover(back, d, 96, Math.max(2, Math.round((96 * height) / width)))
    ctx.filter = `blur(${Math.round(width / 40)}px) brightness(.7)`
    ctx.drawImage(back, -width * 0.05, -height * 0.05, width * 1.1, height * 1.1)
    ctx.filter = 'none'
    const scale = Math.min(width / v.videoWidth, height / v.videoHeight)
    const w = v.videoWidth * scale
    const h = v.videoHeight * scale
    ctx.drawImage(v, (width - w) / 2, (height - h) / 2, w, h)
    return canvas
  }

  paint(loc) {
    const [v0, v1] = this.videos
    if (!v0 || !v1) return
    this.place(0)
    this.place(1)
    const a = this.videos[this.active].parentElement
    const b = this.videos[1 - this.active].parentElement
    Object.assign(a.style, CLEAR, { zIndex: '2' })
    Object.assign(b.style, CLEAR, { visibility: 'hidden' })
    if (this.wash) Object.assign(this.wash.style, { opacity: '0' })
    if (!loc || !loc.next) return
    const [sa, sb, wash] = transitionStyles(loc.item.outOf.type, loc.progress)
    const css = (s) => ({
      ...CLEAR,
      ...Object.fromEntries(Object.entries(s).map(([k, v]) => [k, String(v)])),
      webkitMaskImage: s.maskImage || '',
    })
    Object.assign(a.style, css(sa))
    Object.assign(b.style, css(sb))
    if (wash && this.wash) Object.assign(this.wash.style, { background: wash.background, opacity: String(wash.opacity) })
  }

  // ── Sound ───────────────────────────────────────────────────────────────────

  setAudio({ tracks, view, solo, extractUrl }) {
    this.tracks = tracks || []
    this.audioView = view
    this.solo = solo ?? null
    this.extractUrl = extractUrl
    this.updateAudio(this.mode === 'program' ? locate(this.lay, this.t) : null)
    this.syncExtracts()
  }

  setVolume(volume, muted) {
    this.volume = volume
    this.muted = muted
    if (this.graph) {
      this.ramp(this.graph.master.gain, muted ? 0 : volume)
      if (this.direct) this.updateAudio(this.mode === 'program' ? locate(this.lay, this.t) : null)
    } else for (const v of this.videos) if (v) v.volume = volume
  }

  defaultIndex() {
    return Math.max(0, this.tracks.findIndex((t) => t.default))
  }

  /** {track index: linear gain} of the tracks heard. */
  audibleGains() {
    const view = this.audioView
    const gains = {}
    if (!this.tracks.length) return gains
    if (!view) {
      gains[this.defaultIndex()] = 1
      return gains
    }
    if (view.mode === 'one') {
      gains[view.one] = 1
      return gains
    }
    for (const t of view.tracks) {
      if (!t.on) continue
      if (this.solo !== null && t.index !== this.solo) continue
      gains[t.index] = dbToGain(t.db)
    }
    return gains
  }

  /** Whether the tracks heard need the extracts: anything but the original's own track.
   * The rendered file has its own sound. */
  usesExtracts(gains = this.audibleGains()) {
    if (this.tracks.length < 2 || this.mode === 'rendered') return false
    const heard = Object.keys(gains).map(Number)
    return !(heard.length === 1 && heard[0] === this.defaultIndex())
  }

  ensureAudio() {
    if (this.ctx || !this.videos[0]) return
    const Ctx = window.AudioContext || window.webkitAudioContext
    if (!Ctx) {
      for (const v of this.videos) v.muted = this.muted
      return
    }
    try {
      const ctx = new Ctx()
      const master = ctx.createGain()
      master.gain.value = this.muted ? 0 : this.volume
      master.connect(ctx.destination)
      const mixAnalyser = ctx.createAnalyser()
      mixAnalyser.fftSize = 1024
      const mix = ctx.createGain()
      mix.connect(master)
      mix.connect(mixAnalyser)
      const trackAnalysers = this.tracks.map(() => {
        const a = ctx.createAnalyser()
        a.fftSize = 1024
        return a
      })
      const decks = this.videos.map((v) => {
        const deckGain = ctx.createGain()
        deckGain.connect(mix)
        if (this.direct) {
          // Its sound goes straight out; updateAudio sets its volume. The extracts, from
          // this server, still mix in the graph.
          v.muted = false
          return { deckGain, ownGain: null, trackGains: [] }
        }
        const own = ctx.createMediaElementSource(v)
        const ownGain = ctx.createGain()
        own.connect(ownGain)
        ownGain.connect(deckGain)
        const di = this.defaultIndex()
        if (trackAnalysers[di]) ownGain.connect(trackAnalysers[di])
        v.muted = false
        v.volume = 1
        return { deckGain, ownGain, trackGains: [] }
      })
      this.ctx = ctx
      this.graph = { master, mix, mixAnalyser, trackAnalysers, decks, extracts: [[], []] }
      this.updateAudio(this.mode === 'program' ? locate(this.lay, this.t) : null)
    } catch (err) {
      console.error('The preview could not set up its sound', err)
      for (const v of this.videos) v.muted = this.muted
    }
  }

  ensureExtracts() {
    const g = this.graph
    if (!g || g.extracts[0].length || !this.extractUrl) return
    g.extracts = this.videos.map((_, d) =>
      this.tracks.map((t) => {
        const el = new Audio(this.extractUrl(t.index))
        el.preload = 'auto'
        const src = this.ctx.createMediaElementSource(el)
        const gain = this.ctx.createGain()
        gain.gain.value = 0
        src.connect(gain)
        gain.connect(g.decks[d].deckGain)
        if (g.trackAnalysers[t.index]) gain.connect(g.trackAnalysers[t.index])
        g.decks[d].trackGains[t.index] = gain
        return el
      }),
    )
  }

  ramp(param, value) {
    param.setTargetAtTime(value, this.ctx.currentTime, SMOOTH)
  }

  updateAudio(loc) {
    const g = this.graph
    if (!g) return
    const gains = this.audibleGains()
    const extracts = this.usesExtracts(gains)
    if (extracts) this.ensureExtracts()
    const di = this.defaultIndex()
    const segOn = (i) => this.lay.items[i]?.audio !== false
    for (let d = 0; d < 2; d += 1) {
      let deck = 0
      if (this.linear()) deck = d === this.active ? 1 : 0
      else if (d === this.active) {
        const i = this.deckItem[d]
        const crossfade = loc?.next ? (loc.item.outOf.audio !== false ? 1 - loc.progress : 0) : 1
        deck = segOn(i) ? crossfade : 0
      } else if (loc?.next) {
        deck = segOn(loc.next.i) ? (loc.item.outOf.audio !== false ? loc.progress : 1) : 0
      }
      this.ramp(g.decks[d].deckGain.gain, deck)
      const foreign = this.foreign(d)
      const own = this.mode === 'rendered' || foreign ? 1 : extracts ? 0 : (gains[di] ?? (this.tracks.length ? 0 : 1))
      if (this.direct) {
        const v = this.videos[d]
        if (v) v.volume = Math.min(1, Math.max(0, (this.muted ? 0 : this.volume) * deck * own))
      } else this.ramp(g.decks[d].ownGain.gain, own)
      g.decks[d].trackGains.forEach((tg, index) => tg && this.ramp(tg.gain, extracts && !foreign ? gains[index] ?? 0 : 0))
    }
  }

  /** Whether element d plays another video, which the tracks and levels aren't about. */
  foreign(d) {
    return Boolean(this.deckKey[d]) && this.deckKey[d] !== 'rendered'
  }

  /** Keep each track extract heard where its element's picture is. */
  syncExtracts() {
    const g = this.graph
    if (!g || !g.extracts[0].length) return
    const gains = this.audibleGains()
    const extracts = this.usesExtracts(gains)
    for (let d = 0; d < 2; d += 1) {
      const v = this.videos[d]
      const running = !v.paused && this.playing
      g.extracts[d].forEach((el, index) => {
        const wanted = extracts && running && !this.foreign(d) && gains[index] !== undefined
        if (!wanted) {
          if (!el.paused) el.pause()
          return
        }
        el.playbackRate = this.pace(d)
        if (Math.abs(el.currentTime - v.currentTime) > 0.15) el.currentTime = v.currentTime
        if (el.paused) el.play().catch(() => {})
      })
    }
  }

  /** The sound's peak level in dBFS, per track and of the mix, as it plays now; held
   * at its highest for the meters. */
  levels() {
    const g = this.graph
    if (!g) return null
    const buf = new Float32Array(1024)
    const read = (analyser) => {
      analyser.getFloatTimeDomainData(buf)
      let peak = 0
      for (let i = 0; i < buf.length; i += 1) peak = Math.max(peak, Math.abs(buf[i]))
      return peak > 0 ? 20 * Math.log10(peak) : -Infinity
    }
    const tracks = g.trackAnalysers.map(read)
    const mix = read(g.mixAnalyser)
    if (this.playing && Number.isFinite(mix)) this.peaks.mix = Math.max(this.peaks.mix ?? -Infinity, mix)
    return { tracks, mix, peak: this.peaks.mix ?? null }
  }

  resetPeak() {
    this.peaks = {}
  }
}
