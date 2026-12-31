import Api, { postForm } from './Api'

// A file sent whole can take as long as it takes.
const UPLOAD_TIMEOUT_MS = 999999999

const service = {
  getImages(sort = 'updated_at desc') {
    return Api().get('/api/images', { params: { sort } })
  },
  // See VideoService.getHomeVideos.
  getHomeImages(sort = 'updated_at desc') {
    return Api().get('/api/images', { params: { sort, feed: 'home' } })
  },
  getPublicImages(sort = 'updated_at desc') {
    return Api().get('/api/images/public', { params: { sort } })
  },
  scan() {
    return Api().get('/api/manual/scan-images')
  },
  getUploadFolders() {
    return Api().get('/api/upload/image/folders')
  },
  getPublicUploadFolders() {
    return Api().get('/api/upload/image-folders/public')
  },
  getDetails(id) {
    return Api().get(`/api/image/details/${id}`)
  },
  /** What surrounds it: { session, game, recording, colors }. */
  getContext(id) {
    return Api().get(`/api/image/${id}/context`)
  },
  getViews(id) {
    return Api().get(`/api/image/${id}/views`)
  },
  updateDetails(id, details) {
    return Api().put(`/api/image/details/${id}`, { ...details })
  },
  updatePrivacy(id, value) {
    return Api().put(`/api/image/details/${id}`, { private: value })
  },
  addView(id) {
    return Api().post('/api/image/view', { image_id: id })
  },
  delete(id) {
    return Api().delete(`/api/image/delete/${id}`)
  },
  move(id, folder) {
    return Api().post(`/api/image/move/${id}`, { folder })
  },
  getOriginalUrl(id) {
    return `/api/image/original?id=${id}`
  },
  upload(formData, onProgress) {
    return postForm('/api/upload/image', formData, { timeout: UPLOAD_TIMEOUT_MS, onProgress })
  },
  publicUpload(formData, onProgress) {
    return postForm('/api/upload/image/public', formData, { timeout: UPLOAD_TIMEOUT_MS, onProgress })
  },
  linkGame(imageId, gameId) {
    return Api().post(`/api/images/${imageId}/game`, { game_id: gameId })
  },
  getGame(imageId) {
    return Api().get(`/api/images/${imageId}/game`)
  },
  unlinkGame(imageId) {
    return Api().delete(`/api/images/${imageId}/game`)
  },
  addTag(imageId, tagId) {
    return Api().post(`/api/images/${imageId}/tags`, { tag_id: tagId })
  },
  removeTag(imageId, tagId) {
    return Api().delete(`/api/images/${imageId}/tags/${tagId}`)
  },
  getThumbnailUrl(imageId) {
    return `/api/image/thumbnail?id=${imageId}`
  },
  getImageUrl(imageId) {
    return `/api/image?id=${imageId}`
  },
}

export default service
