import Api from './Api'

// Moments in a video: the ones its editors add, and the comments that start with a time.
const service = {
  list(videoId) {
    return Api().get(`/api/video/${videoId}/moments`)
  },
  add(videoId, { at, text }) {
    return Api().post(`/api/video/${videoId}/moments`, { at, text })
  },
  /** Change an editor's moment: `at`, `text` or both. A comment's is changed as the comment. */
  update(id, changes) {
    return Api().put(`/api/moments/${id}`, changes)
  },
  remove(id) {
    return Api().delete(`/api/moments/${id}`)
  },
}

export default service
