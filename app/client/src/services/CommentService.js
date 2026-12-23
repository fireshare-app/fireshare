import Api from './Api'

// Comments and reactions under videos, and who is timed out or banned (which live chat
// shares).
const service = {
  /** A page of threads; the first one also has the reactions and what the visitor may do. */
  list(videoId, { sort, after } = {}) {
    return Api().get(`/api/video/${videoId}/comments`, { params: { sort, after } })
  },
  /** `name` is a guest's; an account's comment is under its own. */
  add(videoId, { text, parentId, name }) {
    return Api().post(`/api/video/${videoId}/comments`, { text, parent_id: parentId ?? null, name })
  },
  edit(id, text) {
    return Api().put(`/api/comments/${id}`, { text })
  },
  remove(id) {
    return Api().delete(`/api/comments/${id}`)
  },
  /** Time out the comment's writer for this many seconds, or ban them with null. */
  restrict(id, seconds) {
    return Api().post(`/api/comments/${id}/restrict`, seconds === null ? { ban: true } : { seconds })
  },
  react(videoId, kind, on) {
    return Api().put(`/api/video/${videoId}/reactions`, { kind, on })
  },
  getRestrictions() {
    return Api().get('/api/restrictions')
  },
  liftRestriction(id) {
    return Api().delete(`/api/restrictions/${id}`)
  },
}

export default service
