import Api from './Api'

// Comments and reactions under videos, and who is timed out or banned (which live chat
// shares).

/** The comments of one place: `all` is the address of the list, and `one` of each in it. */
const place = (all, one) => ({
  /** A page of threads; the first one also has what the visitor may do. */
  list: ({ sort, after } = {}) => Api().get(all, { params: { sort, after } }),
  /** `name` is a guest's; an account's comment is under its own. */
  add: ({ text, parentId, name }) => Api().post(all, { text, parent_id: parentId ?? null, name }),
  edit: (id, text) => Api().put(`${one}/${id}`, { text }),
  remove: (id) => Api().delete(`${one}/${id}`),
  /** Time out the comment's writer for this many seconds, or ban them with null. */
  restrict: (id, seconds) => Api().post(`${one}/${id}/restrict`, seconds === null ? { ban: true } : { seconds }),
})

const service = {
  /** Under a video, on its own page. */
  onVideo: (videoId) => place(`/api/video/${videoId}/comments`, '/api/comments'),
  /** Under a video in one collection, which has comments of its own. `id` is the video's in
   * the collection. */
  inCollection(uuid, id) {
    const all = `/api/collections/${encodeURIComponent(uuid)}/videos/${encodeURIComponent(id)}/comments`
    return place(all, all)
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
