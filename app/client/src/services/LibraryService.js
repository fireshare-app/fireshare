import Api from './Api'

// Library maintenance that spans videos and images alike.
const service = {
  // Progress of the current or last "find moved files" scan, plus how many
  // records are currently missing from disk.
  relinkStatus() {
    return Api().get('/api/manual/relink/status')
  },
  startRelinkScan() {
    return Api().post('/api/manual/relink/scan')
  },
  // items: [{ kind: 'video' | 'image', id, new_path }]. Each file is hashed again
  // before its record is updated, which can take a moment for a long list.
  applyRelink(items) {
    return Api().post('/api/manual/relink/apply', { items }, { timeout: 120000 })
  },
  // What was sent to a room in the desktop app only: { videos, images } as the feeds have them.
  desktopShares() {
    return Api().get('/api/admin/chat-only')
  },
  // items: [{ type: 'video' | 'image', id }]. Resolves with the ids that are in it now.
  async showInLibrary(items) {
    const ids = (type) => items.filter((i) => i.type === type).map((i) => i.id)
    const answers = await Promise.all([
      ids('video').length > 0 &&
        Api().post('/api/admin/files/bulk-set-chat-only', { video_ids: ids('video'), chat_only: false }),
      ids('image').length > 0 &&
        Api().post('/api/admin/image-files/bulk-set-chat-only', { image_ids: ids('image'), chat_only: false }),
    ])
    return answers.flatMap((a) => (a ? a.data.updated : []))
  },
}

export default service
