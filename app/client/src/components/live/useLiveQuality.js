import React from 'react'
import AutoQuality from './autoQuality'

const STORED = 'live_quality'
const ASK_MS = 1000
// A size is up within a few seconds; one that isn't by now won't be.
const ASK_FOR_MS = 40 * 1000
const NOTE_MS = 6000
const AUTO_CHECK_MS = 5000
// A stop this short is a hiccup nobody minds.
const STALL_MS = 700

const stored = () => {
  const value = localStorage.getItem(STORED)
  return value === 'source' ? 'source' : Number(value) || 'auto'
}
const nameOf = (height) => (height ? `${height}p` : 'Source')
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

/**
 * Which size of a live stream plays. The server makes the smaller ones only while someone
 * watches them, so one is asked for, waited on while the stream plays on, and then changed
 * to.
 *
 * `sizes`: [{height, bitrate, available}] or null when the server offers none.
 * `ask(height)`: resolves to the server's answer, {state, playlist}.
 * `show(playlist | null)`: the player changes to a size's playlist, or null for the stream
 * itself; resolves to whether it did. `started`: whether the stream plays yet.
 *
 * Returns {pick, choose, playing (a height, or null for the stream itself), note, ...}.
 */
export default function useLiveQuality({ sizes, ask, show, started, videoRefs, onScreen, source }) {
  const offered = React.useMemo(() => sizes || [], [sizes])
  const [pick, setPick] = React.useState(stored)
  const [autoHeight, setAutoHeight] = React.useState(null)
  const [playing, setPlaying] = React.useState(null)
  const [note, setNote] = React.useState(null)
  const auto = React.useRef(new AutoQuality())
  const latest = React.useRef({})
  latest.current = { ask, show, offered, pick, playing, autoHeight, onScreen }

  const isOffered = (height) => offered.some((s) => s.height === height)
  const wanted = pick === 'auto' ? autoHeight : pick === 'source' ? null : pick
  // A size the stream has no more (a new stream, or Settings changed) is the stream itself.
  const target = wanted && isOffered(wanted) ? wanted : null

  React.useEffect(() => {
    if (!note || note.busy) return undefined
    const timer = setTimeout(() => setNote(null), NOTE_MS)
    return () => clearTimeout(timer)
  }, [note])

  React.useEffect(() => {
    if (!started || target === playing) return undefined
    let stopped = false
    const chosen = latest.current.pick !== 'auto'
    const from = nameOf(playing)

    // Back to what plays: the size can't be had.
    const giveUp = (text) => {
      if (stopped) return
      if (chosen) {
        setPick(playing || 'source')
        setNote({ text })
      } else {
        setNote(null)
        setAutoHeight(playing)
        auto.current.changed()
      }
    }

    const change = async () => {
      let playlist = null
      if (target) {
        if (chosen) setNote({ text: `Starting ${nameOf(target)}. ${from} plays until then.`, busy: true })
        const until = Date.now() + ASK_FOR_MS
        for (;;) {
          let answer = null
          try {
            answer = await latest.current.ask(target)
          } catch {
            // Asked again: the server may only be out of reach for a moment.
          }
          if (stopped) return
          if (answer?.state === 'ready') {
            playlist = answer.playlist
            break
          }
          if (answer?.state === 'full') {
            giveUp(`The server is making as many sizes as it can. Still on ${from}.`)
            return
          }
          if (['failed', 'off'].includes(answer?.state) || Date.now() > until) {
            giveUp(`${nameOf(target)} couldn’t be started. Still on ${from}.`)
            return
          }
          await pause(ASK_MS)
          if (stopped) return
        }
      }
      const shown = await latest.current.show(playlist)
      if (stopped) return
      if (!shown) {
        giveUp(`${nameOf(target)} couldn’t be played. Still on ${from}.`)
        return
      }
      auto.current.changed()
      setNote(null)
      setPlaying(target)
    }
    change()
    return () => {
      stopped = true
    }
  }, [started, target, playing])

  // Auto: down a size when the picture keeps stopping, up again after a good while.
  const watching = started && pick === 'auto' && offered.length > 0
  React.useEffect(() => {
    if (!watching) return undefined
    auto.current.changed()
    let timer = 0
    const step = (down) => {
      const { offered: all, playing: now } = latest.current
      const heights = [null, ...all.map((s) => s.height)]
      const at = heights.indexOf(now)
      if (down) {
        const next = all.find((s) => (!now || s.height < now) && s.available)
        if (next) setAutoHeight(next.height)
      } else if (at > 0) {
        auto.current.climbed()
        setAutoHeight(heights[at - 1])
      }
    }
    const onWaiting = (e) => {
      if (e.target !== latest.current.onScreen() || document.hidden) return
      clearTimeout(timer)
      timer = setTimeout(() => auto.current.stalled() && step(true), STALL_MS)
    }
    const onGoing = (e) => e.target === latest.current.onScreen() && clearTimeout(timer)
    const videos = videoRefs.map((r) => r.current).filter(Boolean)
    for (const video of videos) {
      video.addEventListener('waiting', onWaiting)
      for (const name of ['playing', 'pause', 'seeking']) video.addEventListener(name, onGoing)
    }
    const climbing = setInterval(() => {
      const paused = latest.current.onScreen()?.paused
      if (paused || document.hidden) auto.current.changed()
      else if (latest.current.playing && auto.current.mayClimb()) step(false)
    }, AUTO_CHECK_MS)
    return () => {
      clearTimeout(timer)
      clearInterval(climbing)
      for (const video of videos) {
        video.removeEventListener('waiting', onWaiting)
        for (const name of ['playing', 'pause', 'seeking']) video.removeEventListener(name, onGoing)
      }
    }
  }, [watching, videoRefs])

  const choose = React.useCallback((value) => {
    localStorage.setItem(STORED, String(value))
    setNote(null)
    setAutoHeight(value === 'auto' ? latest.current.playing : null)
    setPick(value)
  }, [])
  // The player went back to the stream by itself: it opened anew, or the size stopped.
  const reset = React.useCallback(() => {
    setNote(null)
    setAutoHeight(null)
    setPlaying(null)
  }, [])
  return { sizes: offered, pick, choose, playing, note, source, reset }
}
