import Api from './Api'

const service = {
  getState() {
    return Api().get('/api/admin/setup')
  },
  updateState(patch) {
    return Api().put('/api/admin/setup', patch)
  },
}

export default service
