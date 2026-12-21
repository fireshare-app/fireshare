import Api from './Api'

// The video editor's server side: what it opens with, renders, and the strips of
// frames and sound its timeline draws.
const service = {
  getState(videoId) {
    return Api().get(`/api/video/${videoId}/editor`)
  },
  // edit: the edit list, or null for the whole video. tonemap: an operator, or null,
  // for an HDR video. encoder: auto, gpu or cpu.
  render(videoId, { edit, tonemap, encoder = 'auto', detailsSaved = false }) {
    const body = { edit, encoder, details_saved: detailsSaved }
    if (tonemap !== undefined) body.tonemap = tonemap
    return Api().post(`/api/video/${videoId}/render`, body)
  },
  revert(videoId) {
    return Api().post(`/api/video/${videoId}/revert`)
  },
  getPeaks(videoId, track = null) {
    return Api().get(`/api/video/${videoId}/peaks`, { params: track === null ? {} : { track } })
  },
  listRenders() {
    return Api().get('/api/renders')
  },
  getRender(jobId) {
    return Api().get(`/api/renders/${jobId}`)
  },
  cancelRender(jobId) {
    return Api().post(`/api/renders/${jobId}/cancel`)
  },
  dismissRender(jobId) {
    return Api().post(`/api/renders/${jobId}/dismiss`)
  },
  retryRender(jobId, encoder) {
    return Api().post(`/api/renders/${jobId}/retry`, { encoder })
  },
}

export default service
