import Api from './Api'

// items everywhere: [{ type: 'video' | 'image', id }]
const plain = (items) => items.map(({ type, id }) => ({ type, id }))

// Large selections move many files, which can outlast the usual timeout.
const SLOW = { timeout: 120000 }

const service = {
  list() {
    return Api().get('/api/trash')
  },
  // How much is in the trash, and how many items a shorter setting would delete now.
  summary(days) {
    return Api().get('/api/trash/summary', { params: { days } })
  },
  // Moves media to the trash. With the trash off the server answers 409 `trash_off`
  // unless forGood says the question was asked.
  deleteMedia(items, forGood = false) {
    return Api().post('/api/media/delete', { items: plain(items), for_good: forGood }, SLOW)
  },
  restore(items) {
    return Api().post('/api/trash/restore', { items: plain(items) }, SLOW)
  },
  purge(items) {
    return Api().post('/api/trash/delete', { items: plain(items) }, SLOW)
  },
  empty(scope) {
    return Api().post('/api/trash/empty', { scope }, SLOW)
  },
}

export default service
