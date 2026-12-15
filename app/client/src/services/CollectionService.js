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
  // A collection's videos go by their `id` in it, never by the video's own id
  // (see getCollectionVideoBase).
  removeVideo(uuid, id) {
    return Api().delete(`${base(uuid)}/videos/${encodeURIComponent(id)}`)
  },
  setOrder(uuid, ids) {
    return Api().put(`${base(uuid)}/order`, { ids })
  },
  addView(uuid, id) {
    return Api().post(`${base(uuid)}/videos/${encodeURIComponent(id)}/view`)
  },
  unlockVideo(uuid, id, password) {
    return Api().post(`${base(uuid)}/videos/${encodeURIComponent(id)}/unlock`, { password })
  },
  // How far the signed-in account has got: {position, duration, ended?} or {watched}.
  recordWatch(uuid, id, body) {
    return Api().post(`${base(uuid)}/videos/${encodeURIComponent(id)}/watch`, body)
  },
  watchPath(uuid, id) {
    return `${base(uuid)}/videos/${encodeURIComponent(id)}/watch`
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
