import Api from './Api'

// A private room's token rides on every call as `t` (see api/live_stream.py).
const withToken = (token) => (token ? { params: { t: token } } : {})

const service = {
  getStatus(token) {
    return Api().get('/api/live-stream/status', withToken(token))
  },
  updateRoom(changes) {
    return Api().put('/api/live-stream/room', changes)
  },
  getChatTicket(token, name) {
    return Api().post('/api/live-stream/chat-ticket', name == null ? {} : { name }, withToken(token))
  },
  listVods(token) {
    return Api().get('/api/live-stream/vods', withToken(token))
  },
  getVod(id, token) {
    return Api().get(`/api/live-stream/vods/${id}`, withToken(token))
  },
  getVodChat(id, token) {
    return Api().get(`/api/live-stream/vods/${id}/chat`, withToken(token))
  },
  updateVod(id, changes) {
    return Api().put(`/api/live-stream/vods/${id}`, changes)
  },
  deleteVod(id) {
    return Api().delete(`/api/live-stream/vods/${id}`)
  },
  getKey() {
    return Api().get('/api/live-stream/key')
  },
  regenerateKey() {
    return Api().post('/api/live-stream/key')
  },
  getRoomLink() {
    return Api().get('/api/live-stream/room-link')
  },
  regenerateRoomLink() {
    return Api().post('/api/live-stream/room-link')
  },
  checkBucket() {
    return Api().post('/api/live-stream/bucket-check')
  },
  getModerators() {
    return Api().get('/api/live-stream/moderators')
  },
  getRestrictions() {
    return Api().get('/api/live-stream/restrictions')
  },
  liftRestriction(id) {
    return Api().delete(`/api/live-stream/restrictions/${id}`)
  },
}

export default service
