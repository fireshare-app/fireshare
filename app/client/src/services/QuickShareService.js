import Api from './Api'

// Quick Share: uploads without an account (/q/<code>), and the administrators' list of them.
// `key` is what the browser that uploaded one was given: with it, it can finish, rename or delete it.
const withKey = (key) => (key ? { headers: { 'X-Quick-Share-Key': key } } : {})

const service = {
  /** The limits, and whether this visitor can upload now (`closed` says why not). */
  info() {
    return Api().get('/api/quick')
  },
  /** `embedded`: from the upload box on another site. */
  begin(name, size, embedded) {
    return Api().post('/api/quick', { name, size, embedded })
  },
  /** One part of the file. Resolves with how much the server has. */
  part(code, key, offset, blob, { signal, onProgress } = {}) {
    // Not through Api(): it sets a time limit and a cancel signal of its own.
    return new Promise((resolve, reject) => {
      const request = new XMLHttpRequest()
      const stop = () => request.abort()
      const fail = (response) => {
        signal?.removeEventListener('abort', stop)
        reject(Object.assign(new Error('The part was not sent'), { response }))
      }
      request.open('PUT', `/api/quick/${code}/data?offset=${offset}`)
      request.setRequestHeader('X-Quick-Share-Key', key)
      request.responseType = 'json'
      request.upload.onprogress = (e) => onProgress?.(e.loaded)
      request.onload = () => {
        const response = { status: request.status, data: request.response }
        if (request.status !== 200) return fail(response)
        signal?.removeEventListener('abort', stop)
        return resolve(response)
      }
      request.onerror = () => fail()
      request.onabort = () => fail()
      signal?.addEventListener('abort', stop)
      request.send(blob)
    })
  },
  finish(code, key) {
    // Reading a long video through can take a while.
    return Api().post(`/api/quick/${code}/finish`, null, { ...withKey(key), timeout: 30 * 60 * 1000 })
  },
  get(code) {
    return Api().get(`/api/quick/${code}`)
  },
  /** `shares`: [{ code, key }]. */
  lookup(shares) {
    return Api().post('/api/quick/lookup', { shares })
  },
  addView(code) {
    return Api().post(`/api/quick/${code}/view`)
  },
  report(code, reason) {
    return Api().post(`/api/quick/${code}/report`, { reason })
  },
  rename(code, key, name) {
    return Api().patch(`/api/quick/${code}`, { name }, withKey(key))
  },
  remove(code, key) {
    return Api().delete(`/api/quick/${code}`, withKey(key))
  },

  list() {
    return Api().get('/api/admin/quick-shares')
  },
  summary() {
    return Api().get('/api/admin/quick-shares/summary')
  },
  removeMany(codes) {
    return Api().post('/api/admin/quick-shares/delete', { codes })
  },
  dismissReports(code) {
    return Api().delete(`/api/admin/quick-shares/${code}/reports`)
  },
  /** `everything` deletes what the address uploaded too. */
  block(ip, everything) {
    return Api().post('/api/admin/quick-shares/blocks', { ip, delete: everything })
  },
  unblock(ip) {
    return Api().delete('/api/admin/quick-shares/blocks', { data: { ip } })
  },
}

export default service
