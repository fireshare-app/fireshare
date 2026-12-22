// The video's details in the editor: its title, tags, game and the like, as they are
// and saved when they change.
import { GameService, TagService, VideoService } from '../../services'
import Api from '../../services/Api'

const pad = (n) => String(n).padStart(2, '0')

/** The details as the panels hold them. */
export const detailsFrom = (video, game, tags, viewerTracks = null) => {
  let date = ''
  let time = ''
  if (video.recorded_at) {
    const d = new Date(video.recorded_at)
    date = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
    time = `${pad(d.getHours())}:${pad(d.getMinutes())}`
  }
  return {
    title: video.info?.title || '',
    description: video.info?.description || '',
    private: Boolean(video.info?.private),
    commentsOff: Boolean(video.info?.comments_off),
    // The audio tracks viewers may pick besides the first, or null while that is off.
    viewerTracks,
    date,
    time,
    uploader: video.uploader?.username ?? null,
    tags: tags || [],
    game: game || null,
  }
}

/** Save what differs from `s`, and the thumbnail picked. Returns the details as they are
 * now, and the tags that had to be made. */
export const sendDetails = async (id, d, s, thumbnail) => {
  const payload = {}
  if (d.title.trim() !== s.title.trim()) payload.title = d.title.trim() || s.title
  if (d.description !== s.description) payload.description = d.description
  if (d.private !== s.private) payload.private = d.private
  if (d.commentsOff !== s.commentsOff) payload.comments_off = d.commentsOff
  if (JSON.stringify(d.viewerTracks) !== JSON.stringify(s.viewerTracks)) payload.viewer_tracks = d.viewerTracks
  if (d.date !== s.date || (d.date && d.time !== s.time)) payload.recorded_at = d.date ? `${d.date}T${d.time || '00:00'}:00` : ''
  if (Object.keys(payload).length) await VideoService.updateDetails(id, payload)

  const key = (t) => t.name.toLowerCase()
  const before = new Set(s.tags.map(key))
  const after = new Set(d.tags.map(key))
  const added = d.tags.filter((t) => !before.has(key(t)))
  const removed = s.tags.filter((t) => !after.has(key(t)))
  const madeTags = []
  for (const t of added) {
    const tag = t.id ? t : (await TagService.findOrCreateTag(t.name)).data
    await TagService.addTagToVideo(id, tag.id)
    madeTags.push(tag)
  }
  for (const t of removed) await TagService.removeTagFromVideo(id, t.id)

  if ((d.game?.id ?? null) !== (s.game?.id ?? null)) {
    if (d.game) await GameService.linkVideoToGame(id, d.game.id)
    else await GameService.unlinkVideoFromGame(id)
  }
  if (d.uploader !== s.uploader) await Api().post('/api/admin/files/bulk-set-uploader', { video_ids: [id], username: d.uploader })
  if (thumbnail?.file) {
    const form = new FormData()
    form.append('file', thumbnail.file)
    await VideoService.uploadCustomPoster(id, form)
  } else if (thumbnail?.clear) await VideoService.deleteCustomPoster(id)
  const tags = d.tags.map((t) => (t.id ? t : madeTags.find((m) => key(m) === key(t)) || t))
  const next = { ...d, title: payload.title ?? d.title, tags }
  return { next, madeTags }
}
