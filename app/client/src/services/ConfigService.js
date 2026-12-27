import Api from './Api'

const service = {
  getConfig() {
    return Api().get('/api/config')
  },
  getAdminConfig() {
    return Api().get('/api/admin/config')
  },
  getClientAddress() {
    return Api().get('/api/admin/client-address')
  },
  updateConfig(config) {
    return Api().put('/api/admin/config', {
      config,
    })
  },
  resetDatabase(options) {
    const payload = options ? { options } : undefined
    return Api().post('/api/admin/reset-database', payload)
  },
  startTranscoding() {
    return Api().post('/api/admin/transcoding/start')
  },
  startTranscodingVideo(id) {
    return Api().post(`/api/admin/transcoding/start/${id}`)
  },
  cancelTranscoding() {
    return Api().post('/api/admin/transcoding/cancel')
  },
  getLiveCacheUsage() {
    return Api().get('/api/admin/live/cache')
  },
  clearLiveCache() {
    return Api().post('/api/admin/live/cache/clear')
  },
}

export default service
