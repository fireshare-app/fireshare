import React from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import '../components/editor/editor.css'
import Icon, { P } from '../components/editor/icons'
import Viewer from '../components/editor/Viewer'
import Timeline from '../components/editor/Timeline'
import { GonePanel, SegmentPanel, TransitionPanel } from '../components/editor/CutPanels'
import SpeedPanel from '../components/editor/SpeedPanel'
import FramePanel from '../components/editor/FramePanel'
import TextPanel, { NEW_TEXT } from '../components/editor/TextPanel'
import CropLayer from '../components/editor/CropLayer'
import TextLayer from '../components/editor/TextLayer'
import AddClips from '../components/editor/AddClips'
import AudioPanel from '../components/editor/AudioPanel'
import ColorPanel from '../components/editor/ColorPanel'
import DetailsPanel from '../components/editor/DetailsPanel'
import AccessPanel from '../components/editor/AccessPanel'
import { DonePanel, FailedPanel, RenderingPanel } from '../components/editor/RenderPanels'
import RenderConfirm from '../components/editor/RenderConfirm'
import TopBar from '../components/editor/TopBar'
import SaveMenu from '../components/editor/SaveMenu'
import { SaveNewDialog, SaveSplitDialog } from '../components/editor/SaveNewDialogs'
import { SavedNewPanel, SplitPanel } from '../components/editor/NewVideoPanels'
import PreviewEngine from '../components/editor/previewEngine'
import { cellAt, useTrackPeaks } from '../components/editor/media'
import { useClips, useFilmstrips, usePeaks } from '../components/editor/clips'
import { useTextImages } from '../components/editor/textImages'
import { detailsFrom, sendDetails } from '../components/editor/details'
import { useEditorKeys } from '../components/editor/useEditorKeys'
import { Note, codecName } from '../components/editor/ui'
import {
  MAX_SEGMENTS,
  MAX_TEXTS,
  MIN_SEGMENT,
  MIN_TEXT_TIME,
  assignColors,
  audioForServer,
  audioView,
  canonical,
  countChanges,
  fitTransitions,
  fmt,
  fmtAbout,
  fmtShort,
  frameSize,
  historyReducer,
  insertSegment,
  isActive,
  isMontage,
  jobOutcome,
  layout,
  locate,
  moveSegment,
  newId,
  programTime,
  removeSegment,
  segmentName,
  sourceKeys,
  speedOf,
  splitAt,
} from '../components/editor/editModel'
import { audioText, confirmItems, detailChanges, estimate, isPlainCrop, isWhole, montageNote, previewOptions, renderedUrl } from '../components/editor/editorText'
import { useUploaderCandidates } from '../components/user/UploaderPicker'
import { announceRender, notifyWhenDone, refreshRenders } from '../components/renders/rendersStore'
import { EditorService, GameService, TagService, VideoService } from '../services'
import { deleteMedia } from '../common/trash'
import { copyToClipboard, getPosterUrl, getSavedVolume, getUrl, saveVolume } from '../common/utils'

const TOOLS = [
  ['cut', 'Cut', P.cut],
  ['speed', 'Speed', P.speed],
  ['frame', 'Frame', P.frame],
  ['text', 'Text', P.text],
  ['audio', 'Audio', P.audio],
  ['color', 'Color', P.color],
  ['details', 'Details', P.info],
  ['access', 'Access', P.lock],
]

const PREVIEW_KEY = 'editorPreview'
const NOTIFY_PREF = 'editorNotify'
const draftKey = (id) => `editorDraft:${id}`
const NO_TEXTS = []
const TEXT_SECONDS = 3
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

/** The edit as the editor holds it: its audio as the panel shows it. */
const toView = (edit, tracks) => ({ ...edit, audio: audioView(edit.audio, tracks) })
const forServer = (edit, tracks) => ({ ...edit, audio: audioForServer(edit.audio, tracks) })
const wholeEdit = (duration, tracks) =>
  toView({ segments: [{ id: 'a', name: '', in: 0, out: Math.round(duration * 1000) / 1000, audio: true }], transitions: [], audio: null }, tracks)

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
  // Which video the timeline's source lane shows, and source mode plays: '' this one.
  const [shown, setShown] = React.useState('')
  const [textId, setTextId] = React.useState(null)
  const [adding, setAdding] = React.useState(false)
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
  const [confirm, setConfirm] = React.useState(null)
  // Saving as something new: {kind: 'new' or 'split', and what openSaveAs found}.
  const [saveAs, setSaveAs] = React.useState(null)
  const [revertOpen, setRevertOpen] = React.useState(false)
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
        const d = detailsFrom(det, game, tags, st.viewer_tracks)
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
        if (latest && isActive(latest) && latest.output === 'replace') present = latest.edit ? toView(latest.edit, trk) : wholeEdit(st.source.duration, trk)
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
          if (latest && !isActive(latest) && jobOutcome(latest) === 'done' && Date.now() - new Date(latest.finished_at).getTime() > DONE_FRESH_MS) {
            EditorService.dismissRender(latest.id).catch(() => {})
            latest = null
          } else if (latest && jobOutcome(latest) === 'cancelled') {
            EditorService.dismissRender(latest.id).catch(() => {})
            latest = null
          } else if (latest?.edit && !draft && jobOutcome(latest) !== 'done') present = toView(latest.edit, trk)
        }
        dispatch({ type: 'reset', edit: present })
        setTonemap(op)
        setJob(latest)
        if (latest?.status === 'done' && latest.output === 'replace') setView('rendered')
        setSelection({ kind: 'seg', id: present.segments[0].id })
        engine.setFps(st.source.fps)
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
  const montage = Boolean(edit) && isMontage(edit)
  const keys = React.useMemo(() => (edit ? sourceKeys(edit) : ['']), [edit])

  const phase = !job
    ? 'editing'
    : isActive(job)
      ? 'rendering'
      : { done: 'done', failed: 'failed' }[jobOutcome(job)] || 'editing'
  // What the job makes: this video's version ('replace'), or new videos.
  const output = job?.output || 'replace'
  const editing = phase === 'editing'
  const showingJob = !editing && showJob

  const options = React.useMemo(() => (video ? previewOptions(id, video) : []), [id, video])
  const previewKey = options.some((o) => o.key === preview) ? preview : options[0]?.key
  const previewOption = options.find((o) => o.key === previewKey)

  // The videos the edit is cut from, this one as ''.
  const others = useClips(
    keys.filter(Boolean),
    previewKey,
  )
  const clips = React.useMemo(
    () => ({
      ...others,
      '': {
        id,
        title: video?.info?.title || 'Untitled',
        editable: true,
        url: previewOption?.url,
        duration: source?.duration || 0,
        width: source?.width || 1920,
        height: source?.height || 1080,
        fps: source?.fps,
        size: source?.size,
        is_hdr: source?.is_hdr,
        remote: source?.remote,
        poster: getPosterUrl(id, posterKey),
      },
    }),
    [others, id, video, previewOption, source, posterKey],
  )
  const gone = montage ? keys.filter((k) => clips[k]?.gone) : []
  const lane = keys.includes(shown) && !clips[shown]?.gone ? shown : ''
  const laneClip = clips[lane]
  const laneLength = laneClip?.duration || 0
  const present = keys.filter((k) => !clips[k]?.gone).map((k) => k || id)
  const stripsById = useFilmstrips(present)
  const peaksById = usePeaks(present)
  const strips = React.useMemo(
    () => ({ ...Object.fromEntries(Object.entries(stripsById).filter(([k]) => !clips[k]?.gone)), '': stripsById[id] || [] }),
    [stripsById, clips, id],
  )
  const trackPeaks = useTrackPeaks(lane ? null : id, tracks.length)
  const peaks = React.useMemo(() => ({ ...peaksById, '': peaksById[id] }), [peaksById, id])
  /** The filmstrip's picture of where a segment starts. */
  const frameOf = (s) => cellAt(strips[s.source || ''] || [], s.in, clips[s.source || '']?.duration || 1)

  // The picture as it comes out.
  const ownRatio = clips[''].width / clips[''].height
  const { width: outWidth, height: outHeight } = frameSize(edit, clips[''].width, clips[''].height)
  const outSize = React.useMemo(() => ({ width: outWidth, height: outHeight }), [outWidth, outHeight])
  const ratios = React.useMemo(() => Object.fromEntries(Object.entries(clips).map(([k, c]) => [k, c.width / c.height])), [clips])
  const texts = edit?.texts || NO_TEXTS
  const textImages = useTextImages(texts, outSize)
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
    })
  }, [engine, state, tracks, edit?.audio, solo, id])
  React.useEffect(() => {
    engine.setVolume(volume, muted)
  }, [engine, volume, muted])
  React.useEffect(() => {
    if (!video) return
    const files = Object.fromEntries(Object.entries(clips).map(([k, c]) => [k, { url: c.gone ? null : c.url, duration: c.duration, ratio: c.width / c.height }]))
    if (viewerMode === 'rendered') files.rendered = { url: renderedUrl(id, video), duration: job?.summary?.after?.duration || lay.total, ratio: outWidth / outHeight }
    engine.setSources(files)
  }, [engine, video, viewerMode, clips, id, job, lay.total, outWidth, outHeight])
  // The Frame tool and the tone map's comparison show the picture whole.
  const compareOn = editing && tool === 'color' && source?.is_hdr && tonemap ? { operator: tonemap, mode: compare } : null
  const cropping = editing && tool === 'frame' && viewerMode === 'program' && edit?.frame?.mode === 'fill'
  const framed = viewerMode === 'program' && !cropping && !compareOn
  const frameMode = edit?.frame?.mode || 'fit'
  React.useEffect(() => {
    engine.setFrame(framed && (edit?.frame || montage) ? { ratio: outWidth / outHeight, mode: frameMode } : null)
  }, [engine, framed, edit?.frame, montage, outWidth, outHeight, frameMode])
  // As the edit plays into another video, the source lane follows it there.
  const playingId = React.useRef(null)
  React.useEffect(
    () =>
      engine.subscribe((now) => {
        if (now.itemId === null || now.itemId === playingId.current) return
        playingId.current = now.itemId
        setShown(now.sourceKey)
      }),
    [engine],
  )
  React.useEffect(() => {
    engine.setSourceKey(lane)
  }, [engine, lane])
  React.useEffect(() => {
    const snap = engine.snapshot()
    let at = 0
    if (viewerMode === 'source') at = snap.source ?? 0
    else if (snap.mode === 'source') {
      const hit = lay.items.find((it) => (it.source || '') === snap.sourceKey && snap.t >= it.in && snap.t < it.out)
      at = hit ? programTime(hit, snap.t) : 0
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

  // A selected segment's video is the one the source lane shows; marks are of one video.
  const selectedSource = selected ? selected.source || '' : null
  React.useEffect(() => {
    if (selectedSource !== null) setShown(selectedSource)
  }, [selection?.id, selectedSource])
  React.useEffect(() => setMarks({ in: null, out: null }), [lane])

  // Keep the selection on something that exists.
  React.useEffect(() => {
    if (!edit) return
    if (selection?.kind === 'seg' && !edit.segments.some((s) => s.id === selection.id)) setSelection({ kind: 'seg', id: edit.segments[0].id })
    if (textId && !(edit.texts || []).some((t) => t.id === textId)) setTextId(edit.texts?.[0]?.id || null)
    if (selection?.kind === 'tr' && selection.index >= edit.transitions.length)
      setSelection(edit.transitions.length ? { kind: 'tr', index: edit.transitions.length - 1 } : { kind: 'seg', id: edit.segments[0].id })
  }, [edit, selection, textId])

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
        const d = detailsFrom(det, game, tags, st.viewer_tracks)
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
          if (next.status === 'done' && next.output === 'replace') {
            store.set(draftKey(id), null)
            reloadAfterRender(next)
            setShowJob(true)
          } else if (jobOutcome(next) === 'cancelled') {
            EditorService.dismissRender(next.id).catch(() => {})
            setJob(null)
            if (next.error === 'Replaced by a newer render') say('A newer render replaced this one.')
            else say(next.output === 'replace' ? 'Render cancelled. Nothing changed.' : 'Stopped. Nothing was saved.')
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
    const d = clips[seg.source || '']?.duration || seg.out
    const v = Math.round((side === 'in' ? Math.min(Math.max(t, 0), seg.out - MIN_SEGMENT) : Math.max(Math.min(t, d), seg.in + MIN_SEGMENT)) * 1000) / 1000
    if (v === seg[side]) return
    patchSegment(segId, { [side]: v }, `trim-${segId}-${side}`)
  }

  const frame = 1 / (source?.fps || 30)

  // ── Speed, shape and text ──
  const setSpeed = (segId, speed) => {
    const next = speed === 1 ? undefined : speed
    patchSegment(segId, { speed: next }, `speed-${segId}`)
  }
  const speedForAll = () => {
    change((e) => fitTransitions({ ...e, segments: e.segments.map((s) => ({ ...s, speed: selected.speed, audio: selected.audio })) }))
    say(`Every segment now plays at ${speedOf(selected)}×.`)
  }
  const setFocus = (segId, focus) => patchSegment(segId, { focus: Math.round(focus * 1000) / 1000 }, `focus-${segId}`)
  const focusForAll = () => {
    change((e) => ({ ...e, segments: e.segments.map((s) => ({ ...s, focus: selected.focus })) }))
    say('Every segment is now framed the same way.')
  }
  const setFrame = (next) => change((e) => ({ ...e, frame: next || undefined }))

  const patchText = (textKey, patch, key) =>
    change((e) => {
      const total = layout(e).total
      return {
        ...e,
        texts: (e.texts || []).map((t) => {
          if (t.id !== textKey) return t
          const next = { ...t, ...patch }
          const round = (n) => Math.round(n * 1000) / 1000
          if (patch.start !== undefined) next.start = round(Math.min(Math.max(next.start, 0), next.end - MIN_TEXT_TIME))
          if (patch.end !== undefined) next.end = round(Math.max(Math.min(next.end, Math.max(total, t.end)), next.start + MIN_TEXT_TIME))
          return next
        }),
      }
    }, key)
  const addText = () => {
    if (texts.length >= MAX_TEXTS) return
    if (viewerMode !== 'program') setView('program')
    engine.pause()
    const now = engine.snapshot()
    const start = Math.round(Math.max(0, Math.min(now.mode === 'program' ? now.t : 0, lay.total - 1)) * 1000) / 1000
    const like = texts.find((t) => t.id === textId) || texts[texts.length - 1]
    const style = like ? { size: like.size, color: like.color, back: like.back, fade: like.fade, x: like.x, y: like.y, align: like.align } : {}
    const text = { ...NEW_TEXT, ...style, id: newId(), start, end: Math.round(Math.min(start + TEXT_SECONDS, lay.total) * 1000) / 1000 }
    change((e) => ({ ...e, texts: [...(e.texts || []), text] }))
    setTextId(text.id)
  }
  const removeText = (textKey) => change((e) => ({ ...e, texts: e.texts.filter((t) => t.id !== textKey) }))
  /** Pick a text in the list or lane, with the playhead where it can be seen. */
  const pickText = (textKey) => {
    setTool('text')
    setBlade(false)
    setTextId(textKey)
    const text = texts.find((t) => t.id === textKey)
    const { t, mode } = engine.snapshot()
    if (text && !(mode === 'program' && t >= text.start && t <= text.end)) seekProgram(Math.min(text.start + Math.min(0.31, (text.end - text.start) / 2), lay.total))
  }

  // ── Clips of other videos ──
  const addClips = (picked) => {
    let next = edit
    let first = null
    for (const clip of picked) {
      const res = insertSegment(next, 0, clip.duration, null, { name: clip.title.slice(0, 80), source: clip.id })
      if (!res) continue
      next = res.edit
      first = first || res.id
    }
    setAdding(false)
    if (!first) return
    change(next)
    setSelection({ kind: 'seg', id: first })
    setTool('cut')
    say(`Added ${picked.length === 1 ? `“${picked[0].title}”` : `${picked.length} clips`} at the end of the edit.`)
  }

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
      (selected && (selected.source || '') === snapNow.sourceKey && t > selected.in && t < selected.out && selected) ||
      (snapNow.itemId && lay.items.find((it) => it.id === snapNow.itemId)) ||
      lay.items.find((it) => (it.source || '') === snapNow.sourceKey && t > it.in && t < it.out)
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
    const { speed, focus, source: from, audio } = selected
    const res = insertSegment(edit, selected.in, selected.out, selected.i, { name: selected.name ? `${selected.name} (copy)` : '', audio, speed, focus, source: from })
    if (!res) return
    change(res.edit)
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
    const res = insertSegment(edit, marks.in, marks.out, selected ? selected.i : null, lane ? { source: lane } : {})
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

  /** The playhead in the video the source lane shows, which marks and trims are of. */
  const laneTime = () => {
    const now = engine.snapshot()
    return now.sourceKey === lane ? now.source : null
  }
  const markIn = () => {
    const t = laneTime()
    if (t === null) return
    setMarks((m) => ({ in: t, out: m.out !== null && m.out > t ? m.out : null }))
  }
  const markOut = () => {
    const t = laneTime()
    if (t === null) return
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
    const hit = lay.items.find((it) => (it.source || '') === lane && t >= it.in && t < it.out)
    if (hit && viewerMode === 'program') return engine.seek(programTime(hit, t))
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
    if (['speed', 'frame'].includes(t) && !selected) setSelection({ kind: 'seg', id: engine.snapshot().itemId || edit.segments[0].id })
    if (t === 'text' && !textId && texts.length) setTextId(texts[0].id)
    if (t !== 'cut') setBlade(false)
  }

  // ── Saving ──
  const saveDetails = async () => {
    const { next, madeTags } = await sendDetails(id, details, savedDetails, thumbnail)
    if (thumbnail) {
      if (thumbnail.preview) URL.revokeObjectURL(thumbnail.preview)
      setThumbnail(null)
      setPosterKey(Date.now())
      setVideo((v) => ({ ...v, has_custom_poster: Boolean(thumbnail.file) }))
    }
    setSavedDetails(next)
    setDetails(next)
    if (madeTags.length) TagService.getTags().then((r) => setAllTags(r.data || []))
    setVideo((v) => ({ ...v, info: { ...v.info, title: next.title, description: next.description, private: next.private, comments_off: next.commentsOff } }))
  }

  /** The server's queue and speeds as they are now, for a dialog's estimates. */
  const freshState = async () => {
    let st = state
    try {
      st = (await EditorService.getState(id)).data
      setState((cur) => ({ ...cur, queue: st.queue, speeds: st.speeds, gpu: st.gpu, encoder_name: st.encoder_name, room: st.room, can_save_new: st.can_save_new }))
    } catch {
      // The estimate falls back to what the editor opened with.
    }
    return st
  }

  /** Whether the server has the memory to render this: {refused, message}, or null when it
   * can't say, and the render itself is then the one to be refused. */
  const memoryFor = async (output) => {
    try {
      return (await EditorService.checkRender(id, { ...renderBody(), output })).data
    } catch {
      return null
    }
  }

  const openConfirm = async () => {
    const [st, memory] = await Promise.all([freshState(), memoryFor('replace')])
    setConfirm({ ...st, memory })
  }
  const openSaveAs = async (kind) => {
    engine.pause()
    const [st, memory] = await Promise.all([freshState(), memoryFor(kind)])
    setSaveAs({ ...st, memory, kind })
  }

  const save = async () => {
    if (!editing || busy || (!changes && !montage) || gone.length) return
    if (montage) return state.can_save_new ? openSaveAs('new') : undefined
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

  // Asked in the click that starts a render, where browsers allow it.
  const askToNotify = () => {
    if (notify && typeof Notification !== 'undefined' && Notification.permission === 'default') {
      Notification.requestPermission().catch(() => {})
    }
  }

  /** Follow a job that was just queued. */
  const follow = (started) => {
    if (notify) notifyWhenDone(started.id)
    setJob(started)
    setShowJob(true)
    setView('program')
    announceRender()
  }

  const renderBody = () => {
    const body = { edit: isWhole(edit, tracks, source.duration) ? null : forServer(edit, tracks), encoder: 'auto' }
    if (source.is_hdr) body.tonemap = tonemap
    return body
  }

  const startSaveAs = async (what) => {
    setBusy(true)
    askToNotify()
    try {
      const res = await EditorService.render(id, { ...renderBody(), ...what, output: saveAs.kind })
      setSaveAs(null)
      follow(res.data.render)
    } catch (err) {
      say(err.response?.data?.message || 'It could not be saved. Try again.', { bad: true })
    } finally {
      setBusy(false)
    }
  }

  const startRender = async () => {
    setBusy(true)
    askToNotify()
    try {
      const detailsSaved = detailList.length > 0
      if (detailsSaved) await saveDetails()
      const res = await EditorService.render(id, { ...renderBody(), detailsSaved })
      const started = res.data.render
      setConfirm(null)
      if (!started) {
        say('Nothing to render: the video already plays this edit.')
        return
      }
      follow(started)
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

  const deleteVideo = async () => {
    const gone = await deleteMedia([
      { type: 'video', id, title: details.title || info.title, chatOnly: info.chat_only },
    ])
    if (gone.length === 0) return
    store.set(draftKey(id), null)
    navigate('/videos')
  }

  const copy = (text, done = 'Link copied') =>
    copyToClipboard(text).then(
      () => say(done),
      () => say("Couldn't copy. Your browser blocked it.", { bad: true }),
    )

  const thumbnailFromPlayhead = () => {
    const canvas = engine.capture(outWidth, outHeight)
    if (!canvas) return say('Play or seek the video first.', { bad: true })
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

  useEditorKeys({
    engine,
    editing,
    dialog: Boolean(confirm || saveAs || revertOpen || adding),
    save,
    undo,
    redo,
    jump: jumpSegment,
    markIn,
    markOut,
    addSegment: addFromMarks,
    split: splitAtPlayhead,
    blade: (on) => {
      if (on) setTool('cut')
      setBlade(on)
    },
    remove: () => {
      if (tool === 'text') textId && removeText(textId)
      else if (selection?.kind === 'seg') remove(selection.id)
      else if (selection?.kind === 'tr') setTransition(selection.index, { type: 'cut', duration: 0 })
    },
    move: (dir) => selected && move(selected.i, selected.i + dir),
  })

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
  const videosUsed = keys.filter((k) => k || edit.segments.some((s) => !s.source)).length
  const sub = (montage ? [`${videosUsed} videos`, fmtShort(lay.total), `${outWidth}×${outHeight}`, source.fps && `${Math.round(source.fps)} fps`] : [
    `Original ${fmtShort(source.duration)}`,
    source.width && `${source.width}×${source.height}`,
    source.fps && `${Math.round(source.fps)} fps`,
    source.codec && `${codecName(source.codec)}${source.bit_depth > 8 ? ` ${source.bit_depth}-bit` : ''}`,
    source.is_hdr && (source.hdr_format === 'hlg' ? 'HLG' : 'HDR10'),
    video.uploader && `uploaded by ${video.uploader.username}`,
  ])
    .filter(Boolean)
    .join(' · ')

  const joined = edit.transitions.filter((t) => t.type !== 'cut').length
  const name = info.title || 'Untitled'
  const folder = (video.path || '').split(/[\\/]/).slice(0, -1).pop() || null
  const notifyRow = {
    on: notify,
    blocked: typeof Notification === 'undefined' || Notification.permission === 'denied',
    onChange: (on) => {
      setNotify(on)
      store.set(NOTIFY_PREF, on)
    },
  }
  const est = confirm ? estimate({ edit, tracks, source, state: confirm, tonemap }) : null
  const failEstimates = phase === 'failed' ? { cpu: estimate({ edit, tracks, source, state, tonemap }).cpu } : {}
  const renderFacts = {
    length: lay.total,
    sourceLength: source.duration,
    width: outWidth,
    height: outHeight,
    fps: source.fps,
    madeFrom: isWhole(edit, tracks, source.duration)
      ? 'The whole original'
      : `${edit.segments.length} segment${edit.segments.length === 1 ? '' : 's'}${joined ? `, ${joined} transition${joined === 1 ? '' : 's'}` : ''}${montage ? `, ${videosUsed} videos` : ''}`,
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
          sub: [est.codec, source.width && (isPlainCrop(edit, tracks) ? `${source.width}×${source.height}` : `${outWidth}×${outHeight}`)].filter(Boolean).join(', '),
        },
        confirm.queue > 0
          ? { label: 'Starts', value: `After ${confirm.queue}`, sub: `${confirm.queue} render${confirm.queue === 1 ? '' : 's'} ahead of it` }
          : { label: 'Starts', value: 'Now', sub: 'nothing else queued' },
      ]
    : []

  const selectedClip = selected ? clips[selected.source || ''] : null
  const canMove = selected ? { earlier: selected.i > 0, later: selected.i < edit.segments.length - 1 } : {}
  const moveSelected = (dir) => move(selected.i, selected.i + dir)

  let panel
  if (showingJob && output === 'split')
    panel = (
      <SplitPanel
        job={job}
        source={name}
        segments={job.edit?.segments || edit.segments}
        frameOf={frameOf}
        onWatch={(videoId) => navigate(`/watch/${videoId}`)}
        onStop={cancel}
        stopping={busy}
      />
    )
  else if (showingJob && phase === 'done' && output === 'new')
    panel = (
      <SavedNewPanel
        job={job}
        source={name}
        folder={folder}
        frame={(job.edit && frameOf(job.edit.segments[0])) || getPosterUrl(id, posterKey)}
        onCopy={copy}
      />
    )
  else if (showingJob && phase === 'rendering')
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
  else if (selected && ['cut', 'speed', 'frame'].includes(tool) && selectedClip?.gone)
    panel = <GonePanel item={selected} count={edit.segments.length} color={colors[selected.id]} canMove={canMove} onMove={moveSelected} onDelete={() => remove(selected.id)} />
  else if (tool === 'speed' && selected)
    panel = (
      <SpeedPanel
        item={selected}
        count={edit.segments.length}
        color={colors[selected.id]}
        canMove={canMove}
        onMove={moveSelected}
        fps={selectedClip?.fps}
        total={lay.total}
        onSpeed={(speed) => setSpeed(selected.id, speed)}
        onAudio={(on) => patchSegment(selected.id, { audio: on })}
        onApplyAll={speedForAll}
      />
    )
  else if (tool === 'frame' && selected)
    panel = (
      <FramePanel
        frame={edit.frame}
        own={ownRatio}
        size={outSize}
        item={selected}
        count={edit.segments.length}
        color={colors[selected.id]}
        ratio={ratios[selected.source || ''] || ownRatio}
        picture={frameOf(selected) || selectedClip?.poster}
        montage={montage}
        onFrame={setFrame}
        onFocus={(focus) => setFocus(selected.id, focus)}
        onApplyAll={focusForAll}
      />
    )
  else if (tool === 'text')
    panel = (
      <TextPanel
        texts={texts}
        selected={textId}
        frame={frame}
        undrawable={textImages[textId]?.undrawable || 0}
        onSelect={pickText}
        onAdd={addText}
        onChange={patchText}
        onDelete={removeText}
      />
    )
  else if (tool === 'cut' && selected)
    panel = (
      <SegmentPanel
        before={
          montage && selectedClip ? (
            <a className="fromv" href={`/watch/${selectedClip.id}`} target="_blank" rel="noreferrer">
              <img src={selectedClip.poster} alt="" />
              <span className="grow" style={{ minWidth: 0 }}>
                <small>From</small>
                <b>{selectedClip.title}</b>
              </span>
              <span className="faint" style={{ fontSize: 12.5 }}>
                Open
              </span>
            </a>
          ) : null
        }
        note={montage ? <Note>{montageNote(edit, clips, outSize, source.fps, selected.source ? selectedClip : null)}</Note> : null}
        item={selected}
        count={edit.segments.length}
        color={colors[selected.id]}
        frame={frame}
        canMove={canMove}
        onRename={(name) => patchSegment(selected.id, { name }, `name-${selected.id}`)}
        onTrim={(side, t) => trim(selected.id, side, t)}
        onTrimToPlayhead={(side) => laneTime() !== null && trim(selected.id, side, laneTime())}
        onAudio={(on) => patchSegment(selected.id, { audio: on })}
        onMove={moveSelected}
        onPickTransition={(index) => setSelection({ kind: 'tr', index })}
        onDuplicate={duplicate}
        canDuplicate={edit.segments.length < MAX_SEGMENTS}
        onSplit={() => laneTime() !== null && split(selected.id, laneTime())}
        canSplit={edit.segments.length < MAX_SEGMENTS}
        onDelete={() => remove(selected.id)}
      />
    )
  else if (tool === 'audio') panel = <AudioPanel engine={engine} tracks={tracks} view={edit.audio} solo={solo} onSolo={setSolo} onChange={setAudio} montage={montage ? name : null} />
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
        commentsOff={details.commentsOff}
        onCommentsOff={(off) => setDetails((d) => ({ ...d, commentsOff: off }))}
        linksOnly={Boolean(info.links_only)}
        tracks={tracks}
        audioTracksAllowed={state?.viewer_tracks_allowed !== false}
        viewerTracks={details.viewerTracks}
        onViewerTracks={(viewerTracks) => setDetails((d) => ({ ...d, viewerTracks }))}
        mixed={!isPlainCrop(edit, tracks)}
        montage={isMontage(edit)}
        keepsTracks={!isMontage(edit) && Boolean(edit.audio?.keep_originals)}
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
        onDelete={deleteVideo}
      />
    )

  const showTexts = texts.length > 0 || (editing && tool === 'text')
  const timelineSummary = (
    <span className="sum">
      Edit <b className="tc">{fmt(lay.total)}</b> from {montage ? `${videosUsed} videos` : fmtShort(source.duration)}
      <i className="dot">·</i>
      {edit.segments.length} segment{edit.segments.length === 1 ? '' : 's'}
      <i className="dot">·</i>
      {joined} transition{joined === 1 ? '' : 's'}
    </span>
  )

  // How far into the edit the render has got, for the cards in the Edit lane.
  const renderStep = phase === 'rendering' ? job.steps.find((s) => s.key === 'render') : null
  const renderedSeconds = !renderStep ? 0 : renderStep.status === 'done' ? lay.total : renderStep.status === 'running' ? job.progress?.seconds || 0 : 0

  return (
    <div className="ed">
      <TopBar
        poster={getPosterUrl(id, posterKey)}
        title={montage ? 'Untitled montage' : details.title || info.title || 'Untitled'}
        sub={sub}
        phase={phase}
        output={output}
        job={job}
        changes={changes}
        canUndo={editing && hist.past.length > 0}
        canRedo={editing && hist.future.length > 0}
        hasEdit={hasEdit}
        busy={busy}
        onBack={goBack}
        onUndo={undo}
        onRedo={redo}
        onDiscard={discard}
        onShowJob={() => setShowJob(true)}
        onKeepEditing={leaveJob}
        onRevert={() => setRevertOpen(true)}
        onRetry={() => retry(job.encoder || 'auto')}
        onGo={navigate}
        videoId={id}
        save={
          <SaveMenu
            label={montage ? 'Save as new' : mediaChanged ? 'Save & render' : 'Save'}
            canSave={montage ? Boolean(state.can_save_new) : changes > 0}
            canSaveNew={Boolean(state.can_save_new)}
            segments={edit.segments.length}
            montage={montage}
            broken={gone.length > 0}
            busy={busy}
            onSave={save}
            onSaveNew={() => openSaveAs('new')}
            onSplit={() => openSaveAs('split')}
          />
        }
      />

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
            aspect={viewerMode === 'source' ? ratios[lane] || ownRatio : cropping || compareOn ? ratios[shown] || ownRatio : outWidth / outHeight}
            direct={Object.values(clips).some((c) => c.remote)}
            gone={gone.length ? clips : null}
            chip={cropping ? edit.frame.shape : null}
            over={
              cropping ? (
                <CropLayer
                  engine={engine}
                  lay={lay}
                  ratios={ratios}
                  ratio={outWidth / outHeight}
                  onFocus={(segId, focus) => {
                    if (selection?.id !== segId) setSelection({ kind: 'seg', id: segId })
                    setFocus(segId, focus)
                  }}
                />
              ) : framed && texts.length ? (
                <TextLayer
                  engine={engine}
                  texts={texts}
                  images={textImages}
                  size={outSize}
                  selected={editing && tool === 'text' ? textId : null}
                  editable={editing && tool === 'text'}
                  onSelect={setTextId}
                  onChange={patchText}
                />
              ) : null
            }
            lay={lay}
            colors={colors}
            mode={viewerMode}
            phase={phase}
            renderNote={output === 'replace' ? 'Previewing your edit. Viewers see the previous version until the render finishes.' : montage ? 'Previewing your montage. The videos it’s made from stay as they are.' : `Previewing your edit. “${name}” stays as it is.`}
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

          <section className="e-tl" aria-label="Timeline" style={{ height: 318 + (montage ? 38 : 0) + (showTexts ? 28 : 0) }}>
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
              <Icon d={P.minus} size={18} style={{ color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))' }} />
              <input className="zoom" type="range" min="1" max="10" step="0.5" value={zoom} onChange={(e) => setZoom(Number(e.target.value))} aria-label="Timeline zoom" />
              <Icon d={P.plus} size={18} style={{ color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))' }} />
            </div>
            <Timeline
              engine={engine}
              duration={laneLength}
              source={lane}
              sources={keys}
              clips={clips}
              strips={strips}
              texts={texts}
              textSelected={editing && tool === 'text' ? textId : null}
              showTexts={showTexts}
              onText={pickText}
              onTextChange={patchText}
              onSource={(key) => {
                if (clips[key]?.gone) return setSelection({ kind: 'seg', id: edit.segments.find((s) => s.source === key).id })
                setShown(key)
                if (viewerMode === 'source') engine.seek(0)
              }}
              onAddClips={() => {
                engine.pause()
                setAdding(true)
              }}
              canAddClips={editing && Boolean(state.can_save_new) && edit.segments.length < MAX_SEGMENTS}
              edit={edit}
              lay={lay}
              colors={colors}
              cells={strips[lane] || []}
              peaks={peaks}
              trackPeaks={trackPeaks}
              tracks={tracks.map((t) => ({ ...t, db: edit.audio?.tracks?.find((x) => x.index === t.index)?.db ?? 0 }))}
              trackAudible={(index) => {
                const a = edit.audio
                if (!a) return true
                if (a.mode === 'one') return a.one === index
                return solo !== null ? solo === index : a.tracks.find((t) => t.index === index)?.on !== false
              }}
              tool={editing && !lane ? tool : null}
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
                // Clicking a segment also moves the playhead, which every tool has a use for (Details
                // picks the thumbnail with it), so the tool stays. A transition is only the Cut tool's.
                if (sel.kind === 'tr') setTool('cut')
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
          memory={confirm.memory}
          notify={notifyRow}
          onCancel={() => setConfirm(null)}
          onRender={startRender}
          busy={busy}
        />
      )}

      {saveAs?.kind === 'new' && (
        <SaveNewDialog
          source={name}
          title={details.title.trim() || name}
          videos={montage ? videosUsed : null}
          isPrivate={details.private}
          game={savedDetails.game}
          tags={savedDetails.tags}
          folder={folder}
          // Its copies and SDR version are made after it is in the library.
          est={estimate({ edit, tracks, source, state: { ...saveAs, heights: [] }, tonemap: null })}
          plain={isPlainCrop(edit, tracks)}
          length={lay.total}
          sourceLength={source.duration}
          room={saveAs.room}
          memory={saveAs.memory}
          notify={notifyRow}
          busy={busy}
          onCancel={() => setSaveAs(null)}
          onSave={startSaveAs}
        />
      )}
      {saveAs?.kind === 'split' && (
        <SaveSplitDialog
          videoId={id}
          source={name}
          title={details.title.trim() || name}
          segments={edit.segments}
          sizes={edit.segments.map((s) => estimate({ edit: { ...edit, segments: [s], transitions: [] }, tracks, source, state: saveAs, tonemap: null }).size)}
          colors={colors}
          frameOf={frameOf}
          montage={montage}
          game={savedDetails.game}
          tags={savedDetails.tags}
          room={saveAs.room}
          memory={saveAs.memory}
          notify={notifyRow}
          busy={busy}
          onCancel={() => setSaveAs(null)}
          onSave={startSaveAs}
        />
      )}

      {adding && <AddClips videoId={id} segments={edit.segments.length} onClose={() => setAdding(false)} onAdd={addClips} />}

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
