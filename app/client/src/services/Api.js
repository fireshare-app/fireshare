import axios from 'axios'
import { getUrl } from '../common/utils'
import { forgetLists } from '../common/lastLists'

const URL = getUrl()

const controller = new AbortController()

const instance = axios.create({
  baseURL: URL,
  timeout: 25000,
})

instance.interceptors.request.use((config) => {
  config.signal = controller.signal
  return config
})

// Counting a view or keeping the place in a video changes nothing that a page lists.
const WATCHING = /\/(view|watch)$/

instance.interceptors.response.use(
  (response) => {
    const { method, url } = response.config
    if (method !== 'get' && !WATCHING.test(url)) forgetLists()
    return response
  },
  (error) => {
    if (!axios.isCancel(error)) {
      if (error.response?.status === 401) {
        // window.location.href = '/login'
      }
      return Promise.reject(error)
    }
    return null
  },
)
const Api = () => {
  instance.defaults.withCredentials = true
  return instance
}

// Posts a multipart form, for uploads. onProgress, when given, is called as the
// body is sent with the share sent so far (0 to 1) and the sizes in MB:
// onProgress(share, { loaded, total }).
export const postForm = (url, formData, { timeout, onProgress } = {}) =>
  Api().post(url, formData, {
    timeout,
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: (progressEvent) => {
      if (!onProgress || !progressEvent.total) return
      onProgress(progressEvent.loaded / progressEvent.total, {
        loaded: progressEvent.loaded / Math.pow(10, 6),
        total: progressEvent.total / Math.pow(10, 6),
      })
    },
  })

export default Api
