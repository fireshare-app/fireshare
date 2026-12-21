import React from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import '../components/editor/editor.css'
import Icon, { P } from '../components/editor/icons'
import Viewer from '../components/editor/Viewer'
import Timeline from '../components/editor/Timeline'
import { SegmentPanel, TransitionPanel } from '../components/editor/CutPanels'
import AudioPanel from '../components/editor/AudioPanel'
import ColorPanel from '../components/editor/ColorPanel'
import DetailsPanel from '../components/editor/DetailsPanel'
import AccessPanel from '../components/editor/AccessPanel'
import { DonePanel, FailedPanel, RenderingPanel } from '../components/editor/RenderPanels'
import RenderConfirm from '../components/editor/RenderConfirm'
import PreviewEngine from '../components/editor/previewEngine'
import { useFilmstrip, usePeaks } from '../components/editor/media'
import { codecName, fmtElapsed } from '../components/editor/ui'
import {
  MAX_SEGMENTS,
  MIN_SEGMENT,
  assignColors,
  audioForServer,
  audioView,
  canonical,
  countChanges,
  fitTransitions,
  fmt,
  fmtAbout,
  fmtShort,
  historyReducer,
  insertSegment,
  isActive,
  segmentName,
  jobProgress,
  layout,
  locate,
  moveSegment,
  removeSegment,
  splitAt,
} from '../components/editor/editModel'
import { audioText, confirmItems, detailChanges, estimate, isWhole, previewOptions, renderedUrl } from '../components/editor/editorText'
import DeleteVideoModal from '../components/modal/DeleteVideoModal'
import { useUploaderCandidates } from '../components/user/UploaderPicker'
import { announceRender, notifyWhenDone, refreshRenders } from '../components/renders/rendersStore'
import { EditorService, GameService, TagService, VideoService } from '../services'
import Api from '../services/Api'
import { copyToClipboard, getPosterUrl, getSavedVolume, getUrl, saveVolume } from '../common/utils'

const TOOLS = [
  ['cut', 'Cut', P.cut],
  ['audio', 'Audio', P.audio],
  ['color', 'Color', P.color],
  ['details', 'Details', P.info],
  ['access', 'Access', P.lock],
]

const KEYS = [
  ['Play or pause', 'Space'],
  ['Back 5 s, stop, play faster', 'J K L'],
  ['Step one frame', ', .'],
  ['Mark in, mark out', 'I O'],
  ['Add a segment from in to out', '⏎'],
  ['Split at the playhead', 'S'],
  ['Blade, select', 'B V'],
  ['Delete the selection', '⌫'],
  ['Move a segment earlier, later', '⌥← ⌥→'],
  ['Previous, next segment', '↑ ↓'],
  ['Undo, redo', '⌘Z ⇧⌘Z'],
  ['Save and render', '⌘S'],
]

const PREVIEW_KEY = 'editorPreview'
const NOTIFY_PREF = 'editorNotify'
const draftKey = (id) => `editorDraft:${id}`
const DONE_FRESH_MS = 15 * 60 * 1000

const store = {
  get(key, fallback = null) {
    try {
      const raw = localStorage.getItem(key)
      return raw === null ? fallback : JSON.parse(raw)
    } catch {
      return fallback
    }
  },
  set(key, value) {
    try {
      if (value === null) localStorage.removeItem(key)
      else localStorage.setItem(key, JSON.stringify(value))
    } catch {
      // Storage full or refused: the draft only lives in memory then.
    }
  },
}

const pad = (n) => String(n).padStart(2, '0')

const detailsFrom = (video, game, tags) => {
  let date = ''
  let time = ''
  if (video.recorded_at) {
    const d = new Date(video.recorded_at)
    date = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
    time = `${pad(d.getHours())}:${pad(d.getMinutes())}`
  }
  return {
    title: video.info?.title || '',
    description: video.info?.description || '',
    private: Boolean(video.info?.private),
    date,
    time,
    uploader: video.uploader?.username ?? null,
    tags: tags || [],
    game: game || null,
  }
}

/** The edit as the editor holds it: its audio as the panel shows it. */
const toView = (edit, tracks) => ({ ...edit, audio: audioView(edit.audio, tracks) })
const forServer = (edit, tracks) => ({ ...edit, audio: audioForServer(edit.audio, tracks) })
const wholeEdit = (duration, tracks) =>
  toView({ segments: [{ id: 'a', name: '', in: 0, out: Math.round(duration * 1000) / 1000, audio: true }], transitions: [], audio: null }, tracks)

const editingTarget = (el) => el && (el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName))

const Editor = ({ authenticated, isAdmin }) => {
  const { id } = useParams()
  const navigate = useNavigate()
  const engine = React.useMemo(() => new PreviewEngine(), [])
  React.useEffect(() => () => engine.destroy(), [engine])

  // ── What the server has ──
  const [state, setState] = React.useState(null)
  const [video, setVideo] = React.useState(null)
  const [loadError, setLoadError] = React.useState(null)
  const [caps, setCaps] = React.useState(null)
  const [allTags, setAllTags] = React.useState([])
  const [saved, setSaved] = React.useState(null)
  const [savedTonemap, setSavedTonemap] = React.useState(null)
  const [savedDetails, setSavedDetails] = React.useState(null)
  const [posterKey, setPosterKey] = React.useState(() => Date.now())
  const uploaderCandidates = useUploaderCandidates(Boolean(isAdmin))

  // ── What the editor changes ──
  const [hist, dispatch] = React.useReducer(historyReducer, { past: [], present: null, future: [], lastKey: null, lastAt: 0 })
  const edit = hist.present
  const [tonemap, setTonemap] = React.useState(null)
  const [details, setDetails] = React.useState(null)
  const [thumbnail, setThumbnail] = React.useState(null)

  // ── The editor itself ──
  const [tool, setTool] = React.useState('cut')
  const [selection, setSelection] = React.useState(null)
  const [view, setView] = React.useState('program')
  const [marks, setMarks] = React.useState({ in: null, out: null })
  const [snap, setSnap] = React.useState(true)
  const [blade, setBlade] = React.useState(false)
  const [zoom, setZoom] = React.useState(1)
  const [loop, setLoop] = React.useState(false)
  const [solo, setSolo] = React.useState(null)
  const [compare, setCompare] = React.useState('split')
  const [preview, setPreview] = React.useState(() => store.get(PREVIEW_KEY, null))
  const [volume, setVolume] = React.useState(getSavedVolume)
  const [muted, setMuted] = React.useState(false)
  const [keysOpen, setKeysOpen] = React.useState(false)
  const [discardOpen, setDiscardOpen] = React.useState(false)
  const [confirm, setConfirm] = React.useState(null)
  const [revertOpen, setRevertOpen] = React.useState(false)
  const [deleteOpen, setDeleteOpen] = React.useState(false)
  const [notify, setNotify] = React.useState(() => store.get(NOTIFY_PREF, true))
  const [busy, setBusy] = React.useState(false)
  const [toast, setToast] = React.useState(null)
  const [revealedPassword, setRevealedPassword] = React.useState(null)

  // ── The render ──
  const [job, setJob] = React.useState(null)
  const [showJob, setShowJob] = React.useState(true)

  const say = React.useCallback((text, extra = {}) => setToast({ text, key: Date.now(), ...extra }), [])
  React.useEffect(() => {
    if (!toast) return undefined
    const t = setTimeout(() => setToast(null), toast.bad ? 7000 : 4500)
    return () => clearTimeout(t)
  }, [toast])

  const tracks = React.useMemo(() => state?.audio_tracks || [], [state])
  const source = state?.source

  // ── Loading ──
  const load = React.useCallback(async () => {
    const [st, det] = await Promise.all([EditorService.getState(id), VideoService.getDetails(id)])
    const [game, tags, all] = await Promise.all([
      GameService.getVideoGame(id)
        .then((r) => r.data || null)
        .catch(() => null),
      TagService.getVideoTags(id)
        .then((r) => r.data || [])
        .catch(() => []),
      TagService.getTags()
        .then((r) => r.data || [])
        .catch(() => []),
    ])
    return { st: st.data, det: det.data, game, tags, all }
  }, [id])

  React.useEffect(() => {
    let cancelled = false
    load()
      .then(({ st, det, game, tags, all }) => {
        if (cancelled) return
        const trk = st.audio_tracks || []
        const savedEdit = toView(st.edit, trk)
        const savedOp = st.source.is_hdr ? det.info?.tonemap || null : null
        const d = detailsFrom(det, game, tags)
        setState(st)
        setVideo(det)
        setAllTags(all)
        setSaved(savedEdit)
        setSavedTonemap(savedOp)
        setSavedDetails(d)
        setDetails(d)
        let present = savedEdit
        let op = savedOp
        let latest = st.render
        // A render still going: show the edit it renders.
        if (latest && isActive(latest)) present = latest.edit ? toView(latest.edit, trk) : wholeEdit(st.source.duration, trk)
        else {
          // A draft from before, made from the edit the video still has.
          const draft = store.get(draftKey(id))
          if (draft && draft.base === canonical(savedEdit, trk) && draft.tonemap !== undefined) {
            present = toView(draft.edit, trk)
            op = st.source.is_hdr ? draft.tonemap : null
            if (draft.details) setDetails({ ...d, ...draft.details })
            say('Your unsaved changes from last time are back.')
          } else if (draft) store.set(draftKey(id), null)
          // A finished render from a while ago has nothing more to say here.
          if (latest?.status === 'done' && Date.now() - new Date(latest.finished_at).getTime() > DONE_FRESH_MS) {
            EditorService.dismissRender(latest.id).catch(() => {})
            latest = null
          } else if (latest?.status === 'cancelled' && !latest.error?.startsWith('Stopped after')) {
            EditorService.dismissRender(latest.id).catch(() => {})
            latest = null
          } else if (latest?.status === 'failed' && latest.edit) present = toView(latest.edit, trk)
        }
        dispatch({ type: 'reset', edit: present })
        setTonemap(op)
        setJob(latest)
        if (latest?.status === 'done') setView('rendered')
        setSelection({ kind: 'seg', id: present.segments[0].id })
        engine.setDuration(st.source.duration, st.source.fps)
        if (st.source.is_hdr)
          VideoService.getTonemapCapabilities()
            .then((r) => !cancelled && setCaps(r.data))
            .catch(() => {})
      })
      .catch((err) => {
        if (cancelled) return
        const status = err.response?.status
        setLoadError(status === 404 || status === 403 ? "This video doesn't exist, or you can't edit it." : 'The editor could not load this video.')
      })
    return () => {
      cancelled = true
    }
  }, [id, load, engine, say])

  React.useEffect(() => {
    if (video) document.title = `Edit · ${video.info?.title || 'Untitled'}`
  }, [video])

  // ── Derived ──
  const lay = React.useMemo(() => (edit ? layout(edit) : { items: [], total: 0, rawTotal: 0 }), [edit])
  const colorsRef = React.useRef({})
  const colors = React.useMemo(() => {
    if (!edit) return {}
    colorsRef.current = assignColors(edit.segments, colorsRef.current)
    return colorsRef.current
  }, [edit])
  const cells = useFilmstrip(id)
  const peaks = usePeaks(id, tracks.length)

  const phase = !job
    ? 'editing'
    : isActive(job)
      ? 'rendering'
      : job.status === 'done'
        ? 'done'
        : job.status === 'failed' || (job.status === 'cancelled' && job.error?.startsWith('Stopped after'))
          ? 'failed'
          : 'editing'
  const editing = phase === 'editing'
  const showingJob = !editing && showJob

  const options = React.useMemo(() => (video ? previewOptions(id, video) : []), [id, video])
  const previewKey = options.some((o) => o.key === preview) ? preview : options[0]?.key
  const previewOption = options.find((o) => o.key === previewKey)
  const viewerMode = phase === 'done' && view === 'rendered' ? 'rendered' : view === 'rendered' ? 'program' : view

  const editChanges = edit && saved ? countChanges(saved, edit, tracks) : 0
  const tonemapChanged = Boolean(source?.is_hdr) && tonemap !== savedTonemap
  const detailList = detailChanges(savedDetails, details, thumbnail)
  const changes = editChanges + (tonemapChanged ? 1 : 0) + detailList.length
  const mediaChanged = Boolean(edit && saved) && (canonical(edit, tracks) !== canonical(saved, tracks) || tonemapChanged)

  // ── The preview engine ──
  React.useEffect(() => {
    engine.setEdit(lay)
  }, [engine, lay])
  React.useEffect(() => {
    if (!state) return
    engine.setAudio({
      tracks,
      view: edit?.audio,
      solo,
      extractUrl: (n) => `${getUrl()}/api/video/audio?id=${id}&track=${n}`,
      direct: Boolean(state.source.remote),
    })
  }, [engine, state, tracks, edit?.audio, solo, id])
  React.useEffect(() => {
    engine.setVolume(volume, muted)
  }, [engine, volume, muted])
  React.useEffect(() => {
    if (!video) return
    if (viewerMode === 'rendered') {
      engine.setRenderedLength(job?.summary?.after?.duration || lay.total)
      engine.setSource(renderedUrl(id, video))
    } else if (previewOption) engine.setSource(previewOption.url)
  }, [engine, video, viewerMode, previewOption, id, job, lay.total])
  React.useEffect(() => {
    const snap = engine.snapshot()
    let at = 0
    if (viewerMode === 'source') at = snap.source ?? 0
    else if (snap.mode === 'source') {
      const hit = lay.items.find((it) => snap.t >= it.in && snap.t < it.out)
      at = hit ? hit.progStart + (snap.t - hit.in) : 0
    } else at = snap.t
    engine.setMode(viewerMode, at)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [engine, viewerMode])

  const selected = selection?.kind === 'seg' ? lay.items.find((it) => it.id === selection.id) : null
  React.useEffect(() => {
    if (!loop) return engine.setLoop(null)
    if (viewerMode === 'source' && marks.in !== null && marks.out !== null && marks.out > marks.in) engine.setLoop({ start: marks.in, end: marks.out })
    else if (selected) engine.setLoop(viewerMode === 'source' ? { start: selected.in, end: selected.out } : { start: selected.progStart, end: selected.progStart + selected.dur })
    else engine.setLoop(null)
    return undefined
  }, [engine, loop, viewerMode, marks, selected])

  // Keep the selection on something that exists.
  React.useEffect(() => {
    if (!edit) return
    if (selection?.kind === 'seg' && !edit.segments.some((s) => s.id === selection.id)) setSelection({ kind: 'seg', id: edit.segments[0].id })
    if (selection?.kind === 'tr' && selection.index >= edit.transitions.length)
      setSelection(edit.transitions.length ? { kind: 'tr', index: edit.transitions.length - 1 } : { kind: 'seg', id: edit.segments[0].id })
  }, [edit, selection])

  // ── The draft, kept so that closing the page loses nothing ──
  React.useEffect(() => {
    if (!saved || !edit || phase === 'rendering') return undefined
    const t = setTimeout(() => {
      const mediaDirty = editChanges > 0 || tonemapChanged
      const detailsDirty = detailChanges(savedDetails, details, null).length > 0
      if (!mediaDirty && !detailsDirty) store.set(draftKey(id), null)
      else
        store.set(draftKey(id), {
          base: canonical(saved, tracks),
          edit: forServer(edit, tracks),
          tonemap,
          details: detailsDirty ? { ...details } : null,
          at: Date.now(),
        })
    }, 400)
    return () => clearTimeout(t)
  }, [id, saved, edit, tonemap, details, savedDetails, editChanges, tonemapChanged, tracks, phase])

  // ── Following the render ──
  const reloadAfterRender = React.useCallback(
    async (finishedJob) => {
      try {
        const { st, det, game, tags } = await load()
        const trk = st.audio_tracks || []
        const savedEdit = toView(st.edit, trk)
        setState(st)
        setVideo(det)
        setSaved(savedEdit)
        const op = st.source.is_hdr ? det.info?.tonemap || null : null
        setSavedTonemap(op)
        setTonemap(op)
        const d = detailsFrom(det, game, tags)
        setSavedDetails(d)
        setDetails((cur) => cur || d)
        setPosterKey(Date.now())
        // A revert keeps the segments as a draft, to render again; an edit is now the
        // saved one.
        if (finishedJob.edit) dispatch({ type: 'reset', edit: savedEdit })
        setView('rendered')
      } catch {
        say('The edit is live, but the editor could not reload it. Refresh the page.', { bad: true })
      }
    },
    [load, say],
  )

  const jobId = job?.id
  const jobActive = isActive(job)
  React.useEffect(() => {
    if (!jobId || !jobActive) return undefined
    let stopped = false
    let timer = null
    const poll = async () => {
      try {
        const next = (await EditorService.getRender(jobId)).data.render
        if (stopped) return
        setJob(next)
        if (!isActive(next)) {
          refreshRenders()
          if (next.status === 'done') {
            store.set(draftKey(id), null)
            reloadAfterRender(next)
            setShowJob(true)
          } else if (next.status === 'cancelled' && !next.error?.startsWith('Stopped after')) {
            EditorService.dismissRender(next.id).catch(() => {})
            setJob(null)
            say(next.error === 'Replaced by a newer render' ? 'A newer render replaced this one.' : 'Render cancelled. Nothing changed.')
          } else setShowJob(true)
          return
        }
      } catch {
        // A blip: the next poll tries again.
      }
      if (!stopped) timer = setTimeout(poll, 1000)
    }
    timer = setTimeout(poll, 1000)
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [jobId, jobActive, id, reloadAfterRender, say])

  /** Back to editing from a finished or failed render. */
  const leaveJob = React.useCallback(() => {
    if (job && !isActive(job)) {
      EditorService.dismissRender(job.id)
        .then(() => refreshRenders())
        .catch(() => {})
      setJob(null)
    }
    setShowJob(true)
    setView((v) => (v === 'rendered' ? 'program' : v))
  }, [job])

  // ── Changing the edit ──
  const change = React.useCallback((next, key) => dispatch({ type: 'set', edit: next, key }), [])

  const patchSegment = (segId, patch, key) =>
    change((e) => fitTransitions({ ...e, segments: e.segments.map((s) => (s.id === segId ? { ...s, ...patch } : s)) }), key)

  const trim = (segId, side, t) => {
    const seg = edit.segments.find((s) => s.id === segId)
    if (!seg) return
    const d = source.duration
    const v = Math.round((side === 'in' ? Math.min(Math.max(t, 0), seg.out - MIN_SEGMENT) : Math.max(Math.min(t, d), seg.in + MIN_SEGMENT)) * 1000) / 1000
    if (v === seg[side]) return
    patchSegment(segId, { [side]: v }, `trim-${segId}-${side}`)
  }

  const frame = 1 / (source?.fps || 30)

  const split = (segId, t) => {
    const next = splitAt(edit, segId, t)
    if (!next) {
      if (edit.segments.length >= MAX_SEGMENTS) say(`An edit can have at most ${MAX_SEGMENTS} segments.`, { bad: true })
      else say(`Each part must be at least ${MIN_SEGMENT} s long.`, { bad: true })
      return
    }
    change(next)
    const i = next.segments.findIndex((s) => s.id === segId)
    setSelection({ kind: 'seg', id: next.segments[i + 1].id })
  }

  /** Split the selected segment, or the one under the playhead, at the playhead. */
  const splitAtPlayhead = () => {
    const snapNow = engine.snapshot()
    const t = snapNow.source
    const target =
      (selected && t > selected.in && t < selected.out && selected) ||
      (snapNow.itemId && lay.items.find((it) => it.id === snapNow.itemId)) ||
      lay.items.find((it) => t > it.in && t < it.out)
    if (target) split(target.id, t)
  }

  const remove = (segId) => {
    const next = removeSegment(edit, segId)
    if (next) change(next)
  }

  const move = (from, to) => {
    const next = moveSegment(edit, from, to)
    if (next) change(next)
  }

  const duplicate = () => {
    if (!selected) return
    const res = insertSegment(edit, selected.in, selected.out, selected.i)
    if (!res) return
    const named = { ...res.edit, segments: res.edit.segments.map((s) => (s.id === res.id ? { ...s, name: selected.name ? `${selected.name} (copy)` : '', audio: selected.audio } : s)) }
    change(named)
    setSelection({ kind: 'seg', id: res.id })
  }

  const canAdd = editing && marks.in !== null && marks.out !== null && marks.out - marks.in >= MIN_SEGMENT && edit?.segments.length < MAX_SEGMENTS
  const addFromMarks = () => {
    if (!editing) return
    if (marks.in === null || marks.out === null) {
      say('Mark an in and an out point on the source first (I and O).', { bad: true })
      return
    }
    if (marks.out - marks.in < MIN_SEGMENT) {
      say(`A segment must be at least ${MIN_SEGMENT} s long.`, { bad: true })
      return
    }
    if (edit.segments.length >= MAX_SEGMENTS) {
      say(`An edit can have at most ${MAX_SEGMENTS} segments.`, { bad: true })
      return
    }
    const res = insertSegment(edit, marks.in, marks.out, selected ? selected.i : null)
    if (!res) return
    const num = res.edit.segments.findIndex((s) => s.id === res.id) + 1
    change(res.edit)
    setSelection({ kind: 'seg', id: res.id })
    setMarks({ in: null, out: null })
    say(
      num === res.edit.segments.length
        ? `Added segment ${num} at the end of the edit.`
        : `Added segment ${num}, after ${segmentName(edit.segments[num - 2], num - 1)}.`,
    )
  }

  const markIn = () => {
    const t = engine.snapshot().source
    setMarks((m) => ({ in: t, out: m.out !== null && m.out > t ? m.out : null }))
  }
  const markOut = () => {
    const t = engine.snapshot().source
    setMarks((m) => ({ in: m.in !== null && m.in < t ? m.in : null, out: t }))
  }

  const setTransition = (index, patch, key) =>
    change((e) => fitTransitions({ ...e, transitions: e.transitions.map((t, i) => (i === index ? { ...t, ...patch } : t)) }), key)

  const applyToAll = (index) => {
    const t = edit.transitions[index]
    change(fitTransitions({ ...edit, transitions: edit.transitions.map(() => ({ ...t })) }))
    say(`Every transition is now ${t.type === 'cut' ? 'a cut' : `${t.type === 'fade' ? 'a crossfade' : 'this one'}`}.`)
  }

  const setAudio = (audio, key) => change((e) => ({ ...e, audio }), key)

  const seekProgram = (t) => {
    if (viewerMode !== 'program') setView('program')
    engine.seek(t)
  }
  const seekSource = (t) => {
    if (viewerMode === 'source') return engine.seek(t)
    const hit = lay.items.find((it) => t >= it.in && t < it.out)
    if (hit && viewerMode === 'program') return engine.seek(hit.progStart + (t - hit.in))
    setView('source')
    // The mode changes on the next render; seek after it.
    requestAnimationFrame(() => engine.seek(t))
    return undefined
  }

  const jumpSegment = (dir) => {
    const snapNow = engine.snapshot()
    if (viewerMode !== 'program') setView('program')
    const loc = locate(lay, snapNow.mode === 'program' ? snapNow.t : 0)
    const i = loc ? loc.item.i : 0
    const atStart = loc && loc.offset < 0.3
    const target = dir < 0 ? (atStart ? i - 1 : i) : i + 1
    const item = lay.items[Math.min(Math.max(target, 0), lay.items.length - 1)]
    if (!item) return
    setSelection({ kind: 'seg', id: item.id })
    requestAnimationFrame(() => engine.seek(item.progStart))
  }

  const undo = () => dispatch({ type: 'undo' })
  const redo = () => dispatch({ type: 'redo' })

  const discard = () => {
    dispatch({ type: 'set', edit: saved })
    setTonemap(savedTonemap)
    setDetails(savedDetails)
    setThumbnail(null)
    setDiscardOpen(false)
    store.set(draftKey(id), null)
    say('Changes discarded. Undo brings back the edit.')
  }

  const pickTool = (t) => {
    if (phase === 'rendering') {
      say('The tools come back when the render finishes, or if you cancel it.')
      return
    }
    if (!editing) leaveJob()
    setTool(t)
    if (t !== 'cut') setBlade(false)
  }

  // ── Saving ──
  const saveDetails = async () => {
    const d = details
    const s = savedDetails
    const payload = {}
    if (d.title.trim() !== s.title.trim()) payload.title = d.title.trim() || s.title
    if (d.description !== s.description) payload.description = d.description
    if (d.private !== s.private) payload.private = d.private
    if (d.date !== s.date || (d.date && d.time !== s.time)) payload.recorded_at = d.date ? `${d.date}T${d.time || '00:00'}:00` : ''
    if (Object.keys(payload).length) await VideoService.updateDetails(id, payload)

    const key = (t) => t.name.toLowerCase()
    const before = new Set(s.tags.map(key))
    const after = new Set(d.tags.map(key))
    const added = d.tags.filter((t) => !before.has(key(t)))
    const removed = s.tags.filter((t) => !after.has(key(t)))
    const madeTags = []
    for (const t of added) {
      const tag = t.id ? t : (await TagService.findOrCreateTag(t.name)).data
      await TagService.addTagToVideo(id, tag.id)
      madeTags.push(tag)
    }
    for (const t of removed) await TagService.removeTagFromVideo(id, t.id)

    if ((d.game?.id ?? null) !== (s.game?.id ?? null)) {
      if (d.game) await GameService.linkVideoToGame(id, d.game.id)
      else await GameService.unlinkVideoFromGame(id)
    }
    if (d.uploader !== s.uploader) await Api().post('/api/admin/files/bulk-set-uploader', { video_ids: [id], username: d.uploader })
    if (thumbnail?.file) {
      const form = new FormData()
      form.append('file', thumbnail.file)
      await VideoService.uploadCustomPoster(id, form)
    } else if (thumbnail?.clear) await VideoService.deleteCustomPoster(id)
    if (thumbnail) {
      if (thumbnail.preview) URL.revokeObjectURL(thumbnail.preview)
      setThumbnail(null)
      setPosterKey(Date.now())
      setVideo((v) => ({ ...v, has_custom_poster: Boolean(thumbnail.file) }))
    }
    const tags = d.tags.map((t) => (t.id ? t : madeTags.find((m) => key(m) === key(t)) || t))
    const next = { ...d, title: payload.title ?? d.title, tags }
    setSavedDetails(next)
    setDetails(next)
    if (madeTags.length) TagService.getTags().then((r) => setAllTags(r.data || []))
    setVideo((v) => ({ ...v, info: { ...v.info, title: next.title, description: next.description, private: next.private } }))
  }

  const openConfirm = async () => {
    let st = state
    try {
      st = (await EditorService.getState(id)).data
      setState((cur) => ({ ...cur, queue: st.queue, speeds: st.speeds, gpu: st.gpu, encoder_name: st.encoder_name }))
    } catch {
      // The estimate falls back to what the editor opened with.
    }
    setConfirm({ queue: st.queue, speeds: st.speeds, gpu: st.gpu, encoder_name: st.encoder_name, heights: st.heights })
  }

  const save = async () => {
    if (!editing || busy || !changes) return
    if (mediaChanged) return openConfirm()
    setBusy(true)
    try {
      await saveDetails()
      say('Saved.')
    } catch (err) {
      say(err.response?.data?.message || 'Some details could not be saved. Try again.', { bad: true })
    } finally {
      setBusy(false)
    }
    return undefined
  }

  const startRender = async () => {
    setBusy(true)
    if (notify && typeof Notification !== 'undefined' && Notification.permission === 'default') {
      // Asked here, in the click, where browsers allow it.
      Notification.requestPermission().catch(() => {})
    }
    try {
      const detailsSaved = detailList.length > 0
      if (detailsSaved) await saveDetails()
      const body = {
        edit: isWhole(edit, tracks, source.duration) ? null : forServer(edit, tracks),
        encoder: 'auto',
        detailsSaved,
      }
      if (source.is_hdr) body.tonemap = tonemap
      const res = await EditorService.render(id, body)
      const started = res.data.render
      setConfirm(null)
      if (!started) {
        say('Nothing to render: the video already plays this edit.')
        return
      }
      if (notify) notifyWhenDone(started.id)
      setJob(started)
      setShowJob(true)
      setView('program')
      announceRender()
    } catch (err) {
      say(err.response?.data?.message || 'The render could not start. Try again.', { bad: true })
    } finally {
      setBusy(false)
    }
  }

  const retry = async (encoder) => {
    setBusy(true)
    try {
      const res = await EditorService.retryRender(job.id, encoder)
      if (res.data.render) {
        setJob(res.data.render)
        setShowJob(true)
        announceRender()
      } else {
        setJob(null)
        say('Nothing to render: the video already plays this edit.')
      }
    } catch (err) {
      say(err.response?.data?.message || 'The render could not start again.', { bad: true })
    } finally {
      setBusy(false)
    }
  }

  const cancel = async () => {
    setBusy(true)
    try {
      setJob((await EditorService.cancelRender(job.id)).data.render)
    } catch {
      say('The render could not be cancelled.', { bad: true })
    } finally {
      setBusy(false)
    }
  }

  const revert = async () => {
    setRevertOpen(false)
    setBusy(true)
    try {
      const res = await EditorService.revert(id)
      if (!res.data.render) say('This video already plays the whole original.')
      else {
        setJob(res.data.render)
        setShowJob(true)
        setView('program')
        announceRender()
      }
    } catch (err) {
      say(err.response?.data?.message || 'The video could not be reverted.', { bad: true })
    } finally {
      setBusy(false)
    }
  }

  const copy = (text, done = 'Link copied') =>
    copyToClipboard(text).then(
      () => say(done),
      () => say("Couldn't copy. Your browser blocked it.", { bad: true }),
    )

  const thumbnailFromPlayhead = () => {
    const v = engine.videos[engine.active]
    if (!v || !v.videoWidth) return say('Play or seek the video first.', { bad: true })
    const canvas = document.createElement('canvas')
    canvas.width = v.videoWidth
    canvas.height = v.videoHeight
    canvas.getContext('2d').drawImage(v, 0, 0)
    const at = engine.snapshot().source
    canvas.toBlob(
      (blob) => {
        if (!blob) return say('That frame could not be captured.', { bad: true })
        if (thumbnail?.preview) URL.revokeObjectURL(thumbnail.preview)
        setThumbnail({ file: new File([blob], 'frame.webp', { type: 'image/webp' }), preview: URL.createObjectURL(blob), at })
        return undefined
      },
      'image/webp',
      0.92,
    )
    return undefined
  }

  const goBack = () => {
    if (window.history.state?.idx > 0) navigate(-1)
    else navigate(`/watch/${id}`)
  }

  // ── Keyboard ──
  const keyRef = React.useRef(null)
  keyRef.current = (e) => {
    if (confirm || revertOpen || deleteOpen || editingTarget(e.target)) return
    const mod = e.metaKey || e.ctrlKey
    const k = e.key
    if (mod && k.toLowerCase() === 's') {
      e.preventDefault()
      save()
      return
    }
    if (mod && k.toLowerCase() === 'z') {
      e.preventDefault()
      if (!editing) return
      if (e.shiftKey) redo()
      else undo()
      return
    }
    if (mod && k.toLowerCase() === 'y') {
      e.preventDefault()
      if (editing) redo()
      return
    }
    if (mod || (e.altKey && !['ArrowLeft', 'ArrowRight'].includes(k))) return
    const handled = () => e.preventDefault()
    switch (k) {
      case ' ':
        handled()
        engine.toggle()
        return
      case 'k':
      case 'K':
        engine.pause()
        engine.setRate(1)
        return
      case 'l':
      case 'L':
        if (engine.playing) engine.setRate(engine.rate >= 4 ? 4 : engine.rate * 2)
        else {
          engine.setRate(1)
          engine.play()
        }
        return
      case 'j':
      case 'J':
        engine.setRate(1)
        engine.seek(engine.snapshot().t - 5)
        return
      case ',':
        engine.step(-1)
        return
      case '.':
        engine.step(1)
        return
      case 'Escape':
        setKeysOpen(false)
        setDiscardOpen(false)
        setBlade(false)
        return
      case 'ArrowUp':
        handled()
        jumpSegment(-1)
        return
      case 'ArrowDown':
        handled()
        jumpSegment(1)
        return
      default:
    }
    if (!editing) return
    switch (k) {
      case 'i':
      case 'I':
        markIn()
        return
      case 'o':
      case 'O':
        markOut()
        return
      case 'Enter':
        // Return adds the segment even while a segment on the Source lane or a mark button
        // has focus, as clicking them gives them; any other button keeps Return.
        if (e.target.tagName === 'BUTTON' && !e.target.closest('.src .rgn, .e-trans .mk')) return
        handled()
        addFromMarks()
        return
      case 's':
      case 'S':
        splitAtPlayhead()
        return
      case 'b':
      case 'B':
        setTool('cut')
        setBlade(true)
        return
      case 'v':
      case 'V':
        setBlade(false)
        return
      case 'Backspace':
      case 'Delete':
        handled()
        if (selection?.kind === 'seg') remove(selection.id)
        else if (selection?.kind === 'tr') setTransition(selection.index, { type: 'cut', duration: 0 })
        return
      case 'ArrowLeft':
      case 'ArrowRight':
        if (e.altKey && selected) {
          handled()
          move(selected.i, selected.i + (k === 'ArrowLeft' ? -1 : 1))
        }
        return
      default:
    }
  }
  React.useEffect(() => {
    const onKey = (e) => keyRef.current(e)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // ── Rendering the page ──
  if (loadError) {
    return (
      <div className="ed">
        <header className="e-top">
          <button className="e-back" type="button" onClick={() => navigate('/videos')}>
            <Icon d={P.back} size={18} />
            Back
          </button>
        </header>
        <div className="loading">{loadError}</div>
      </div>
    )
  }
  if (!state || !video || !edit || !details) {
    return (
      <div className="ed">
        <div className="loading">Opening the editor…</div>
      </div>
    )
  }

  const info = video.info || {}
  const sub = [
    `Original ${fmtShort(source.duration)}`,
    source.width && `${source.width}×${source.height}`,
    source.fps && `${Math.round(source.fps)} fps`,
    source.codec && `${codecName(source.codec)}${source.bit_depth > 8 ? ` ${source.bit_depth}-bit` : ''}`,
    source.is_hdr && (source.hdr_format === 'hlg' ? 'HLG' : 'HDR10'),
    video.uploader && `uploaded by ${video.uploader.username}`,
  ]
    .filter(Boolean)
    .join(' · ')

  const joined = edit.transitions.filter((t) => t.type !== 'cut').length
  const prog = jobProgress(job)
  const est = confirm ? estimate({ edit, tracks, source, state: confirm, tonemap }) : null
  const failEstimates = phase === 'failed' ? { cpu: estimate({ edit, tracks, source, state, tonemap }).cpu } : {}
  const renderFacts = {
    length: lay.total,
    sourceLength: source.duration,
    width: source.width,
    height: source.height,
    fps: source.fps,
    madeFrom: isWhole(edit, tracks, source.duration)
      ? 'The whole original'
      : `${edit.segments.length} segment${edit.segments.length === 1 ? '' : 's'}${joined ? `, ${joined} transition${joined === 1 ? '' : 's'}` : ''}`,
    audio: audioText(edit.audio, tracks, { short: true }),
    encoder: job?.progress?.encoder_name
      ? `${job.progress.encoder_name}${job.progress.encoder ? ` on the ${job.progress.encoder.toUpperCase()}` : ''}`
      : job?.progress?.encoder
        ? `${state.encoder_name} on the ${job.progress.encoder.toUpperCase()}`
        : null,
    estimate: estimate({ edit, tracks, source, state, tonemap }).size,
  }
  const hasEdit = Boolean(info.has_crop)
  const editCard = hasEdit
    ? {
        text: saved.segments.length > 1 || saved.transitions.some((t) => t.type !== 'cut')
          ? `Edited: ${saved.segments.length} segment${saved.segments.length === 1 ? '' : 's'}, ${saved.transitions.filter((t) => t.type !== 'cut').length} transitions`
          : `Cut to ${fmt(layout(saved).total)}`,
        length: layout(saved).total,
        sourceLength: source.duration,
      }
    : null
  const confirmStats = est
    ? [
        { label: 'Takes about', value: fmtAbout(est.seconds), sub: confirm.gpu ? 'on your GPU' : 'on the CPU' },
        {
          label: 'New file',
          value: est.size ? `~${est.size >= 1e9 ? `${(est.size / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(est.size / 1e6))} MB`}` : '—',
          sub: [est.codec, source.width && `${source.width}×${source.height}`].filter(Boolean).join(', '),
        },
        confirm.queue > 0
          ? { label: 'Starts', value: `After ${confirm.queue}`, sub: `${confirm.queue} render${confirm.queue === 1 ? '' : 's'} ahead of it` }
          : { label: 'Starts', value: 'Now', sub: 'nothing else queued' },
      ]
    : []
  const compareOn = editing && tool === 'color' && source.is_hdr && tonemap ? { operator: tonemap, mode: compare } : null

  let panel
  if (showingJob && phase === 'rendering')
    panel = <RenderingPanel job={job} facts={renderFacts} onCancel={cancel} onBack={goBack} cancelling={busy} />
  else if (showingJob && phase === 'done')
    panel = <DonePanel job={job} facts={renderFacts} onWatch={() => navigate(`/watch/${id}`)} onCopyLink={() => copy(`${getUrl()}/w/${id}`)} />
  else if (showingJob && phase === 'failed')
    panel = (
      <FailedPanel
        job={job}
        facts={renderFacts}
        gpu={state.gpu}
        estimates={failEstimates}
        retrying={busy}
        onRetry={retry}
        onKeepEditing={leaveJob}
        onCopyLog={() => copy(job.log || job.error || '', 'Log copied')}
      />
    )
  else if (tool === 'cut' && selection?.kind === 'tr' && edit.transitions[selection.index])
    panel = (
      <TransitionPanel
        index={selection.index}
        transition={edit.transitions[selection.index]}
        a={edit.segments[selection.index]}
        b={edit.segments[selection.index + 1]}
        colors={colors}
        onChange={(patch, key) => setTransition(selection.index, patch, key)}
        onApplyAll={() => applyToAll(selection.index)}
      />
    )
  else if (tool === 'cut' && selected)
    panel = (
      <SegmentPanel
        item={selected}
        count={edit.segments.length}
        color={colors[selected.id]}
        frame={frame}
        canMove={{ earlier: selected.i > 0, later: selected.i < edit.segments.length - 1 }}
        onRename={(name) => patchSegment(selected.id, { name }, `name-${selected.id}`)}
        onTrim={(side, t) => trim(selected.id, side, t)}
        onTrimToPlayhead={(side) => trim(selected.id, side, engine.snapshot().source)}
        onAudio={(on) => patchSegment(selected.id, { audio: on })}
        onMove={(dir) => move(selected.i, selected.i + dir)}
        onPickTransition={(index) => setSelection({ kind: 'tr', index })}
        onDuplicate={duplicate}
        canDuplicate={edit.segments.length < MAX_SEGMENTS}
        onSplit={() => split(selected.id, engine.snapshot().source)}
        canSplit={edit.segments.length < MAX_SEGMENTS}
        onDelete={() => remove(selected.id)}
      />
    )
  else if (tool === 'audio') panel = <AudioPanel engine={engine} tracks={tracks} view={edit.audio} solo={solo} onSolo={setSolo} onChange={setAudio} />
  else if (tool === 'color')
    panel = (
      <ColorPanel
        source={source}
        tonemap={tonemap}
        caps={caps}
        compare={compare}
        onTonemap={setTonemap}
        onCompare={setCompare}
        editLength={lay.total}
      />
    )
  else if (tool === 'details')
    panel = (
      <DetailsPanel
        details={details}
        allTags={allTags}
        uploaders={uploaderCandidates.forbidden ? null : uploaderCandidates.users}
        posterUrl={getPosterUrl(id, posterKey)}
        thumbnail={thumbnail}
        hasCustomPoster={Boolean(video.has_custom_poster)}
        onChange={(patch) => setDetails((d) => ({ ...d, ...patch }))}
        onThumbnailFromPlayhead={thumbnailFromPlayhead}
        onThumbnailFile={(file) => {
          if (thumbnail?.preview) URL.revokeObjectURL(thumbnail.preview)
          setThumbnail({ file, preview: URL.createObjectURL(file), at: null })
        }}
        onThumbnailClear={() => {
          if (thumbnail?.preview) URL.revokeObjectURL(thumbnail.preview)
          setThumbnail(thumbnail?.file ? null : { clear: true })
        }}
        onError={(message) => say(message || 'The game could not be linked.', { bad: true })}
      />
    )
  else if (tool === 'access')
    panel = (
      <AccessPanel
        videoId={id}
        isPrivate={details.private}
        onPrivate={(p) => setDetails((d) => ({ ...d, private: p }))}
        hasPassword={Boolean(info.has_password)}
        passwordCollections={video.password_collections}
        revealedPassword={revealedPassword}
        onSetPassword={async (pw) => {
          try {
            await VideoService.setPassword(id, pw)
            setVideo((v) => ({ ...v, info: { ...v.info, has_password: true } }))
            say('Password set.')
          } catch {
            say('The password could not be set.', { bad: true })
          }
        }}
        onGeneratePassword={async () => {
          try {
            const res = await VideoService.generatePassword(id)
            setRevealedPassword(res.data?.generated_password || null)
            setVideo((v) => ({ ...v, info: { ...v.info, has_password: true } }))
          } catch {
            say('A password could not be generated.', { bad: true })
          }
        }}
        onRemovePassword={async () => {
          try {
            await VideoService.removePassword(id)
            setRevealedPassword(null)
            setVideo((v) => ({ ...v, info: { ...v.info, has_password: false } }))
            say('Password removed.')
          } catch {
            say('The password could not be removed.', { bad: true })
          }
        }}
        onCopy={copy}
        edit={editCard}
        onRevert={() => setRevertOpen(true)}
        reverting={busy}
        onDelete={() => setDeleteOpen(true)}
      />
    )

  const timelineSummary = (
    <span className="sum">
      Edit <b className="tc">{fmt(lay.total)}</b> from {fmtShort(source.duration)}
      <i className="dot">·</i>
      {edit.segments.length} segment{edit.segments.length === 1 ? '' : 's'}
      <i className="dot">·</i>
      {joined} transition{joined === 1 ? '' : 's'}
    </span>
  )

  // How far into the edit the render has got, for the cards in the Edit lane.
  const renderStep = phase === 'rendering' ? job.steps.find((s) => s.key === 'render') : null
  const renderedSeconds = !renderStep ? 0 : renderStep.status === 'done' ? lay.total : renderStep.status === 'running' ? job.progress?.seconds || 0 : 0

  const took = job?.started_at && job?.finished_at ? (new Date(job.finished_at) - new Date(job.started_at)) / 1000 : null

  return (
    <div className="ed">
      <header className="e-top">
        <button className="e-back" type="button" onClick={goBack}>
          <Icon d={P.back} size={18} />
          Back
        </button>
        <span className="e-vsep" />
        <img className="e-poster" src={getPosterUrl(id, posterKey)} alt="" />
        <div className="grow">
          <div className="e-ttl">{details.title || info.title || 'Untitled'}</div>
          <div className="e-sub">{sub}</div>
        </div>
        <button className="ib2 ghost" type="button" aria-label="Undo" title="Undo (⌘Z)" onClick={undo} disabled={!editing || !hist.past.length}>
          <Icon d={P.undo} size={20} />
        </button>
        <button className="ib2 ghost" type="button" aria-label="Redo" title="Redo (⇧⌘Z)" onClick={redo} disabled={!editing || !hist.future.length}>
          <Icon d={P.redo} size={20} />
        </button>
        <button className={`ib2 ghost${keysOpen ? ' on' : ''}`} type="button" aria-label="Keyboard shortcuts" aria-expanded={keysOpen} onClick={() => setKeysOpen(!keysOpen)}>
          <Icon d={P.keyboard} size={20} />
        </button>
        <span className="e-vsep" />
        {phase === 'editing' && (
          <>
            <span className="chg">
              <i style={changes ? undefined : { background: '#FFFFFF4D' }} />
              {changes ? `${changes} unsaved change${changes === 1 ? '' : 's'}` : 'No unsaved changes'}
            </span>
            <span style={{ position: 'relative', display: 'inline-flex' }}>
              <button className="obtn" type="button" disabled={!changes} onClick={() => setDiscardOpen(!discardOpen)} aria-expanded={discardOpen}>
                Discard
              </button>
              {discardOpen && (
                <div className="menu" role="dialog" aria-label="Discard changes" style={{ top: 44, right: 0, width: 260, padding: 12 }}>
                  <div style={{ fontSize: 13.5, lineHeight: 1.5, color: '#E7EBF0', marginBottom: 10 }}>
                    Go back to the saved version? Undo brings back the edit, but not the details.
                  </div>
                  <div className="row2" style={{ justifyContent: 'flex-end' }}>
                    <button className="obtn sm" type="button" onClick={() => setDiscardOpen(false)}>
                      Keep them
                    </button>
                    <button className="obtn sm danger" type="button" onClick={discard}>
                      Discard {changes}
                    </button>
                  </div>
                </div>
              )}
            </span>
            <button className="wbtn" type="button" onClick={save} disabled={!changes || busy}>
              {mediaChanged ? 'Save & render' : 'Save'}
              <kbd>⌘S</kbd>
            </button>
          </>
        )}
        {phase === 'rendering' && (
          <>
            <button className="chg" type="button" onClick={() => setShowJob(true)} title="Show the render">
              <span className="ic run sm" />
              {job.status === 'queued' ? 'Waiting to render' : `Rendering · ${prog.percent}%`}
            </button>
            <button className="wbtn" type="button" disabled>
              Rendering…
            </button>
          </>
        )}
        {phase === 'done' && (
          <>
            <button className="chg" type="button" onClick={() => setShowJob(true)}>
              <i />
              {took !== null ? `Rendered in ${fmtElapsed(took)}` : 'Rendered'}
            </button>
            {hasEdit && (
              <button className="obtn" type="button" onClick={() => setRevertOpen(true)} disabled={busy}>
                Revert to original
              </button>
            )}
            <button className="wbtn" type="button" onClick={() => navigate(`/watch/${id}`)}>
              Watch it
            </button>
          </>
        )}
        {phase === 'failed' && (
          <>
            <button className="chg bad" type="button" onClick={() => setShowJob(true)}>
              <i />
              Render failed · nothing changed
            </button>
            <button className="obtn" type="button" onClick={leaveJob}>
              Keep editing
            </button>
            <button className="wbtn" type="button" onClick={() => retry(job.encoder || 'auto')} disabled={busy}>
              Try again
            </button>
          </>
        )}
      </header>

      {keysOpen && (
        <div className="menu" role="dialog" aria-label="Keyboard shortcuts" style={{ top: 60, right: 250, width: 320, padding: '8px 0' }}>
          <div className="mh">Keyboard shortcuts</div>
          {KEYS.map(([a, k]) => (
            <div key={a} className="mi" style={{ minHeight: 30, fontSize: 13, cursor: 'default' }}>
              <span className="grow">{a}</span>
              <kbd>{k}</kbd>
            </div>
          ))}
        </div>
      )}

      <div className="e-body">
        <nav className="e-rail" aria-label="Editing tools">
          {TOOLS.map(([key, label, icon]) => {
            const on = (!showingJob || phase === 'editing') && tool === key
            return (
              <button
                key={key}
                className={`e-tool${on ? ' on' : ''}`}
                type="button"
                aria-pressed={on}
                aria-disabled={phase === 'rendering'}
                title={phase === 'rendering' ? 'Available when the render finishes' : undefined}
                onClick={() => pickTool(key)}
              >
                <Icon d={icon} />
                {label}
              </button>
            )
          })}
        </nav>

        <div className="e-center">
          <Viewer
            engine={engine}
            videoId={id}
            aspect={source.width && source.height ? source.width / source.height : 16 / 9}
            lay={lay}
            colors={colors}
            mode={viewerMode}
            phase={phase}
            hdr={source.is_hdr}
            previewOptions={options}
            preview={previewKey}
            onPreview={(key) => {
              setPreview(key)
              store.set(PREVIEW_KEY, key)
            }}
            compare={compareOn}
            marks={marks}
            loop={loop}
            volume={volume}
            muted={muted}
            onVolume={(v, m) => {
              setVolume(v)
              setMuted(m)
              if (!m) saveVolume(v)
            }}
            onMarkIn={markIn}
            onMarkOut={markOut}
            onAddSegment={addFromMarks}
            canAdd={canAdd}
            onToggleLoop={() => setLoop(!loop)}
            onView={setView}
            onPrevSegment={() => jumpSegment(-1)}
            onNextSegment={() => jumpSegment(1)}
          />

          <section className="e-tl" aria-label="Timeline">
            <div className="e-tlbar">
              <div className="seg2" role="group" aria-label="Timeline tool">
                <button className={blade ? '' : 'on'} type="button" title="Select (V)" onClick={() => setBlade(false)} aria-pressed={!blade}>
                  Select
                </button>
                <button className={blade ? 'on' : ''} type="button" title="Blade (B): click a segment to cut it" onClick={() => setBlade(true)} aria-pressed={blade} disabled={!editing}>
                  Blade
                </button>
              </div>
              <button className="ib2 ghost" type="button" aria-label="Split at playhead" title="Split at playhead (S)" onClick={splitAtPlayhead} disabled={!editing}>
                <Icon d={P.split} size={19} />
              </button>
              <button
                className="ib2 ghost"
                type="button"
                aria-label="Delete selected segment"
                title="Delete (⌫)"
                onClick={() => selection?.kind === 'seg' && remove(selection.id)}
                disabled={!editing || selection?.kind !== 'seg' || edit.segments.length < 2}
              >
                <Icon d={P.trash} size={19} />
              </button>
              <button className={`ib2${snap ? ' on' : ' ghost'}`} type="button" aria-label="Snap to segment edges" title="Snap to edges, marks and the playhead" aria-pressed={snap} onClick={() => setSnap(!snap)}>
                <Icon d={P.magnet} size={18} />
              </button>
              <span className="grow" />
              {timelineSummary}
              <span className="e-vsep" style={{ height: 20, margin: '0 6px' }} />
              <Icon d={P.minus} size={18} style={{ color: '#FFFFFF99' }} />
              <input className="zoom" type="range" min="1" max="10" step="0.5" value={zoom} onChange={(e) => setZoom(Number(e.target.value))} aria-label="Timeline zoom" />
              <Icon d={P.plus} size={18} style={{ color: '#FFFFFF99' }} />
            </div>
            <Timeline
              engine={engine}
              duration={source.duration}
              edit={edit}
              lay={lay}
              colors={colors}
              cells={cells}
              peaks={peaks}
              tracks={tracks.map((t) => ({ ...t, db: edit.audio?.tracks?.find((x) => x.index === t.index)?.db ?? 0 }))}
              trackAudible={(index) => {
                const a = edit.audio
                if (!a) return true
                if (a.mode === 'one') return a.one === index
                return solo !== null ? solo === index : a.tracks.find((t) => t.index === index)?.on !== false
              }}
              tool={editing ? tool : null}
              view={viewerMode}
              selection={editing ? selection : null}
              marks={marks}
              snap={snap}
              blade={editing && blade}
              zoom={zoom}
              rendering={phase === 'rendering'}
              renderedSeconds={renderedSeconds}
              readOnly={!editing}
              onSelect={(sel) => {
                if (!editing) return
                setSelection(sel)
                setTool('cut')
              }}
              onSeekSource={seekSource}
              onSeekProgram={seekProgram}
              onTrim={(segId, side, t) => editing && trim(segId, side, t)}
              onReorder={(from, to) => editing && move(from, to)}
              onSplitAt={(segId, t) => editing && split(segId, t)}
              onAddSegment={addFromMarks}
              canAdd={canAdd}
            />
          </section>
        </div>

        <aside className="e-insp" aria-label="Inspector">
          {panel}
        </aside>
      </div>

      {confirm && (
        <RenderConfirm
          items={confirmItems({ edit, tracks, source, tonemap, tonemapChanged, details: detailList })}
          stats={confirmStats}
          notify={notify}
          notifyBlocked={typeof Notification === 'undefined' || Notification.permission === 'denied'}
          onNotify={(on) => {
            setNotify(on)
            store.set(NOTIFY_PREF, on)
          }}
          onCancel={() => setConfirm(null)}
          onRender={startRender}
          busy={busy}
        />
      )}

      {revertOpen && (
        <div className="scrim" onMouseDown={(e) => e.target === e.currentTarget && setRevertOpen(false)}>
          <div className="dlg" role="dialog" aria-modal="true" aria-labelledby="rvh" style={{ width: 480 }}>
            <div className="dh">
              <h2 id="rvh">Revert to the original?</h2>
              <p>
                Viewers get the whole {fmtShort(source.duration)} video back, and its copies are made again. The original file was never changed, and your segments
                stay here to render again.
              </p>
            </div>
            <div className="df" style={{ marginTop: 20 }}>
              <button className="obtn" type="button" onClick={() => setRevertOpen(false)}>
                Keep the edit
              </button>
              <button className="wbtn" type="button" onClick={revert} autoFocus>
                Revert
              </button>
            </div>
          </div>
        </div>
      )}

      <DeleteVideoModal
        open={deleteOpen}
        videoId={id}
        onClose={(result) => {
          setDeleteOpen(false)
          if (result === 'delete') {
            store.set(draftKey(id), null)
            navigate('/videos')
          }
        }}
        alertHandler={(a) => a.type === 'error' && say(typeof a.message === 'string' ? a.message : 'The video could not be deleted.', { bad: true })}
      />

      {toast && (
        <div className={`toast${toast.bad ? ' bad' : ''}`} role="status" key={toast.key}>
          {!toast.bad && <Icon d={P.check} size={18} />}
          <span>{toast.text}</span>
        </div>
      )}
    </div>
  )
}

export default Editor
