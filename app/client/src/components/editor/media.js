import React from 'react'
import { getUrl } from '../../common/utils'
import EditorService from '../../services/EditorService'

/** The engine's state ({t, playing, source, raw, itemId, ...}), kept current as it plays. */
export const useEngine = (engine) => {
  const [state, setState] = React.useState(() => engine.snapshot())
  React.useEffect(() => engine.subscribe(setState), [engine])
  return state
}

/** The original's frames from /filmstrip, cut into one image each: [] until loaded. */
export const useFilmstrip = (videoId, frames = 40) => {
  const [cells, setCells] = React.useState([])
  React.useEffect(() => {
    let cancelled = false
    const img = new Image()
    img.onload = () => {
      if (cancelled) return
      const w = img.naturalWidth / frames
      const h = img.naturalHeight
      const canvas = document.createElement('canvas')
      canvas.width = Math.round(w)
      canvas.height = h
      const ctx = canvas.getContext('2d')
      const out = []
      for (let i = 0; i < frames; i += 1) {
        ctx.drawImage(img, i * w, 0, w, h, 0, 0, canvas.width, h)
        out.push(canvas.toDataURL('image/jpeg', 0.8))
      }
      setCells(out)
    }
    img.src = `${getUrl()}/api/video/${videoId}/filmstrip`
    return () => {
      cancelled = true
    }
  }, [videoId, frames])
  return cells
}

/** The frame cell for source time t of a video `duration` long. */
export const cellAt = (cells, t, duration) =>
  cells.length ? cells[Math.min(cells.length - 1, Math.max(0, Math.floor((t / Math.max(duration, 0.001)) * cells.length)))] : null

/** Loudness peaks (0 to 1) of the original, or of each of its audio tracks. */
export const usePeaks = (videoId, trackCount) => {
  const [peaks, setPeaks] = React.useState({ main: null, tracks: [] })
  React.useEffect(() => {
    let cancelled = false
    EditorService.getPeaks(videoId)
      .then((res) => !cancelled && setPeaks((p) => ({ ...p, main: res.data.peaks })))
      .catch(() => {})
    if (trackCount > 1) {
      Promise.all(
        Array.from({ length: trackCount }, (_, n) =>
          EditorService.getPeaks(videoId, n)
            .then((res) => res.data.peaks)
            .catch(() => null),
        ),
      ).then((tracks) => !cancelled && setPeaks((p) => ({ ...p, tracks })))
    }
    return () => {
      cancelled = true
    }
  }, [videoId, trackCount])
  return peaks
}

/** The width of an element in px, kept current. */
export const useWidth = (ref) => {
  const [width, setWidth] = React.useState(0)
  React.useLayoutEffect(() => {
    const el = ref.current
    if (!el) return undefined
    const ro = new ResizeObserver(() => setWidth(el.clientWidth))
    ro.observe(el)
    setWidth(el.clientWidth)
    return () => ro.disconnect()
  }, [ref])
  return width
}

/**
 * A waveform drawn as bars, as the mocks draw it: `peaks` across the lane's whole
 * length, each bar coloured by colorAt(fraction along the lane), heightOf(peak,
 * inside) its height in px. Drawn on a canvas, since a zoomed lane would otherwise be
 * thousands of elements.
 */
export const WaveCanvas = ({ peaks, height, colorAt, heightOf, className, style, children }) => {
  const ref = React.useRef(null)
  const width = useWidth(ref)
  React.useEffect(() => {
    const canvas = ref.current?.querySelector('canvas')
    if (!canvas || !width) return
    const dpr = window.devicePixelRatio || 1
    const cssWidth = width
    const scale = Math.min(dpr, 8192 / Math.max(cssWidth, 1))
    canvas.width = Math.max(1, Math.round(cssWidth * scale))
    canvas.height = Math.round(height * dpr)
    const ctx = canvas.getContext('2d')
    ctx.setTransform(scale, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, cssWidth, height)
    if (!peaks || !peaks.length) return
    const bars = Math.max(1, Math.floor(cssWidth / 3))
    const step = cssWidth / bars
    for (let b = 0; b < bars; b += 1) {
      const from = Math.floor((b / bars) * peaks.length)
      const to = Math.max(from + 1, Math.floor(((b + 1) / bars) * peaks.length))
      let v = 0
      for (let i = from; i < to && i < peaks.length; i += 1) v = Math.max(v, peaks[i])
      const frac = (b + 0.5) / bars
      const [color, inside] = colorAt(frac)
      const h = Math.min(height, heightOf(v, inside))
      ctx.fillStyle = color
      const x = b * step + 1
      const w = Math.max(1, step - 1)
      ctx.beginPath()
      if (ctx.roundRect) ctx.roundRect(x, height - h, w, h, [1, 1, 0, 0])
      else ctx.rect(x, height - h, w, h)
      ctx.fill()
    }
  }, [peaks, width, height, colorAt, heightOf])
  return (
    <div ref={ref} className={className} style={style}>
      <canvas style={{ position: 'absolute', inset: 0, width: '100%', height: '100%' }} />
      {children}
    </div>
  )
}
