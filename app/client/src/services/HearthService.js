import Api from './Api'

const service = {
  /** Whether the voice server is running: { voice, running, error, udp_port, tcp_port }. */
  checkVoice() {
    return Api().get('/api/hearth/check')
  },
}

export default service
