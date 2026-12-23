import Api from './Api'

// A video's share links and who its own link opens it for (see api/sharing.py). Every one
// answers with how things now stand: { links, links_only, private }.
const service = {
  getLinks(videoId) {
    return Api().get(`/api/video/${videoId}/share-links`)
  },
  /** { hours } or { until }, and a name. The answer also has the new `link`. */
  createLink(videoId, link) {
    return Api().post(`/api/video/${videoId}/share-links`, link)
  },
  /** Turns a working link off; takes one that has ended off the list. */
  endLink(videoId, linkId) {
    return Api().delete(`/api/video/${videoId}/share-links/${linkId}`)
  },
  /** 'anyone' or 'links'. */
  setAccess(videoId, access) {
    return Api().put(`/api/video/${videoId}/link-access`, { access })
  },
  /** Where a copy of the video with another audio track stands: { state, name }. */
  askAudioTrack(videoId, track, quality) {
    return Api().post(`/api/video/${videoId}/audio-track/${track}`, { quality })
  },
}

export default service
