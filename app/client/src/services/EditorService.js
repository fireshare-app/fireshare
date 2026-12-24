import Api from './Api'

// The video editor's server side: what it opens with, renders, and the strips of
// frames and sound its timeline draws.
const service = {
  getState(videoId) {
    return Api().get(`/api/video/${videoId}/editor`)
  },
  // edit: the edit list, or null for the whole video. tonemap: an operator, or null,
  // for an HDR video. encoder: auto, gpu or cpu.
  // output: what it becomes. 'replace' this video's version, 'new' a video of its own
  // ({title, private}), 'split' one for each segment ({titles}).
  render(videoId, { edit, tonemap, encoder = 'auto', detailsSaved = false, output = 'replace', ...rest }) {
    const body = { edit, encoder, details_saved: detailsSaved, output, ...rest }
    if (tonemap !== undefined) body.tonemap = tonemap
    return Api().post(`/api/video/${videoId}/render`, body)
  },
  // Whether the server has the memory for a render, before it's asked for one with the same
  // options: {refused, message}, the message null when all is well.
  checkRender(videoId, { edit, tonemap, encoder = 'auto', output = 'replace' }) {
    const body = { edit, encoder, output }
    if (tonemap !== undefined) body.tonemap = tonemap
    return Api().post(`/api/video/${videoId}/render-check`, body)
  },
  revert(videoId) {
    return Api().post(`/api/video/${videoId}/revert`)
  },
  // The first time a video is asked for, the server reads all of its sound, which takes a
  // long video well past the usual timeout.
  getPeaks(videoId, track = null) {
    return Api().get(`/api/video/${videoId}/peaks`, { params: track === null ? {} : { track }, timeout: 600000 })
  },
  // The videos a montage may use, and what the editor needs of one of them.
  getLibrary() {
    return Api().get('/api/editor/library')
  },
  getClipSource(videoId) {
    return Api().get(`/api/video/${videoId}/clip-source`)
  },
  // A text as the render draws it, for a frame w by h: a PNG.
  getText(params) {
    return Api().get('/api/editor/text', { params, responseType: 'blob' })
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
