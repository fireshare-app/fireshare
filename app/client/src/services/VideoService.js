import Api, { postForm } from './Api'

// A file sent whole can take as long as it takes.
const WHOLE_UPLOAD_TIMEOUT_MS = 999999999
// One hour: a part sent alongside others shares the connection's speed with
// them, so it takes several times longer than it would alone.
const CHUNK_TIMEOUT_MS = 60 * 60 * 1000

const service = {
  getVideos(sort = 'updated_at desc') {
    return Api().get('/api/videos', {
      params: {
        sort,
      },
    })
  },
  // The Home feed: the same list, unless "Home Shows Only Your Own Uploads" is
  // on, when the server narrows it to the signed-in user's own uploads.
  getHomeVideos(sort = 'updated_at desc') {
    return Api().get('/api/videos', {
      params: {
        sort,
        feed: 'home',
      },
    })
  },
  getPublicVideos(sort = 'updated_at desc') {
    return Api().get('/api/videos/public', {
      params: {
        sort,
      },
    })
  },
  /** `share`: the token of the share link it was opened with. */
  getDetails(id, share) {
    return Api().get(`/api/video/details/${id}`, { params: share ? { share } : undefined })
  },
  /** What surrounds it: { session, game, collections, file }. */
  getContext(id) {
    return Api().get(`/api/video/${id}/context`)
  },
  getRandomVideo() {
    return Api().get('/api/video/random')
  },
  getRandomPublicVideo() {
    return Api().get('/api/video/public/random')
  },
  getSuggestions(videoId, count = 6) {
    return Api().get('/api/video/suggestions', {
      params: { video_id: videoId, count },
    })
  },
  getViews(id) {
    return Api().get(`/api/video/${id}/views`)
  },
  // How much an upload may add to the server's disk now; see common/uploadLimits.js.
  getUploadRoom() {
    return Api().get('/api/upload-room')
  },
  getUploadFolders() {
    return Api().get('/api/upload-folders')
  },
  getPublicUploadFolders() {
    return Api().get('/api/upload-folders/public')
  },
  updateTitle(id, title) {
    return Api().put(`/api/video/details/${id}`, {
      title,
    })
  },
  updatePrivacy(id, value) {
    return Api().put(`/api/video/details/${id}`, {
      private: value,
    })
  },
  updateDetails(id, details) {
    return Api().put(`/api/video/details/${id}`, {
      ...details,
    })
  },
  addView(id, share) {
    return Api().post(`/api/video/view`, {
      video_id: id,
      share: share || undefined,
    })
  },
  delete(id) {
    return Api().delete(`/api/video/delete/${id}`)
  },
  move(id, folder) {
    return Api().post(`/api/video/move/${id}`, { folder })
  },
  upload(formData, onProgress) {
    return postForm('/api/upload', formData, { timeout: WHOLE_UPLOAD_TIMEOUT_MS, onProgress })
  },
  publicUpload(formData, onProgress) {
    return postForm('/api/upload/public', formData, { timeout: WHOLE_UPLOAD_TIMEOUT_MS, onProgress })
  },
  // One part of a chunked upload. onProgress gets the share of this part sent so
  // far, from 0 to 1. The upload card sends several parts at once, and each can
  // wait in the browser's queue behind the others, so the timeout is generous.
  uploadChunked(formData, onProgress) {
    return postForm('/api/uploadChunked', formData, { timeout: CHUNK_TIMEOUT_MS, onProgress })
  },
  publicUploadChunked(formData, onProgress) {
    return postForm('/api/uploadChunked/public', formData, { timeout: CHUNK_TIMEOUT_MS, onProgress })
  },
  scan() {
    return Api().get('/api/manual/scan')
  },
  scanGames() {
    return Api().get('/api/manual/scan-games')
  },
  scanDates() {
    return Api().get('/api/manual/scan-dates')
  },
  rescanDates() {
    return Api().get('/api/manual/rescan-dates')
  },
  scanFolders() {
    return Api().get('/api/manual/scan-folders')
  },
  // Put back the processed directory's links, then scan to make previews and transcodes again.
  rebuildProcessed() {
    return Api().post('/api/manual/rebuild-processed')
  },
  // Move each video's index to the front of its file, so it starts and seeks sooner.
  startFaststart() {
    return Api().post('/api/manual/faststart')
  },
  getFaststartStatus() {
    return Api().get('/api/manual/faststart')
  },
  // Keep one entry for each video and image the library lists more than once.
  mergeDuplicates() {
    return Api().post('/api/manual/merge-duplicates')
  },
  getGameSuggestion(videoId) {
    return Api().get(`/api/videos/${videoId}/game/suggestion`)
  },
  rejectGameSuggestion(videoId) {
    return Api().delete(`/api/videos/${videoId}/game/suggestion`)
  },
  getTonemapCapabilities() {
    return Api().get('/api/video/tonemap/capabilities')
  },
  getTonemapFrames(id, count = 3) {
    return Api().get(`/api/video/${id}/tonemap/frames`, { params: { count } })
  },
  // Apply an operator, or null to remove the SDR copy. The server rebuilds in the background.
  setTonemap(id, tonemap) {
    return Api().put(`/api/video/details/${id}`, { tonemap })
  },
  uploadCustomPoster(id, formData) {
    return Api().post(`/api/video/${id}/poster/custom`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
  deleteCustomPoster(id) {
    return Api().delete(`/api/video/${id}/poster/custom`)
  },
  unlockVideo(videoId, password) {
    return Api().post(`/api/video/${videoId}/unlock`, { password })
  },
  // How far the signed-in account has got: {position, duration, ended?} or {watched}.
  recordWatch(videoId, body) {
    return Api().post(`/api/video/${videoId}/watch`, body)
  },
  setPassword(videoId, password) {
    return Api().put(`/api/video/details/${videoId}`, { password })
  },
  generatePassword(videoId) {
    return Api().put(`/api/video/details/${videoId}`, { password: '__autogenerate__' })
  },
  removePassword(videoId) {
    return Api().put(`/api/video/details/${videoId}`, { remove_password: true })
  },
}

export default service
