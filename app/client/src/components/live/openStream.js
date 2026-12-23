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
const FROM_BUCKET = {
  lowLatencyMode: false,
  backBufferLength: 30,
  maxLiveSyncPlaybackRate: 1,
  liveSyncDurationCount: 3,
  liveMaxLatencyDurationCount: 10,
}

/**
 * Plays a live playlist in `video`: with hls.js, or by the browser itself where it must
 * (Safari on a phone). `onReady` is called once there is something to play; `onLost(retry)`
 * each time the stream can't be fetched, with a function that tries an address again.
 * Returns {hls, close}, where hls is null for the browser's own player.
 */
export default function openStream(video, src, { lowLatency, onReady, onLost }) {
  let closed = false
  if (Hls.isSupported()) {
    const hls = new Hls(lowLatency ? LOW_LATENCY : FROM_BUCKET)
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
