import React, { useEffect, useMemo, useRef, useState } from 'react'
import { MoviPlayer, MoviSource } from 'movi-player/react/slim'
import wasmUrl from 'movi-player/movi.wasm?url'
import usePlayableSources from './usePlayableSources'
import { rememberSourceChoice } from '../../common/utils'

// A saved position is only resumed from inside this window of the video: near the
// start there is nothing to skip, and near the end the viewer has finished it.
const RESUME_MIN_SECONDS = 10
const RESUME_MAX_FRACTION = 0.9

// How often , and . may step a frame while held down (ms).
const FRAME_STEP_INTERVAL_MS = 150

// The accent the player paints its scrubber, switches and focus rings with. White, as
// everywhere else on the navy theme.
const THEME_COLOR = '#ffffff'

/*
 * Auto quality.
 *
 * MoviPlayer keeps "is the viewer on Auto" in localStorage under its own key, and reads
 * it when a player starts. On Auto it opens on the quality the measured link carries,
 * never above what this device decodes smoothly, and steps down (and back up) in place
 * as the link changes; it also steps down when a rendition fails to decode or load.
 * On a fixed quality it stays where it was put.
 *
 * Fireshare decides the default: Auto, unless an admin set a starting quality that this
 * video has (getVideoSources marks that source `pinned`), in which case it starts there.
 * Once the viewer picks Auto or a quality in the menu, that choice is theirs and is
 * kept in Fireshare's own key, so a default is never mistaken for a choice and a
 * choice is never overwritten by a default.
 */
const MOVI_AUTO_KEY = 'movi:quality-auto'
const VIEWER_AUTO_KEY = 'fireshare_quality_auto'

const readKey = (key) => {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

const writeKey = (key, value) => {
  try {
    localStorage.setItem(key, value)
  } catch {}
}

const isMode = (value) => value === '1' || value === '0'

/** Set the player's Auto preference for a player about to start; returns what was set. */
const applyQualityMode = (pinned) => {
  const viewer = readKey(VIEWER_AUTO_KEY)
  const value = isMode(viewer) ? viewer : pinned ? '0' : '1'
  writeKey(MOVI_AUTO_KEY, value)
  return value
}

/** Keep the viewer's own pick when the player's preference moved off what was set. */
const noteViewerQualityMode = (written) => {
  const now = readKey(MOVI_AUTO_KEY)
  if (isMode(now) && now !== written) writeKey(VIEWER_AUTO_KEY, now)
}

/*
 * Frame capture, for "use this frame as the thumbnail".
 *
 * The decoded frame is the video at its own size with no letterbox. An HDR frame drawn
 * straight onto a 2D canvas is converted crudely, though, so for HDR the picture the
 * player drew (already tone mapped) is taken instead. A WebGL canvas can read back
 * black on some GPUs after showing a hardware-decoded frame, so whichever comes back
 * blank gives way to the other.
 */
const drawToCanvas = (source, width, height) => {
  if (!source || !width || !height) return null
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  if (!ctx) return null
  ctx.drawImage(source, 0, 0, width, height)
  return canvas
}

const isBlank = (canvas) => {
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  const step = Math.max(1, Math.floor(Math.min(canvas.width, canvas.height) / 16))
  for (let y = step; y < canvas.height; y += step) {
    for (let x = step; x < canvas.width; x += step) {
      const [r, g, b] = ctx.getImageData(x, y, 1, 1).data
      if (r > 8 || g > 8 || b > 8) return false
    }
  }
  return true
}

const fromDecodedFrame = (el) => {
  const frame = el.player?.getCurrentVideoFrame?.()
  if (!frame) return null
  const isElement = frame instanceof HTMLVideoElement
  const width = isElement ? frame.videoWidth : frame.displayWidth
  const height = isElement ? frame.videoHeight : frame.displayHeight
  try {
    return drawToCanvas(frame, width, height)
  } catch {
    return null
  }
}

const fromPlayerCanvas = (el) => {
  const gl = el.getCanvas?.()
  try {
    return drawToCanvas(gl, gl?.width, gl?.height)
  } catch {
    return null
  }
}

const captureFrame = async (el) => {
  if (!el?.player) return null
  const attempts = el.isHDRContent ? [fromPlayerCanvas, fromDecodedFrame] : [fromDecodedFrame, fromPlayerCanvas]
  for (const attempt of attempts) {
    const canvas = attempt(el)
    if (canvas && !isBlank(canvas)) {
      return new Promise((resolve) => canvas.toBlob(resolve, 'image/webp'))
    }
  }
  return null
}

const isTyping = () => {
  const active = document.activeElement
  const tag = active?.tagName?.toLowerCase()
  return tag === 'input' || tag === 'textarea' || tag === 'select' || Boolean(active?.isContentEditable)
}

// The HDR button that switches a tone-mapped video between its HDR original and its SDR
// copy, drawn like the player's own HDR pill, which it stands in for.
const VARIANT_CONTROL_ID = 'fireshare-hdr'

const hdrPill = () => {
  const pill = document.createElement('span')
  pill.textContent = 'HDR'
  pill.style.cssText =
    'font-weight:650;font-size:13px;letter-spacing:.08em;padding:4px 9px;border:1.65px solid currentColor;border-radius:7px;line-height:1;'
  return pill
}

const PlayerWithSources = ({
  sources,
  variant,
  onSwitchVariant,
  resume,
  poster,
  autoplay = false,
  playsinline = false,
  onTimeUpdate,
  onReady,
  startTime,
  className,
  style,
}) => {
  const elRef = useRef(null)
  const onTimeUpdateRef = useRef(onTimeUpdate)
  onTimeUpdateRef.current = onTimeUpdate
  const onReadyRef = useRef(onReady)
  onReadyRef.current = onReady
  const onSwitchVariantRef = useRef(onSwitchVariant)
  onSwitchVariantRef.current = onSwitchVariant

  // The start position is taken once, when the player mounts. Callers read it from the
  // saved progress on every render, and the player rewrites that progress the moment it
  // starts (at 0) and every few seconds after.
  const [initialStartTime] = useState(startTime)

  // Before the element connects, since that is when it reads the preference.
  const pinned = sources.some((s) => s.pinned)
  const [qualityMode] = useState(() => applyQualityMode(pinned))

  // --- wiring that lives as long as the element ---------------------------------
  useEffect(() => {
    const el = elRef.current
    if (!el) return

    const handleTimeUpdate = () => onTimeUpdateRef.current?.({ playedSeconds: el.currentTime || 0 })
    const handleQualityChange = () => noteViewerQualityMode(qualityMode)

    el.addEventListener('timeupdate', handleTimeUpdate)
    el.addEventListener('qualitychange', handleQualityChange)

    onReadyRef.current?.({
      currentTime: () => el.currentTime || 0,
      duration: () => el.duration || 0,
      paused: () => el.paused ?? true,
      play: () => el.play?.()?.catch?.(() => {}),
      pause: () => el.pause?.(),
      seek: (time) => {
        el.currentTime = time
      },
      el: () => el,
      captureFrame: () => captureFrame(el),
    })

    return () => {
      el.removeEventListener('timeupdate', handleTimeUpdate)
      el.removeEventListener('qualitychange', handleQualityChange)
      // Picking Auto in the menu changes the preference without an event.
      noteViewerQualityMode(qualityMode)
    }
  }, [qualityMode])

  // --- HDR original / SDR copy ---------------------------------------------------
  useEffect(() => {
    const el = elRef.current
    if (!el || !variant || typeof el.addControl !== 'function') return
    el.addControl({
      id: VARIANT_CONTROL_ID,
      label: 'HDR',
      title:
        variant === 'hdr'
          ? 'Playing the HDR original. Switch to the SDR copy'
          : 'Playing the SDR copy. Switch to the HDR original',
      icon: hdrPill(),
      toggle: true,
      active: variant === 'hdr',
      placement: 'both',
      before: ['quality', 'settings'],
      onSelect: (on) => {
        onSwitchVariantRef.current?.(on ? 'hdr' : 'sdr', {
          time: el.currentTime || 0,
          playing: !el.paused,
        })
      },
    })
    return () => el.removeControl?.(VARIANT_CONTROL_ID)
  }, [variant])

  // --- where playback starts -------------------------------------------------------
  // Either the saved position, inside the window where resuming makes sense, or (after
  // the HDR button rebuilt the player) exactly where the last one was.
  useEffect(() => {
    const el = elRef.current
    const target = resume ? resume.time : initialStartTime
    if (!el || !target) return
    let applied = false
    const apply = () => {
      if (applied) return
      applied = true
      const duration = el.duration
      if (
        !resume &&
        duration > 0 &&
        (initialStartTime < RESUME_MIN_SECONDS || initialStartTime / duration > RESUME_MAX_FRACTION)
      ) {
        return
      }
      el.currentTime = duration > 0 ? Math.min(target, duration) : target
    }
    if (el.readyState >= 1 && el.duration > 0) apply()
    else el.addEventListener('loadedmetadata', apply, { once: true })
    return () => el.removeEventListener('loadedmetadata', apply)
    // Mount only: see initialStartTime.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // --- page-wide keys ---------------------------------------------------------------
  // The player's own hotkeys only work while it has focus. Space plays and pauses from
  // anywhere on the page, as it did before; , and . step one frame, which the player
  // has no key for (its frame step is Ctrl+arrow).
  useEffect(() => {
    let lastStepAt = 0
    const handleKeyDown = (e) => {
      const el = elRef.current
      if (!el || isTyping() || e.ctrlKey || e.metaKey || e.altKey) return

      if (e.code === 'Space' || e.key === ' ') {
        if (e.composedPath().includes(el)) return // the player handles its own
        e.preventDefault()
        if (el.paused) el.play()?.catch?.(() => {})
        else el.pause()
        return
      }

      if (e.key !== ',' && e.key !== '.') return
      e.preventDefault()
      const now = Date.now()
      if (now - lastStepAt < FRAME_STEP_INTERVAL_MS) return
      lastStepAt = now
      const fps = el.player?.getVideoTracks?.()?.[0]?.frameRate || 30
      if (!el.paused) el.pause()
      const next = el.currentTime + (e.key === '.' ? 1 / fps : -1 / fps)
      el.currentTime = Math.min(Math.max(next, 0), el.duration || 0)
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [])

  return (
    <MoviPlayer
      ref={elRef}
      className={className}
      style={{
        display: 'block',
        width: '100%',
        height: '100%',
        maxWidth: '100%',
        backgroundColor: '#000',
        ...style,
      }}
      wasmurl={wasmUrl}
      controls
      autoplay={autoplay || Boolean(resume?.playing)}
      playsinline={playsinline}
      preload="auto"
      poster={resume ? undefined : poster || undefined}
      themecolor={THEME_COLOR}
      // The player's own HDR button turns HDR rendering of the file on and off. A video
      // with an SDR copy has the button above instead, so it gets one HDR button, not two.
      controlslist={variant ? 'nohdr' : undefined}
      // A source MoviPlayer cannot open itself is handed to the browser's own <video>,
      // in the same controls, rather than ending on an error.
      fallback="native"
    >
      {sources.map((s) => (
        <MoviSource
          key={s.src}
          src={s.src}
          type={s.type}
          label={s.label}
          height={s.height || undefined}
          bandwidth={s.bitrate || undefined}
          codec={s.media?.codec}
          badge={s.hdr ? 'HDR' : undefined}
          default={Boolean(s.selected)}
        />
      ))}
    </MoviPlayer>
  )
}

/**
 * The quality ladder MoviPlayer is given, and which Source variant is in it.
 *
 * A tone-mapped video has two sources at the same size: the HDR original and the SDR
 * copy. MoviPlayer's Auto quality ranks a ladder by bitrate alone and climbs and drops
 * one rung at a time, so with both in it Auto would swap HDR for SDR on its way
 * between 1080p and the source. Only one of them goes in, and the HDR button switches.
 * It starts on the one usePlayableSources started on, or on the first listed (the one
 * this display should get) when that was a transcode, or on the one the HDR button
 * switched to.
 */
const buildLadder = (sources, chosen) => {
  const hdr = sources.find((s) => s.variant === 'hdr')
  const sdr = sources.find((s) => s.variant === 'sdr')
  if (!hdr || !sdr) return { ladder: sources, variant: null }

  const selected = sources.find((s) => s.selected)
  const variant = chosen || (selected?.variant ?? sources.find((s) => s.variant).variant)
  const keep = variant === 'hdr' ? hdr : sdr
  // The HDR button always lands on the variant it switched to.
  const startsOnSource = Boolean(chosen) || !selected || Boolean(selected.variant)
  const ladder = sources
    .filter((s) => !s.variant || s === keep)
    .map((s) => ({ ...s, selected: startsOnSource ? s === keep : s.selected }))
  return { ladder, variant }
}

/**
 * The video player: MoviPlayer, which demuxes with FFmpeg (WebAssembly), decodes with
 * WebCodecs and draws to a canvas, so HDR plays correctly in every browser, including
 * Firefox, where the native <video> showed it flat and grey.
 *
 * Props match the old Video.js player's so callers did not change: `sources` from
 * getVideoSources, `onReady` receives a small API (currentTime, duration, paused,
 * play, pause, seek, el, captureFrame), `onTimeUpdate` receives { playedSeconds }.
 *
 * Mounts once the starting source is settled, so a source this device cannot play
 * smoothly is never loaded just to be switched away from. `hardwareFallback` is
 * ui_config's hardware_decode_fallback (see usePlayableSources). A new list of sources
 * mounts a new element: MoviPlayer reads its <source> children when it connects.
 */
// `fill` and `fluid` were Video.js layout modes; this player always fills its box.
// eslint-disable-next-line no-unused-vars
const MoviVideoPlayer = ({ sources, hardwareFallback = true, fill, fluid, controls, ...props }) => {
  const playable = usePlayableSources(sources, { preferHardware: hardwareFallback })
  // The variant the viewer switched to with the HDR button, and where they were.
  const [switched, setSwitched] = useState({ variant: null, resume: null })

  const { ladder, variant } = useMemo(
    () => (playable ? buildLadder(playable, switched.variant) : { ladder: null, variant: null }),
    [playable, switched.variant],
  )
  const key = useMemo(() => (ladder ? ladder.map((s) => `${s.selected ? '*' : ''}${s.src}`).join('\n') : ''), [ladder])

  if (!ladder?.length) return null
  return (
    <PlayerWithSources
      key={key}
      sources={ladder}
      variant={variant}
      resume={switched.resume}
      onSwitchVariant={(next, resume) => {
        // The viewer's word on HDR versus SDR for this device, for the next video too.
        rememberSourceChoice({ variant: next })
        setSwitched({ variant: next, resume })
      }}
      {...props}
    />
  )
}

export default MoviVideoPlayer
