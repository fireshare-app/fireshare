import React, { forwardRef, useEffect, useLayoutEffect, useRef } from 'react'

import { useAttachMedia, useComposedRefs, useMediaInstance, useMediaRef } from '@videojs/react'
import { HlsVideoMpegTsAdapter } from '@videojs/spf/adapters/hls-video-mpeg-ts'

/**
 * Writes the props the adapter understands (the keys of `defaults`) onto it, and returns
 * the rest for the <video> element. Video.js keeps its own copy of this internal.
 */
function useSyncProps(target, props, defaults) {
  const prevSynced = useRef(null)
  const committed = useRef(false)
  const rest = {}
  for (const key in props) if (!(key in defaults)) rest[key] = props[key]
  const apply = () => {
    const synced = new Set()
    const sync = (key, value) => {
      if (target[key] !== value) target[key] = value
    }
    for (const key of prevSynced.current ?? []) if (props[key] === undefined) sync(key, defaults[key])
    for (const key in props) {
      if (!(key in defaults) || props[key] === undefined) continue
      synced.add(key)
      sync(key, props[key])
    }
    prevSynced.current = synced
  }
  // The first render writes straight away, so the adapter has its source before it attaches.
  if (!committed.current) apply()
  useLayoutEffect(() => {
    if (committed.current) apply()
    committed.current = true
  })
  return rest
}

/**
 * Ends the stream where Video.js's engine leaves it open. Before its endOfStream() it
 * sets the MediaSource's duration to the buffered end, which with audio and video in one
 * buffer is where the video stops; the browser refuses that when the last AAC frame runs a
 * few ms past it, as ffmpeg's often does, so playback stops just short of the end and
 * never fires `ended`. endOfStream() alone needs no duration change.
 */
function useEndOfStream(media, videoRef) {
  useEffect(() => {
    const video = videoRef.current
    if (!video) return
    let nudge = null
    const onWaiting = () => {
      const mediaSource = media.engine?.context?.mediaSource?.get?.()
      if (mediaSource?.readyState !== 'open' || !Number.isFinite(video.duration) || video.paused) return
      const { buffered } = video
      if (!buffered.length) return
      const end = buffered.end(buffered.length - 1)
      // Stalled on the last frames, with everything up to the end already in.
      if (video.duration - end > 0.1 || end - video.currentTime > 0.25) return
      if ([...mediaSource.sourceBuffers].some((b) => b.updating)) return
      try {
        mediaSource.endOfStream()
      } catch {
        return
      }
      // Chrome can still hold the playhead a few frames short of the end of skewed audio
      // and video; the engine nudges past that on a later `waiting`, this if none comes.
      clearTimeout(nudge)
      nudge = setTimeout(() => {
        if (!video.ended && !video.paused && video.duration - video.currentTime < 0.3) {
          video.currentTime = video.duration
        }
      }, 400)
    }
    video.addEventListener('waiting', onWaiting)
    return () => {
      clearTimeout(nudge)
      video.removeEventListener('waiting', onWaiting)
    }
  }, [media, videoRef])
}

/**
 * Video.js's HLS media over its MPEG-TS engine, for live transcoding's streams. Video.js
 * ships HlsVideo over the fMP4 engine only; this is the same component with the engine
 * that transmuxes MPEG-TS segments, which the server makes so that segments from separate
 * ffmpeg runs line up.
 */
const HlsTsVideo = forwardRef(function HlsTsVideo({ children, mediaRef, ...props }, ref) {
  const media = useMediaInstance(HlsVideoMpegTsAdapter)
  const attachRef = useAttachMedia(media)
  const exposeRef = useMediaRef(media, mediaRef)
  const videoRef = useRef(null)
  const composedRef = useComposedRefs(attachRef, exposeRef, ref, videoRef)
  useEndOfStream(media, videoRef)
  const htmlProps = useSyncProps(media, props, HlsVideoMpegTsAdapter.defaultProps)
  return (
    <video ref={composedRef} {...htmlProps} crossOrigin={props.crossOrigin ?? undefined}>
      {children}
    </video>
  )
})

export default HlsTsVideo
