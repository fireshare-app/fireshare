// How long a moment is the current one, in seconds: longer in a longer video, whose
// moments are further apart.
const MIN_SPAN = 3
const MAX_SPAN = 6

/** The moment playing at `time`, or null. `moments` are in order. */
export const momentAt = (moments, time, duration) => {
  const span = Math.min(MAX_SPAN, Math.max(MIN_SPAN, (duration || 0) * 0.02))
  // A player asked to go to 72 can say it is at 71.99.
  return moments.findLast((m) => time >= m.at - 0.05 && time < m.at + span) || null
}

export const momentKey = (m) => (m ? `${m.kind}-${m.id}` : null)
