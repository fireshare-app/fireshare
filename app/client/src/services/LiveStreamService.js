import Api from './Api'

const service = {
  getStatus() {
    return Api().get('/api/live-stream/status')
  },
  getKey() {
    return Api().get('/api/live-stream/key')
  },
  regenerateKey() {
    return Api().post('/api/live-stream/key')
  },
}

export default service
