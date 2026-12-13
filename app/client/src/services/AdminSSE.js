import { getUrl } from '../common/utils'

const getAdminStreamBaseUrl = () => {
  const isLocalhost =
    (window.location.hostname.indexOf('localhost') >= 0 || window.location.hostname.indexOf('127.0.0.1') >= 0) &&
    window.location.port !== ''
  if (isLocalhost) {
    return `http://${window.location.hostname}:${import.meta.env.VITE_SERVER_PORT || '3001'}`
  }
  return getUrl()
}

// A tab left in the background closes its stream after this long. Each open
// stream holds one of the server's request threads, and a hidden tab shows nothing.
// The stream reopens when the tab is shown again, and the server sends the current
// state the moment it does.
const HIDDEN_CLOSE_MS = 60 * 1000

class AdminSSEManager {
  constructor() {
    this.eventSource = null
    this.transcodingSubscribers = new Set()
    this.lastTranscodingStatus = null
    this.gameScanSubscribers = new Set()
    this.lastGameScanStatus = null
    this.hiddenTimer = null
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', () => this.onVisibilityChange())
    }
  }

  hasSubscribers() {
    return this.transcodingSubscribers.size > 0 || this.gameScanSubscribers.size > 0
  }

  // ═══════════════════════════════════════════════════════════════════════════
  // VISIBILITY
  // ═══════════════════════════════════════════════════════════════════════════

  onVisibilityChange() {
    if (document.visibilityState === 'hidden') {
      this.scheduleHiddenClose()
    } else {
      clearTimeout(this.hiddenTimer)
      this.hiddenTimer = null
      if (!this.eventSource && this.hasSubscribers()) this.connect()
    }
  }

  scheduleHiddenClose() {
    if (!this.eventSource || this.hiddenTimer) return
    this.hiddenTimer = setTimeout(() => {
      this.hiddenTimer = null
      // The last statuses are kept, so a transcode that started while hidden still
      // announces itself once the stream reopens.
      this.eventSource?.close()
      this.eventSource = null
    }, HIDDEN_CLOSE_MS)
  }

  // ═══════════════════════════════════════════════════════════════════════════
  // TRANSCODING
  // ═══════════════════════════════════════════════════════════════════════════

  subscribeTranscoding(callback) {
    this.transcodingSubscribers.add(callback)
    if (!this.eventSource) this.connect()
    if (this.lastTranscodingStatus) callback(this.lastTranscodingStatus)
    return () => {
      this.transcodingSubscribers.delete(callback)
      if (this.transcodingSubscribers.size === 0 && this.gameScanSubscribers.size === 0) this.disconnect()
    }
  }

  // ═══════════════════════════════════════════════════════════════════════════
  // GAME SCAN
  // ═══════════════════════════════════════════════════════════════════════════

  subscribeGameScan(callback) {
    this.gameScanSubscribers.add(callback)
    if (!this.eventSource) this.connect()
    if (this.lastGameScanStatus) callback(this.lastGameScanStatus)
    return () => {
      this.gameScanSubscribers.delete(callback)
      if (this.transcodingSubscribers.size === 0 && this.gameScanSubscribers.size === 0) this.disconnect()
    }
  }

  // ═══════════════════════════════════════════════════════════════════════════
  // CONNECTION
  // ═══════════════════════════════════════════════════════════════════════════

  connect() {
    this.eventSource = new EventSource(`${getAdminStreamBaseUrl()}/api/admin/stream`, { withCredentials: true })
    if (typeof document !== 'undefined' && document.visibilityState === 'hidden') this.scheduleHiddenClose()

    this.eventSource.addEventListener('transcoding', (e) => {
      const data = JSON.parse(e.data)
      if (data.is_running && !this.lastTranscodingStatus?.is_running) {
        window.dispatchEvent(new CustomEvent('transcodingStarted'))
      }
      this.lastTranscodingStatus = data
      this.transcodingSubscribers.forEach((cb) => cb(data))
    })

    this.eventSource.addEventListener('gameScan', (e) => {
      const data = JSON.parse(e.data)
      this.lastGameScanStatus = data
      this.gameScanSubscribers.forEach((cb) => cb(data))
    })
  }

  disconnect() {
    clearTimeout(this.hiddenTimer)
    this.hiddenTimer = null
    this.eventSource?.close()
    this.eventSource = null
    this.lastTranscodingStatus = null
    this.lastGameScanStatus = null
  }
}

const adminSSE = new AdminSSEManager()

export default adminSSE
