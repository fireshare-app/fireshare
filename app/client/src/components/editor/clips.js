import React from 'react'
import EditorService from '../../services/EditorService'
import { getPosterUrl, getVideoSources } from '../../common/utils'
import { previewOptions } from './editorText'
import { loadFilmstrip } from './media'

// The other videos a montage takes segments from, and what the editor knows of each.

const facts = (id, { video, source, editable }, preview) => {
  const info = video.info || {}
  // One you may edit plays from the copy or original picked for the preview; any other
  // from what viewers get, whose times are the ones its segments are in.
  const options = editable ? previewOptions(id, video) : []
  const shown = getVideoSources(id, info, video.extension).filter((s) => !s.hls)
  const url = editable
    ? (options.find((o) => o.key === preview) || options[0])?.url
    : (shown.find((s) => s.variant === 'sdr') || shown.find((s) => s.selected) || shown[0])?.src
  return {
    id,
    title: info.title || 'Untitled',
    editable,
    url,
    duration: source.duration,
    width: source.width || 1920,
    height: source.height || 1080,
    fps: source.fps,
    size: source.size,
    is_hdr: source.is_hdr,
    remote: source.remote,
    poster: getPosterUrl(id),
  }
}

/** {id: what is known of it} for these videos: {id, title: 'Deleted video', gone: true}
 * for one that isn't in the library any more, nothing for one still being asked for. */
export const useClips = (ids, preview) => {
  const [answers, setAnswers] = React.useState({})
  const asked = React.useRef(new Set())
  const key = ids.join()
  React.useEffect(() => {
    for (const id of key ? key.split(',') : []) {
      if (asked.current.has(id)) continue
      asked.current.add(id)
      EditorService.getClipSource(id)
        .then((res) => setAnswers((a) => ({ ...a, [id]: res.data })))
        .catch((err) => {
          if (err.response?.status === 404) setAnswers((a) => ({ ...a, [id]: null }))
          else asked.current.delete(id) // asked again when the edit next changes
        })
    }
  }, [key])
  return React.useMemo(
    () =>
      Object.fromEntries(
        Object.entries(answers).map(([id, a]) => [id, a ? facts(id, a, preview) : { id, title: 'Deleted video', gone: true, duration: 0, width: 1920, height: 1080 }]),
      ),
    [answers, preview],
  )
}

/** What load(id) gives for each of these videos, each asked for once: {id: result}. */
const useEach = (ids, load) => {
  const [loaded, setLoaded] = React.useState({})
  const asked = React.useRef(new Set())
  const alive = React.useRef(true)
  React.useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])
  const key = ids.join()
  React.useEffect(() => {
    for (const id of key.split(',').filter(Boolean)) {
      if (asked.current.has(id)) continue
      asked.current.add(id)
      load(id).then(
        (result) => alive.current && setLoaded((s) => ({ ...s, [id]: result })),
        () => {},
      )
    }
  }, [key, load])
  return loaded
}

const loadCells = (id) => loadFilmstrip(id)
const loadPeaks = (id) => EditorService.getPeaks(id).then((res) => res.data.peaks)

/** The filmstrip's cells of each of these videos: {id: [image url, ...]}. */
export const useFilmstrips = (ids) => useEach(ids, loadCells)

/** Loudness peaks (0 to 1) across each of these videos: {id: [peak, ...]}. */
export const usePeaks = (ids) => useEach(ids, loadPeaks)
