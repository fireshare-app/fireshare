const KEY_PREFIX = 'fireshare_progress_'

// Watched this far through counts as having watched it (WATCHED_FRACTION on the server).
export const WATCHED_FRACTION = 0.9

function readLocal(videoId) {
  try {
    const raw = localStorage.getItem(KEY_PREFIX + videoId)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

function writeLocal(videoId, entry) {
  try {
    localStorage.setItem(KEY_PREFIX + videoId, JSON.stringify({ ...entry, updatedAt: Date.now() }))
  } catch {}
}

// `watched` is sticky: once a video has been watched, going back to the start to
// rewatch it doesn't unwatch it. Only setWatched(id, false) does.
export function saveProgress(videoId, position, duration) {
  const prev = readLocal(videoId)
  const total = duration || prev?.duration
  const watched = Boolean(prev?.watched) || (total > 0 && position / total >= WATCHED_FRACTION)
  writeLocal(videoId, { position, duration: total || duration, watched })
}

// Marks a video watched or unwatched in this browser, as the row menu does.
export function setWatched(videoId, watched, duration) {
  const prev = readLocal(videoId)
  const total = duration || prev?.duration
  writeLocal(
    videoId,
    watched
      ? { position: total || prev?.position || 0, duration: total, watched: true }
      : { position: 0, duration: total, watched: false, unwatchedAt: Date.now() },
  )
}

/**
 * Where a viewer stands with a video: { watched, fraction, position }.
 *
 * `server` is the account's own record (the `watch` field the collections API
 * returns), or null for a visitor or a video the account has never played. The
 * newer of it and this browser's record wins, except that a video watched on
 * either side stays watched unless it was marked unwatched after that.
 */
export function getWatchState(videoId, duration, server) {
  const local = readLocal(videoId)
  const serverAt = server?.updated_at ? Date.parse(server.updated_at) : 0
  const localAt = local?.updatedAt || 0
  let watched
  let position
  let total
  if (server && (!local || serverAt >= localAt)) {
    watched = Boolean(server.watched)
    position = server.position || 0
    total = duration || server.duration || local?.duration
  } else if (local) {
    position = local.position || 0
    total = duration || local.duration || server?.duration
    const localFinished = Boolean(local.watched) || (total > 0 && position / total >= WATCHED_FRACTION)
    const unmarkedSince = local.unwatchedAt && local.unwatchedAt > serverAt
    watched = localFinished || (Boolean(server?.watched) && !unmarkedSince)
  } else {
    return { watched: false, fraction: 0, position: 0 }
  }
  const fraction = watched ? 1 : total > 0 ? Math.max(0, Math.min(1, position / total)) : 0
  return { watched, fraction, position }
}

// Where to start a video: the saved position, unless it is too near either end
// to be worth resuming (the same rule as getResumeTime).
export function getResumePosition(videoId, duration, server) {
  const { position } = getWatchState(videoId, duration, server)
  if (!position || position < 10) return 0
  if (duration > 0 && position / duration > WATCHED_FRACTION) return 0
  return position
}

export function getResumeTime(videoId, duration) {
  try {
    const raw = localStorage.getItem(KEY_PREFIX + videoId)
    if (!raw) return 0
    const { position, duration: savedDuration } = JSON.parse(raw)
    if (!position || position <= 0) return 0
    const effectiveDuration = duration || savedDuration
    // Only apply the boundary check when we have a reliable duration.
    // If duration is unknown, return the position anyway — the player will
    // validate against media.duration when it applies the seek.
    if (effectiveDuration > 0) {
      const pct = position / effectiveDuration
      if (position < 10 || pct > 0.9) return 0
    }
    return position
  } catch {
    return 0
  }
}

// Marks a video as watched to the end, so it shows as finished and starts over.
export function markFinished(videoId, duration) {
  const prev = readLocal(videoId)
  const total = duration || prev?.duration
  writeLocal(videoId, { position: total || prev?.position || 0, duration: total, watched: true })
}

const COLLECTION_KEY_PREFIX = 'fireshare_collection_'

// The video a collection was last left on in this browser, so coming back to the
// collection offers to carry on where it stopped.
export function saveCollectionPlace(collectionId, videoId) {
  try {
    localStorage.setItem(COLLECTION_KEY_PREFIX + collectionId, JSON.stringify({ videoId, updatedAt: Date.now() }))
  } catch {}
}

export function getCollectionPlace(collectionId) {
  try {
    const raw = localStorage.getItem(COLLECTION_KEY_PREFIX + collectionId)
    return raw ? JSON.parse(raw).videoId || null : null
  } catch {
    return null
  }
}
