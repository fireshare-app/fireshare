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
  /** Has the server make a smaller size of the stream: {state, playlist when it is ready}. */
  askQuality(room, token, height, ticket) {
    return Api().post('/api/live-stream/quality', { height, ticket }, roomParams(room, token))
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
  /** Mark the moment on screen in the stream that is on ({ at, behind }, as for capture). */
  markLive(room, token, moment) {
    return Api().post('/api/live-stream/markers', moment, roomParams(room, token))
  },
  /** Mark a moment of a saved stream, in seconds. */
  addMarker(vodId, at, token, label) {
    return Api().post(`/api/live-stream/vods/${vodId}/markers`, { at, label }, withToken(token))
  },
  renameMarker(id, label) {
    return Api().put(`/api/live-stream/markers/${id}`, { label })
  },
  removeMarker(id) {
    return Api().delete(`/api/live-stream/markers/${id}`)
  },
  /** Keep the last 90 seconds of the stream that is on, up to the frame on screen:
   * { at } its time as the stream gives it, and { behind } how far behind live it is. */
  capture(room, token, moment) {
    return Api().post('/api/live-stream/captures', moment, roomParams(room, token))
  },
  dropCapture(id) {
    return Api().delete(`/api/live-stream/captures/${id}`)
  },
  /** Save part of a capture, or of a saved stream, as a video: { start, end, title, game,
   * game_id, private }. */
  clipCapture(id, clip) {
    return Api().post(`/api/live-stream/captures/${id}/clip`, clip)
  },
  clipVod(id, clip, token) {
    return Api().post(`/api/live-stream/vods/${id}/clip`, clip, withToken(token))
  },
  /** { free_bytes } a new clip of yours may take; null for any number. */
  clipRoom() {
    return Api().get('/api/live-stream/clip-room')
  },
  /** The clips of a room's streams: { clips, total }. */
  listClips(room, token, sort, offset = 0) {
    const config = roomParams(room, token)
    Object.assign(config.params, { sort, offset })
    return Api().get('/api/live-stream/clips', config)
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
}

export default service
