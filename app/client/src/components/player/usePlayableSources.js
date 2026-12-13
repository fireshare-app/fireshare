import { useEffect, useState } from 'react'
import { MoviElement } from 'movi-player/element/slim'

// How long to wait for the answer before starting on the source anyway. The check
// normally answers in a few milliseconds; the player is held back until it does, so a
// browser that never answers must not leave it blank.
const ASSESS_TIMEOUT_MS = 1500

// MoviPlayer's own judgement, the same one it acts on when it picks a rendition, so the
// answer and the player cannot disagree. It asks WebCodecs, which is what MoviPlayer
// decodes with, not the <video> element: Firefox plays HEVC through WebCodecs where its
// <video> refuses it.
const assess = (media) =>
  Promise.race([
    MoviElement.canPlaySmoothly(media),
    new Promise((_, reject) => setTimeout(() => reject(new Error('canPlaySmoothly timed out')), ASSESS_TIMEOUT_MS)),
  ])

/**
 * The index of the source to start on: the best quality, no higher than the one
 * already selected, that this device can decode in hardware, else the best of those
 * it can decode smoothly at all, else the one already selected. The selected one is
 * the source unless an admin set a lower default quality, which this never goes
 * above.
 *
 * The source can be something a transcode never is, such as 3440x1440 AV1 at 60 fps.
 * A browser without an AV1 decoder in hardware falls back to software, which may not
 * keep up. getVideoSources lists the source first and the transcodes from 1080p down,
 * so the first match is the best one. On a device with no hardware decoding at all
 * nothing is power efficient, and the source is kept.
 *
 * With `preferHardware` off (an admin turned off ui_config's hardware_decode_fallback)
 * the selected source is kept whenever the device can play it at all, software
 * decoding included, and only one it cannot play moves down to the best one it can.
 *
 * This only decides where a fixed quality starts. On Auto quality MoviPlayer makes the
 * same check itself, against the measured link as well.
 */
const pickStartingIndex = async (sources, preferHardware) => {
  const selected = Math.max(0, sources.findIndex((s) => s.selected))
  const results = await Promise.allSettled(
    sources.map((s, i) => (i >= selected && s.media ? assess(s.media) : Promise.reject())),
  )
  const info = results.map((r) => (r.status === 'fulfilled' ? r.value : null))

  if (!preferHardware) {
    // A source with no description, or no answer in time, is assumed playable.
    if (info[selected]?.playable !== false) return selected
    const playable = info.findIndex((r) => r?.playable)
    return playable >= 0 ? playable : selected
  }

  const hardware = info.findIndex((r) => r?.playable && r.smooth && r.powerEfficient)
  if (hardware >= 0) return hardware
  const smooth = info.findIndex((r) => r?.playable && r.smooth)
  if (smooth >= 0) return smooth
  return selected
}

/**
 * The player's sources with `selected` moved to the one this device will actually
 * play well, or null while that is being worked out.
 *
 * Returns the sources unchanged, without waiting, whenever there is nothing to
 * decide: one source, or no codec known for the selected one.
 *
 * `preferHardware` is ui_config's hardware_decode_fallback; see pickStartingIndex.
 */
const usePlayableSources = (sources, { preferHardware = true } = {}) => {
  const key = sources?.map((s) => s.src).join('\n') || ''
  const decisionKey = `${preferHardware}\n${key}`
  const selectedMedia = sources?.find((s) => s.selected)?.media
  const needsCheck = Boolean(sources?.length > 1 && selectedMedia)
  const [decision, setDecision] = useState({ key: null, index: null })

  useEffect(() => {
    if (!needsCheck) return
    let cancelled = false
    pickStartingIndex(sources, preferHardware)
      .catch(() => Math.max(0, sources.findIndex((s) => s.selected)))
      .then((index) => {
        if (!cancelled) setDecision({ key: decisionKey, index })
      })
    return () => {
      cancelled = true
    }
    // `decisionKey` stands in for `sources`: the parent builds a new array on every
    // render, and asking again for the same URLs would only repeat the same answer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [decisionKey, needsCheck])

  if (!needsCheck) return sources
  if (decision.key !== decisionKey) return null
  return sources.map((s, i) => ({ ...s, selected: i === decision.index }))
}

export default usePlayableSources
