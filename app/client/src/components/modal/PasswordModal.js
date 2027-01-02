import React from 'react'
import { Modal, Box, Typography, Button, Stack, TextField, CircularProgress } from '@mui/material'
import LockIcon from '@mui/icons-material/Lock'
import { VideoService } from '../../services'

const PasswordModal = ({ open, onClose, videoId, onUnlocked }) => {
  const [password, setPassword] = React.useState('')
  const [loading, setLoading] = React.useState(false)
  const [error, setError] = React.useState(null)

  React.useEffect(() => {
    if (!open) {
      setPassword('')
      setError(null)
      setLoading(false)
    }
  }, [open])

  const handleSubmit = async () => {
    if (!password) return
    setLoading(true)
    setError(null)
    try {
      await VideoService.unlockVideo(videoId, password)
      onUnlocked(videoId)
    } catch (err) {
      const messages = { 403: 'Incorrect password.', 429: 'Too many attempts. Try again in a few minutes.' }
      setError(messages[err.response?.status] || 'An error occurred. Please try again.')
      setLoading(false)
    }
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter') handleSubmit()
  }

  return (
    <Modal open={open} onClose={onClose}>
      <Box className="fs-window"
        sx={{
          position: 'absolute',
          top: '50%',
          left: '50%',
          transform: 'translate(-50%, -50%)',
          width: 380,
          maxWidth: 'calc(100vw - 32px)',
          bgcolor: 'rgb(var(--fs-panel))',
          border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)',
          borderRadius: '12px',
          boxShadow: '0 16px 48px #00000099',
          p: 4,
        }}
      >
        <Stack alignItems="center" spacing={2} mb={3}>
          <LockIcon sx={{ fontSize: 40, color: 'rgb(var(--fs-text))' }} />
          <Typography variant="h6" sx={{ fontWeight: 700, color: 'rgb(var(--fs-text))', textAlign: 'center' }}>
            Password Protected
          </Typography>
          <Typography sx={{ fontSize: 14, color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))', textAlign: 'center' }}>
            Enter the password to watch this video.
          </Typography>
        </Stack>
        <TextField
          fullWidth
          type="password"
          placeholder="Password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          onKeyDown={handleKeyDown}
          autoFocus
          error={!!error}
          helperText={error || ''}
          sx={{
            mb: 3,
            '& .MuiOutlinedInput-root': {
              color: 'rgb(var(--fs-text))',
              '& fieldset': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.2)' },
              '&:hover fieldset': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)' },
              '&.Mui-focused fieldset': { borderColor: 'rgb(var(--fs-pale))' },
            },
            '& .MuiFormHelperText-root': { color: 'var(--fs-bad, #EF5350)' },
          }}
        />
        <Stack direction="row" spacing={1.5}>
          <Button
            fullWidth
            variant="outlined"
            onClick={onClose}
            disabled={loading}
            sx={{
              color: 'rgb(var(--fs-text))',
              borderColor: 'rgb(var(--fs-text))',
              '&:hover': { borderColor: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.071)' },
            }}
          >
            Cancel
          </Button>
          <Button
            fullWidth
            variant="contained"
            onClick={handleSubmit}
            disabled={loading || !password}
            sx={{ bgcolor: 'rgb(var(--fs-accent-deep))', '&:hover': { bgcolor: 'rgb(var(--fs-accent-deepest))' } }}
          >
            {loading ? <CircularProgress size={20} sx={{ color: 'rgb(var(--fs-text))' }} /> : 'Unlock'}
          </Button>
        </Stack>
      </Box>
    </Modal>
  )
}

export default PasswordModal
