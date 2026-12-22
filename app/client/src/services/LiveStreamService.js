import Api from './Api'

// Every room is named by its streamer's username (`room`); a private room's token
// rides on every call as `t` (see api/live_stream.py).
const roomParams = (room, token) => ({ params: { room, ...(token ? { t: token } : {}) } })
const withToken = (token) => (token ? { params: { t: token } } : {})

const service = {
  listStreams() {
    return Api().get('/api/live-stream/streams')
  },
  /** `ticket` is the viewer ticket of the playlist the page is playing, if any: it
   * shows the viewer is in already, so the viewer limit doesn't turn them out. */
  getStatus(room, token, ticket) {
    const config = roomParams(room, token)
    if (ticket) config.params.ticket = ticket
    return Api().get('/api/live-stream/status', config)
  },
  updateRoom(room, changes) {
    return Api().put('/api/live-stream/room', changes, roomParams(room))
  },
  getRoomLink(room) {
    return Api().get('/api/live-stream/room/link', roomParams(room))
  },
  regenerateRoomLink(room) {
    return Api().post('/api/live-stream/room/link', {}, roomParams(room))
  },
  getChatTicket(room, token, name) {
    return Api().post('/api/live-stream/chat-ticket', name == null ? {} : { name }, roomParams(room, token))
  },
  /** One room's VODs, or with no room the latest from every room you can see. */
  listVods(room, token) {
    return Api().get('/api/live-stream/vods', room ? roomParams(room, token) : {})
  },
  getVod(id, token) {
    return Api().get(`/api/live-stream/vods/${id}`, withToken(token))
  },
  /** Chat's emotes: [{code, id, animated}]. */
  getEmotes() {
    return Api().get('/api/live-stream/emotes')
  },
  /** Admins: how many emote images the server has ({cached, total, running, failed}). */
  getEmoteCache() {
    return Api().get('/api/live-stream/emotes/cache')
  },
  /** Admins: fetch every emote's images into the server's cache now. */
  downloadEmotes() {
    return Api().post('/api/live-stream/emotes/download')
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
  getStreamers() {
    return Api().get('/api/live-stream/streamers')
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
