import React from 'react'

import { getServedBy, getUrl } from '../../common/utils'
import { ShareService } from '../../services'

const ASK_AGAIN_MS = 1000
const NOTE_MS = 6000

/** What the server calls the file a source plays. A stream made as it is watched has none:
 * its picture comes from the whole file then. */
const qualityOf = (source) => (source.variant === 'sdr' ? 'sdr' : /^\d+p$/.test(source.label) ? source.label : 'source')

const trackUrl = (videoId, name) =>
  getServedBy() === 'nginx'
    ? `${getUrl()}/_content/audio-track/${videoId}/${name}`
    : `${getUrl()}/api/video/${videoId}/audio-track/${name}`

/**
 * Playing a video with another of its audio tracks. Browsers can't change tracks inside a
 * file, so each is a copy of the same picture with that track, which the server makes the
 * first time someone picks it. What was playing plays on until the copy is ready.
 *
 * `audio` is { videoId, tracks } (tracks from the video's info), or undefined for a player
 * with nothing to choose. Returns the track that plays, its file for the source being
 * played if it has one of its own, what to tell the viewer, and `play(track, index)`, which
 * calls `onReady(index, src)` once that track can play with the picture of sources[index].
 */
export default function useAudioTrack(audio, sources, onReady) {
  const tracks = audio?.tracks?.length > 1 ? audio.tracks : null
  const videoId = audio?.videoId
  const first = tracks?.find((t) => t.default)?.index
  const [playing, setPlaying] = React.useState({ track: first, src: null })
  const [note, setNote] = React.useState(null)
  const asking = React.useRef(0)
  const timer = React.useRef(0)
  const latest = React.useRef()
  latest.current = { sources, onReady, playing, tracks }

  const stop = React.useCallback(() => {
    asking.current += 1
    clearTimeout(timer.current)
  }, [])

  // Another video: its own first track.
  React.useEffect(() => {
    setPlaying({ track: first, src: null })
    setNote(null)
    return stop
  }, [videoId, first, stop])

  const fail = React.useCallback((track, still) => {
    const name = (index) => latest.current.tracks?.find((t) => t.index === index)?.name
    setNote({ text: `The ${name(track)} track couldn’t be played. Still on ${name(still)}.` })
    timer.current = setTimeout(() => setNote(null), NOTE_MS)
  }, [])

  const play = React.useCallback(
    (track, index) => {
      const { sources: all, tracks: offered } = latest.current
      stop()
      setNote(null)
      const chosen = offered?.find((t) => t.index === track)
      if (!chosen) return
      if (chosen.default) {
        setPlaying({ track, src: null })
        latest.current.onReady(index, all[index].src)
        return
      }
      const mine = asking.current
      const at = all[index]?.hls
        ? Math.max(
            0,
            all.findIndex((s) => !s.hls),
          )
        : index
      const again = async () => {
        let answer = null
        try {
          answer = (await ShareService.askAudioTrack(videoId, track, qualityOf(all[at]))).data
        } catch {}
        if (mine !== asking.current) return
        if (answer?.state === 'making') {
          setNote({ text: `Getting the ${chosen.name} track ready`, busy: true })
          timer.current = setTimeout(again, ASK_AGAIN_MS)
        } else if (answer?.state === 'ready') {
          const src = trackUrl(videoId, answer.name)
          setNote(null)
          setPlaying({ track, src })
          latest.current.onReady(at, src)
        } else fail(track, latest.current.playing.track)
      }
      again()
    },
    [videoId, stop, fail],
  )

  /** The copy that was playing no longer does: back to the track the file has. */
  const giveUp = React.useCallback(
    (index) => {
      const lost = latest.current.playing.track
      play(first, index)
      fail(lost, first)
    },
    [first, play, fail],
  )

  return { tracks, track: playing.track, src: playing.src, note, play, giveUp }
}
