import React, { Suspense, lazy, useCallback, useEffect, useRef, useState, useMemo } from 'react'

import { createPlayer, Hotkey } from '@videojs/react'
import { Video, videoFeatures } from '@videojs/react/video'

import { getSavedVolume, rememberSourceChoice, saveVolume } from '../../common/utils'
import { VideoSkin } from '../videojs/video/skin'
import { AudioMenuContext } from './AudioMenu'
import { MomentCaption, PlayerMomentsContext } from './PlayerMoments'
import PlayerNote from './PlayerNote'
import { SourceMenuContext } from './SourceMenu'
import { TheaterContext } from './TheaterButton'
import useAudioTrack from './useAudioTrack'
import usePlayableSources from './usePlayableSources'

// Tolerance threshold for checking if player is already at the desired start time (in seconds)
const SEEK_TOLERANCE_SECONDS = 0.5

// Playback steps down to a lower quality once it has spent this long buffering (in ms)...
const BUFFER_STALL_TIMEOUT_MS = 7000

// ...within this window, in one stall or several short ones (in ms)
const BUFFER_STALL_WINDOW_MS = 30000

// The Video.js player component and its hooks, for the standard video features
const { Player, usePlayer, useMedia } = createPlayer({ features: videoFeatures })

// Live transcoding's HLS streams play through Video.js's MPEG-TS engine, loaded only when
// one is picked. A browser that plays HLS itself (Safari) is given the stream directly.
const HlsTsVideo = lazy(() => import('./HlsTsVideo'))
const NATIVE_HLS =
  typeof document !== 'undefined' && !!document.createElement('video').canPlayType('application/vnd.apple.mpegurl')

const sameUrl = (a, b) => {
  try {
    return new URL(a, window.location.href).href === new URL(b, window.location.href).href
  } catch {
    return a === b
  }
}

function PlayerEffects({
  sources,
  currentSourceIndex,
  onSourceChange,
  onTimeUpdate,
  onReady,
  startTime,
  exactStart,
  restore,
  restoreKey,
  requestRestore,
  onTrackLost,
  position,
  muted,
}) {
  const store = usePlayer()
  const media = useMedia()
  const currentTime = usePlayer((s) => s.currentTime)
  const onTimeUpdateRef = useRef(onTimeUpdate)
  const onReadyRef = useRef(onReady)
  const startTimeApplied = useRef(false)
  // Whether the player has been where it was to start, or was sent somewhere else.
  const startTimeOver = useRef(false)
  const readyFired = useRef(false)

  useEffect(() => {
    onTimeUpdateRef.current = onTimeUpdate
    onReadyRef.current = onReady
  }, [onTimeUpdate, onReady])

  useEffect(() => {
    if (onTimeUpdateRef.current) {
      onTimeUpdateRef.current({ playedSeconds: currentTime || 0 })
    }
  }, [currentTime])

  // --- onReady: provide a wrapper that mimics the v8 player API --------------
  const mediaRef = useRef(null)
  useEffect(() => {
    mediaRef.current = media
  }, [media])

  const playerWrapper = useMemo(
    () => ({
      currentTime: () => mediaRef.current?.currentTime ?? 0,
      duration: () => mediaRef.current?.duration ?? 0,
      paused: () => mediaRef.current?.paused ?? true,
      play: () => store.play?.(),
      pause: () => store.pause?.(),
      seek: (time) => {
        if (!mediaRef.current) return
        // Where someone chose to go comes before where the video was to start.
        startTimeApplied.current = true
        startTimeOver.current = true
        mediaRef.current.currentTime = time
      },
      el: () => mediaRef.current,
    }),
    [store],
  )

  useEffect(() => {
    if (media && !readyFired.current) {
      readyFired.current = true
      if (onReadyRef.current) {
        onReadyRef.current(playerWrapper)
      }
    }
  }, [media, playerWrapper])

  // --- teardown: release the media element's decoder/buffers on unmount ------
  // React only removes the <video> node from the DOM; without an explicit src
  // detach Chrome keeps the demuxer and hardware decoder pinned until GC,
  // which accumulates across open/close cycles and can crash the GPU process.
  useEffect(() => {
    if (!media) return
    // An HLS stream's media is Video.js's adapter, which tears itself down.
    if (typeof media.removeAttribute !== 'function') return
    return () => {
      // isConnected is still true during StrictMode's simulated unmount —
      // only tear down once the element has really left the DOM.
      if (media.isConnected) return
      media.pause()
      media.removeAttribute('src')
      media.load()
    }
  }, [media])

  // --- volume: the viewer's last volume on this device, half the first time --------
  // Follows `media`, so a switch between a file and a live stream, which swaps the media
  // itself, keeps it too.
  useEffect(() => {
    if (!media) return
    const saved = getSavedVolume()
    if (Math.abs((media.volume ?? 1) - saved) > 0.001) media.volume = saved
    // An embed that starts by itself: browsers only allow that without sound.
    if (muted) media.muted = true
    const remember = () => saveVolume(media.volume)
    media.addEventListener('volumechange', remember)
    return () => media.removeEventListener('volumechange', remember)
  }, [media, muted])

  // --- startTime: seek to the requested position once the player is ready ----
  useEffect(() => {
    if (!media || !startTime || startTimeApplied.current) return

    const applySeek = () => {
      // Validate against actual media duration when available, skipping the seek
      // if the saved position is outside the 10–90% window. A time someone chose
      // (a link's ?t=) is taken as it is.
      if (media.duration > 0 && !exactStart) {
        const pct = startTime / media.duration
        if (startTime < 10 || pct > 0.9) {
          startTimeApplied.current = true
          return
        }
      }
      media.currentTime = startTime
      startTimeApplied.current = true
    }

    // canplay fires after loadedmetadata and guarantees the browser is actually
    // ready to play from any position — more reliable than loadedmetadata alone.
    const handleCanPlay = () => {
      if (!startTimeApplied.current) applySeek()
    }

    // loadedmetadata is an earlier signal; use it as a first attempt.
    const handleLoaded = () => {
      if (!startTimeApplied.current) applySeek()
    }

    if (media.readyState >= 1) {
      // Metadata already loaded — try immediately, canplay will catch it if needed.
      applySeek()
    } else {
      media.addEventListener('loadedmetadata', handleLoaded, { once: true })
    }
    media.addEventListener('canplay', handleCanPlay, { once: true })

    // Once it has been there, someone may move on along the seek bar before playing it.
    const handleSeeked = () => {
      if (startTimeApplied.current) startTimeOver.current = true
    }
    media.addEventListener('seeked', handleSeeked)

    // Final safety net: if autoplay fires before canplay (e.g. the browser starts
    // playing before our listeners run), seek on the first play event too.
    const handlePlay = () => {
      if (startTimeOver.current) return
      if (!startTimeApplied.current || Math.abs(media.currentTime - startTime) > SEEK_TOLERANCE_SECONDS) {
        applySeek()
      }
    }
    media.addEventListener('play', handlePlay, { once: true })

    return () => {
      media.removeEventListener('loadedmetadata', handleLoaded)
      media.removeEventListener('canplay', handleCanPlay)
      media.removeEventListener('play', handlePlay)
      media.removeEventListener('seeked', handleSeeked)
    }
  }, [media, startTime, exactStart])

  // --- Position across a source switch --------------------------------------
  // Picking another quality, or a step down, loads another file or stream, which starts
  // at its beginning. A switch between a file and a live stream also swaps the media
  // itself, so this follows `media` rather than listening on the one that was playing.
  // The last position a switch picked up from, for a step down from a source that fails
  // before it gets there (a live stream the server has no room for).
  const lastRestore = useRef(null)
  useEffect(() => {
    const pending = restore.current
    if (!media || !pending) return
    // Until the new source is in, this is still the media that was playing.
    if (pending.src && !sameUrl(media.src, pending.src)) return
    restore.current = null
    lastRestore.current = pending
    const { time, wasPlaying } = pending
    // Back to where the viewer was as soon as the new source's metadata is in, so that
    // part is fetched first, and playing again once it can play from there.
    let restored = false
    const restorePosition = () => {
      if (restored) return
      restored = true
      if (time > 0) media.currentTime = media.duration > 0 ? Math.min(time, media.duration) : time
    }
    const resume = () => {
      restorePosition()
      if (wasPlaying && media.paused) {
        const p = media.play()
        if (p) p.catch(() => {})
      }
    }
    media.addEventListener('loadedmetadata', restorePosition, { once: true })
    media.addEventListener('canplay', resume, { once: true })
    return () => {
      media.removeEventListener('loadedmetadata', restorePosition)
      media.removeEventListener('canplay', resume)
    }
  }, [media, restore, restoreKey])

  // Where the viewer is, for a switch to another audio track once its file is ready.
  useEffect(() => {
    if (!media) return
    position.current = () =>
      media.currentTime > 0 ? { time: media.currentTime, wasPlaying: !media.paused } : lastRestore.current
    return () => {
      position.current = null
    }
  }, [media, position])

  // --- Auto-downgrade: switch to lower quality on buffering / error ----------
  const currentIndexRef = useRef(currentSourceIndex)
  currentIndexRef.current = currentSourceIndex
  useEffect(() => {
    if (!media || !sources || (sources.length <= 1 && !onTrackLost)) return

    let bufferStallTimer = null
    let stalls = [] // [start, end] of each stall that ended inside the window
    let stallStart = null
    let isSourceTransitioning = false
    let sourceTransitionTimer = null
    let isSeeking = false

    const clearStallTimer = () => {
      if (bufferStallTimer) {
        clearTimeout(bufferStallTimer)
        bufferStallTimer = null
      }
    }

    const clearTransitionTimer = () => {
      if (sourceTransitionTimer) {
        clearTimeout(sourceTransitionTimer)
        sourceTransitionTimer = null
      }
    }

    const switchToNextSource = (failed = false) => {
      // The copy with another audio track, which the server may have dropped to make room.
      if (failed && onTrackLost) {
        onTrackLost()
        return
      }
      // A stall calls for a smaller file. A tone-mapped video lists its source twice,
      // as the SDR copy and the HDR original, and those are the same size, so when
      // one of them stalls the other is passed over for the first transcode.
      const prev = currentIndexRef.current
      let next = prev + 1
      while (next < sources.length && sources[prev]?.variant && sources[next]?.variant) next += 1
      // A live stream that fails, as when the server is at its limit of streams, would
      // fail at the next live quality too, so a stored file plays instead: a smaller copy
      // if there is one, else the original.
      if (failed && sources[prev]?.hls) {
        next = sources.findIndex((s, i) => i > prev && !s.hls)
        if (next < 0) next = sources.findIndex((s) => !s.hls)
      }
      if (next < 0 || next >= sources.length || next === prev) return
      // A stall happens while the viewer means to be playing, so the next source plays on.
      // A source that failed before it loaded passes on where it was to start.
      const pending = lastRestore.current
      const position =
        media.currentTime > 0
          ? { time: media.currentTime, wasPlaying: true }
          : pending?.src && sameUrl(pending.src, sources[prev]?.src)
            ? pending
            : null
      if (position) requestRestore({ time: position.time, wasPlaying: position.wasPlaying, src: sources[next].src })
      onSourceChange(next)
    }

    const handleError = () => {
      if (isSourceTransitioning) {
        setTimeout(() => {
          if (media.error) {
            isSourceTransitioning = false
            clearTransitionTimer()
            switchToNextSource(true)
          }
        }, 1000)
      } else {
        switchToNextSource(true)
      }
    }

    // Buffering time spent inside the window, not counting a stall still under way.
    const stalledTime = (now) => {
      const windowStart = now - BUFFER_STALL_WINDOW_MS
      stalls = stalls.filter(([, end]) => end > windowStart)
      return stalls.reduce((sum, [start, end]) => sum + (end - Math.max(start, windowStart)), 0)
    }

    const endStall = () => {
      clearStallTimer()
      if (stallStart !== null) {
        stalls.push([stallStart, Date.now()])
        stallStart = null
      }
    }

    const handleLoadStart = () => {
      isSourceTransitioning = true
      stalls = []
      stallStart = null
      clearStallTimer()
      clearTransitionTimer()
      sourceTransitionTimer = setTimeout(() => {
        isSourceTransitioning = false
      }, BUFFER_STALL_TIMEOUT_MS)
    }

    const handleCanPlay = () => {
      isSourceTransitioning = false
      clearTransitionTimer()
    }

    const handleSeeking = () => {
      isSeeking = true
      endStall()
    }

    const handleSeeked = () => {
      isSeeking = false
      clearStallTimer()
    }

    const handleWaiting = () => {
      // Seeking to an unbuffered position naturally fires 'waiting' while the
      // browser loads that range — that's not real network stalling and
      // shouldn't count toward a quality downgrade.
      if (isSourceTransitioning || isSeeking) return
      if (stallStart !== null) return // this stall is already being timed

      // Buffering is measured in time, not events: on a slow connection the browser
      // flaps between waiting and playing several times a second, and each of those
      // moments is a fraction of a second, not a stall of its own. The step down comes
      // once the stalls in the window add up to the budget.
      const now = Date.now()
      stallStart = now
      const remaining = Math.max(BUFFER_STALL_TIMEOUT_MS - stalledTime(now), 0)
      clearStallTimer()
      bufferStallTimer = setTimeout(() => {
        bufferStallTimer = null
        if (media.paused || media.readyState < 3) {
          stalls = []
          stallStart = null
          switchToNextSource()
        }
      }, remaining)
    }

    const handlePlayingOrPause = () => endStall()

    media.addEventListener('error', handleError)
    media.addEventListener('loadstart', handleLoadStart)
    media.addEventListener('canplay', handleCanPlay)
    media.addEventListener('waiting', handleWaiting)
    media.addEventListener('playing', handlePlayingOrPause)
    media.addEventListener('pause', handlePlayingOrPause)
    media.addEventListener('seeking', handleSeeking)
    media.addEventListener('seeked', handleSeeked)

    return () => {
      clearStallTimer()
      clearTransitionTimer()
      media.removeEventListener('error', handleError)
      media.removeEventListener('loadstart', handleLoadStart)
      media.removeEventListener('canplay', handleCanPlay)
      media.removeEventListener('waiting', handleWaiting)
      media.removeEventListener('playing', handlePlayingOrPause)
      media.removeEventListener('pause', handlePlayingOrPause)
      media.removeEventListener('seeking', handleSeeking)
      media.removeEventListener('seeked', handleSeeked)
    }
  }, [media, sources, onSourceChange, requestRestore, onTrackLost])

  return null
}

/**
 * FrameStepKeys — listens for , and . keys to step one frame backward/forward.
 * Detects the actual frame duration via requestVideoFrameCallback during playback;
 * falls back to 30 fps until the real rate is known.
 * Must be rendered inside <Player>.
 */
const FRAME_STEP_INTERVAL_MS = 150

function FrameStepKeys() {
  const media = useMedia()
  const lastStepAt = useRef(0)
  const frameDuration = useRef(1 / 30)
  // Prevents the play/pause frame-render trick from poisoning rVFC measurements
  const isStepping = useRef(false)

  // Measure real frame duration from the video stream as it plays naturally.
  // Callbacks that fire during our own play/pause seek trick are ignored.
  useEffect(() => {
    if (!media || typeof media.requestVideoFrameCallback !== 'function') return

    let handle
    let prevMediaTime = null
    let prevPresentedFrames = null

    const onFrame = (_, metadata) => {
      if (!isStepping.current && prevMediaTime !== null && prevPresentedFrames !== null) {
        const timeDelta = metadata.mediaTime - prevMediaTime
        // presentedFrames counts every composited frame, so dividing gives the
        // true per-frame duration even when the callback fires every 2-4 frames
        const frameDelta = metadata.presentedFrames - prevPresentedFrames
        if (frameDelta > 0 && timeDelta > 0) {
          const perFrame = timeDelta / frameDelta
          if (perFrame > 1 / 240 && perFrame < 1 / 8) {
            frameDuration.current = perFrame
          }
        }
      }
      if (!isStepping.current) {
        prevMediaTime = metadata.mediaTime
        prevPresentedFrames = metadata.presentedFrames
      } else {
        prevMediaTime = null
        prevPresentedFrames = null
      }
      handle = media.requestVideoFrameCallback(onFrame)
    }

    handle = media.requestVideoFrameCallback(onFrame)
    return () => media.cancelVideoFrameCallback(handle)
  }, [media])

  useEffect(() => {
    if (!media) return

    const handleKeyDown = (e) => {
      if (e.key !== ',' && e.key !== '.') return
      // A key the player's own shortcuts already took
      if (e.defaultPrevented) return
      const tag = document.activeElement?.tagName?.toLowerCase()
      if (tag === 'input' || tag === 'textarea' || tag === 'select') return

      const now = Date.now()
      if (now - lastStepAt.current < FRAME_STEP_INTERVAL_MS) return
      lastStepAt.current = now

      e.preventDefault()
      isStepping.current = true
      media.pause()
      media.currentTime = Math.min(
        Math.max(media.currentTime + (e.key === '.' ? frameDuration.current : -frameDuration.current), 0),
        media.duration || 0,
      )
      // Force the browser to decode and paint the new frame even if play()
      // has never been called (before first play the renderer stays frozen).
      media
        .play()
        .then(() => {
          media.pause()
          isStepping.current = false
        })
        .catch(() => {
          isStepping.current = false
        })
    }

    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [media])

  return null
}

const selectedIndex = (sources) => Math.max(0, sources?.findIndex((s) => s.selected) ?? 0)

const PlayerWithSources = ({
  sources,
  poster,
  autoplay = false,
  fill = false,
  playsinline = false,
  loop = false,
  muted = false,
  preload = 'auto',
  audio,
  // { moments, clock, duration }: shown on the seek bar and over the picture.
  moments = null,
  // { on, toggle }, memoized: a button for a page that can give the player more room.
  theater = null,
  onTimeUpdate,
  onReady,
  startTime,
  exactStart = false,
  className,
  style,
}) => {
  // The start position is taken once, when the player mounts. Callers read it from the
  // saved progress on every render, and the player rewrites that progress the moment it
  // starts (at 0) and every few seconds after. A later value was that fresh 0, which
  // cancelled the resume before the video had loaded, or the position playback had
  // reached, which seeked the playing video onto itself.
  const [initialStartTime] = useState(startTime)

  // Start with the "selected" source, or default to index 0
  const [currentSourceIndex, setCurrentSourceIndex] = useState(() => selectedIndex(sources))

  // Reset source index when the sources actually change (e.g. new video).
  // Compare by src URLs rather than array reference to avoid resetting the
  // user's quality selection when the parent re-renders with a new array
  // that contains the same sources. The same URLs with another one selected
  // count as a change too: the editor lists the viewer's sources with the
  // original selected, and through Flask those are the very same URLs.
  const prevSourcesRef = useRef(sources)
  useEffect(() => {
    const prev = prevSourcesRef.current
    const prevSrcs = prev?.map((s) => s.src)
    const nextSrcs = sources?.map((s) => s.src)
    const changed =
      prevSrcs?.length !== nextSrcs?.length ||
      prevSrcs?.some((s, i) => s !== nextSrcs[i]) ||
      selectedIndex(prev) !== selectedIndex(sources)
    if (changed) {
      prevSourcesRef.current = sources
      setCurrentSourceIndex(selectedIndex(sources))
    }
  }, [sources])

  // Where to pick up after a switch of source, for PlayerEffects to apply to the new media.
  const restore = useRef(null)
  const [restoreKey, setRestoreKey] = useState(0)
  const requestRestore = useCallback((position) => {
    restore.current = position
    setRestoreKey((k) => k + 1)
  }, [])

  // Another audio track, when the owner offers them: a file of its own, played in place of
  // the source's while it is picked.
  const position = useRef(null)
  const {
    tracks,
    track,
    src: trackSrc,
    note,
    play,
    giveUp,
  } = useAudioTrack(audio, sources, (index, src) => {
    const now = position.current?.()
    if (now) requestRestore({ ...now, src })
    setCurrentSourceIndex(index)
  })
  const active = sources?.[currentSourceIndex] || sources?.[0]
  const activeSrc = trackSrc || active?.src
  const changeSource = useCallback(
    (index) => {
      if (trackSrc) play(track, index)
      else setCurrentSourceIndex(index)
    },
    [trackSrc, track, play],
  )
  const onTrackLost = useMemo(
    () => (trackSrc ? () => giveUp(currentSourceIndex) : null),
    [trackSrc, giveUp, currentSourceIndex],
  )
  const audioMenu = useMemo(
    () => tracks && { tracks, current: track, onSelect: (index) => play(index, currentSourceIndex) },
    [tracks, track, play, currentSourceIndex],
  )

  // Container styles: emulate fluid / fill behaviour
  const containerStyle = {
    maxWidth: '100%',
    ...(fill && { width: '100%', height: '100%' }),
    ...style,
  }

  const sourceMenu = useMemo(
    () => ({
      sources,
      currentSourceIndex,
      // A quality made as it is watched has no copy with another audio track.
      hidden: (source) => Boolean(trackSrc && source.hls),
      onSelect: (index, at) => {
        // A pick from the menu is the viewer's word on HDR versus SDR for this device.
        rememberSourceChoice(sources?.[index])
        if (trackSrc) {
          play(track, index)
          return
        }
        if (at && sources?.[index]) requestRestore({ ...at, src: sources[index].src })
        setCurrentSourceIndex(index)
      },
    }),
    [sources, currentSourceIndex, requestRestore, trackSrc, track, play],
  )

  return (
    <Player poster={poster || undefined}>
      <SourceMenuContext.Provider value={sourceMenu}>
        <AudioMenuContext.Provider value={audioMenu}>
          <PlayerMomentsContext.Provider value={moments}>
            <TheaterContext.Provider value={theater}>
              <VideoSkin className={className} style={containerStyle}>
                {active?.hls && !NATIVE_HLS ? (
                  <Suspense fallback={null}>
                    <HlsTsVideo
                      key="hls"
                      src={activeSrc}
                      autoPlay={autoplay}
                      playsInline={playsinline}
                      loop={loop}
                      muted={muted}
                      preload={preload}
                    />
                  </Suspense>
                ) : (
                  <Video
                    src={activeSrc}
                    autoPlay={autoplay}
                    playsInline={playsinline}
                    loop={loop}
                    muted={muted}
                    preload={preload}
                  />
                )}
                {/* The skin's Space works while the player has focus. This one covers the rest of
                the page; it stands down for a key the skin's own shortcut already took. */}
                <Hotkey keys="Space" action="togglePaused" target="document" />
                <MomentCaption />
                {note && <PlayerNote busy={note.busy}>{note.text}</PlayerNote>}
              </VideoSkin>
            </TheaterContext.Provider>
          </PlayerMomentsContext.Provider>
        </AudioMenuContext.Provider>
      </SourceMenuContext.Provider>
      <PlayerEffects
        sources={sources}
        onSourceChange={changeSource}
        onTrackLost={onTrackLost}
        position={position}
        muted={muted}
        onTimeUpdate={onTimeUpdate}
        onReady={onReady}
        startTime={initialStartTime}
        exactStart={exactStart}
        currentSourceIndex={currentSourceIndex}
        restore={restore}
        restoreKey={restoreKey}
        requestRestore={requestRestore}
      />
      <FrameStepKeys />
    </Player>
  )
}

/**
 * VideoJSPlayer — a drop-in replacement powered by Video.js 10.
 *
 * Accepts the same props as the previous v8 component so that consumers
 * (Watch.js, VideoModal.js) do not need to change their usage.
 *
 * Mounts once the starting source is settled, so a source this device cannot
 * play smoothly is never loaded just to be switched away from. `hardwareFallback`
 * is ui_config's hardware_decode_fallback (see usePlayableSources).
 */
const VideoJSPlayer = ({ sources, hardwareFallback = true, ...props }) => {
  const playable = usePlayableSources(sources, { preferHardware: hardwareFallback })
  if (!playable) return null
  return <PlayerWithSources sources={playable} {...props} />
}

export default VideoJSPlayer
