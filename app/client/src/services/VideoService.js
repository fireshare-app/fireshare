import Api from './Api'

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
  getDetails(id) {
    return Api().get(`/api/video/details/${id}`)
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
  addView(id) {
    return Api().post(`/api/video/view`, {
      video_id: id,
    })
  },
  delete(id) {
    return Api().delete(`/api/video/delete/${id}`)
  },
  move(id, folder) {
    return Api().post(`/api/video/move/${id}`, { folder })
  },
  upload(formData, uploadProgress) {
    return Api().post('/api/upload', formData, {
      timeout: 999999999,
      headers: {
        'Content-Type': 'multipart/form-data',
      },
      onUploadProgress: (progressEvent) => {
        const progress = progressEvent.loaded / progressEvent.total
        uploadProgress(progress, {
          loaded: progressEvent.loaded / Math.pow(10, 6),
          total: progressEvent.total / Math.pow(10, 6),
        })
      },
    })
  },
  publicUpload(formData, uploadProgress) {
    return Api().post('/api/upload/public', formData, {
      timeout: 999999999,
      headers: {
        'Content-Type': 'multipart/form-data',
      },
      onUploadProgress: (progressEvent) => {
        const progress = progressEvent.loaded / progressEvent.total
        console.log(progressEvent)
        uploadProgress(progress, {
          loaded: progressEvent.loaded / Math.pow(10, 6),
          total: progressEvent.total / Math.pow(10, 6),
        })
      },
    })
  },
  // One part of a chunked upload. onProgress gets the share of this part sent so
  // far, from 0 to 1. The upload card sends several parts at once, and each can
  // wait in the browser's queue behind the others, so the timeout is generous.
  uploadChunked(formData, onProgress) {
    return Api().post('/api/uploadChunked', formData, {
      timeout: CHUNK_TIMEOUT_MS,
      headers: {
        'Content-Type': 'multipart/form-data',
      },
      onUploadProgress: (progressEvent) => {
        if (progressEvent.total) onProgress(progressEvent.loaded / progressEvent.total)
      },
    })
  },
  publicUploadChunked(formData, onProgress) {
    return Api().post('/api/uploadChunked/public', formData, {
      timeout: CHUNK_TIMEOUT_MS,
      headers: {
        'Content-Type': 'multipart/form-data',
      },
      onUploadProgress: (progressEvent) => {
        if (progressEvent.total) onProgress(progressEvent.loaded / progressEvent.total)
      },
    })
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
  getGameSuggestion(videoId) {
    return Api().get(`/api/videos/${videoId}/game/suggestion`)
  },
  rejectGameSuggestion(videoId) {
    return Api().delete(`/api/videos/${videoId}/game/suggestion`)
  },
  getTonemapCapabilities() {
    return Api().get('/api/video/tonemap/capabilities')
  },
  // Whether saving this crop (seconds, null for the video's own start or end) would tone
  // map the video: { operator, reason }, operator null when it would not.
  getCropTonemap(id, startTime, endTime) {
    const params = {}
    if (startTime !== null) params.start_time = startTime
    if (endTime !== null) params.end_time = endTime
    return Api().get(`/api/video/${id}/crop/tonemap`, { params })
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
