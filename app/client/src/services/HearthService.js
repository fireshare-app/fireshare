import Api from './Api'

const service = {
  /** Whether the voice server is running: { voice, running, error, udp_port, tcp_port }. */
  checkVoice() {
    return Api().get('/api/hearth/check')
  },
  /** What the page about Hearth shows of this server: { name, picture, invite }. */
  getPage() {
    return Api().get('/api/hearth-page')
  },
  /** Every invite, for an administrator. A permanent one has a `link`, the end of its address. */
  getInvites() {
    return Api().get('/api/app/invites')
  },
}

export default service
