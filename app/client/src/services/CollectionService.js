import Api from './Api'

const base = (uuid) => `/api/collections/${encodeURIComponent(uuid)}`

const service = {
  getCollections() {
    return Api().get('/api/collections')
  },
  // Every collection, for someone who manages them: what the upload dialog offers.
  getManageableCollections() {
    return Api().get('/api/collections', { params: { manageable: 1 } })
  },
  getCollection(uuid) {
    return Api().get(base(uuid))
  },
  createCollection(data) {
    return Api().post('/api/collections', data)
  },
  updateCollection(uuid, data) {
    return Api().put(base(uuid), data)
  },
  deleteCollection(uuid) {
    return Api().delete(base(uuid))
  },
  unlock(uuid, password) {
    return Api().post(`${base(uuid)}/unlock`, { password })
  },
  addVideos(uuid, videoIds) {
    return Api().post(`${base(uuid)}/videos`, { video_ids: videoIds })
  },
  removeVideo(uuid, videoId) {
    return Api().delete(`${base(uuid)}/videos/${encodeURIComponent(videoId)}`)
  },
  setOrder(uuid, videoIds) {
    return Api().put(`${base(uuid)}/order`, { video_ids: videoIds })
  },
  resetOrder(uuid) {
    return Api().put(`${base(uuid)}/order`, { manual: false })
  },
  uploadThumbnail(uuid, file, crop) {
    const data = new FormData()
    data.append('file', file, file.name)
    if (crop) data.append('crop', JSON.stringify(crop))
    return Api().post(`${base(uuid)}/thumbnail`, data, {
      headers: { 'Content-Type': 'multipart/form-data' },
      // Re-encoded server-side, which can outlast the default timeout on a large image.
      timeout: 60000,
    })
  },
  deleteThumbnail(uuid) {
    return Api().delete(`${base(uuid)}/thumbnail`)
  },
  getMemberOptions() {
    return Api().get('/api/collections/member-options')
  },
}

export default service
