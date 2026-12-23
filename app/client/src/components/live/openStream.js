import Hls from 'hls.js'

// No catching up by playing faster: to keep the pitch, the browser time-stretches
// sped-up audio, and that crackles, most of all on voices. A viewer who falls well
// behind (after a stall) jumps forward to the live edge instead.
const LOW_LATENCY = {
  lowLatencyMode: true,
  backBufferLength: 30,
  maxLiveSyncPlaybackRate: 1,
  liveSyncDurationCount: 2,
  liveMaxLatencyDurationCount: 6,
}
// "Lower delay", for a viewer who asks for it: seconds kept in hand, and how far behind they
// may fall before jumping forward. A stall still adds up to a segment to the first.
const LOWER_DELAY = 1
const LOWER_DELAY_MOST = 4
const FROM_BUCKET = {
  lowLatencyMode: false,
  backBufferLength: 30,
  maxLiveSyncPlaybackRate: 1,
  liveSyncDurationCount: 3,
  liveMaxLatencyDurationCount: 10,
}

/** Whether this browser's player can be told how far behind live to stay. */
export const canLowerDelay = () => Hls.isSupported()

/**
 * Has a low-latency stream, playing or about to, stay closer to live, or with false as far
 * behind as LOW_LATENCY says. Set on the player rather than in what it is made with, which
 * may not mix seconds with LOW_LATENCY's counts of segments; where both are set it goes by
 * the seconds.
 */
export function setLowerDelay(hls, on) {
  hls.targetLatency = on ? LOWER_DELAY : undefined
  hls.config.liveMaxLatencyDuration = on ? LOWER_DELAY_MOST : undefined
}

/**
 * Plays a live playlist in `video`: with hls.js, or by the browser itself where it must
 * (Safari on a phone). `onReady` is called once there is something to play; `onLost(retry)`
 * each time the stream can't be fetched, with a function that tries an address again.
 * Returns {hls, close}, where hls is null for the browser's own player.
 */
export default function openStream(video, src, { lowLatency, lowerDelay, onReady, onLost }) {
  let closed = false
  if (Hls.isSupported()) {
    const hls = new Hls(lowLatency ? LOW_LATENCY : FROM_BUCKET)
    if (lowLatency && lowerDelay) setLowerDelay(hls, true)
    hls.on(Hls.Events.MANIFEST_PARSED, onReady)
    hls.on(Hls.Events.ERROR, (_, data) => {
      if (!data.fatal || closed) return
      if (data.type === Hls.ErrorTypes.MEDIA_ERROR) hls.recoverMediaError()
      else onLost((again) => !closed && hls.loadSource(again))
    })
    hls.loadSource(src)
    hls.attachMedia(video)
    return {
      hls,
      close: () => {
        closed = true
        hls.destroy()
        video.removeAttribute('src')
        video.load()
      },
    }
  }
  const failed = () => {
    if (!closed)
      onLost((again) => {
        if (!closed) video.src = again
      })
  }
  if (video.canPlayType('application/vnd.apple.mpegurl')) {
    video.addEventListener('loadedmetadata', onReady)
    video.addEventListener('error', failed)
    video.src = src
  }
  return {
    hls: null,
    close: () => {
      closed = true
      video.removeEventListener('loadedmetadata', onReady)
      video.removeEventListener('error', failed)
      video.removeAttribute('src')
      video.load()
    },
  }
}
