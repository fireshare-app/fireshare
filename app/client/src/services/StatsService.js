import Api from './Api' // Uses axios setup with baseURL

const StatsService = {
  async getFolderSize(refresh = false) {
    try {
      const res = await Api().get('/api/folder-size', { params: refresh ? { refresh: 1 } : {} })
      return res.data // Return raw data, let component decide how to use
    } catch (error) {
      console.error('Failed to fetch folder size:', error)
      throw error
    }
  },
  getGameScanStatus() {
    return Api().get('/api/scan-games/status')
  },
}

export default StatsService
