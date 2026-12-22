// When "Auto" changes the size of a live stream. It goes by what a viewer notices, the
// picture stopping, and not by measured speed: a live stream arrives no faster than it is
// made, so a connection carrying it easily and one barely managing look alike.

const WINDOW_MS = 30 * 1000
const STALLS = 2
// Stalls just after a stream opens, or its size changes, are it filling up.
const SETTLE_MS = 5 * 1000
const CLIMB_MS = 60 * 1000
const MAX_CLIMB_MS = 10 * 60 * 1000

export default class AutoQuality {
  constructor(now = Date.now()) {
    this.changedAt = now
    this.quietSince = now
    this.stalls = []
    this.climbAfter = CLIMB_MS
    this.climbedAt = null
  }

  /** The player opened, or finished changing size. */
  changed(now = Date.now()) {
    this.changedAt = now
    this.quietSince = now
    this.stalls = []
  }

  /** The picture stopped. True when a smaller size should be tried. */
  stalled(now = Date.now()) {
    if (now - this.changedAt < SETTLE_MS) return false
    this.quietSince = now
    this.stalls = [...this.stalls.filter((at) => now - at < WINDOW_MS), now]
    if (this.stalls.length < STALLS) return false
    this.stalls = []
    if (this.climbedAt !== null && now - this.climbedAt < CLIMB_MS) {
      // The bigger size was too much again: wait longer before the next try.
      this.climbAfter = Math.min(this.climbAfter * 2, MAX_CLIMB_MS)
    }
    this.climbedAt = null
    return true
  }

  /** Whether it has played without a stop for long enough to try the next size up. */
  mayClimb(now = Date.now()) {
    return now - this.quietSince >= this.climbAfter
  }

  climbed(now = Date.now()) {
    this.climbedAt = now
    this.quietSince = now
  }
}
