import React from 'react'
import { useNavigate } from 'react-router-dom'
import { Box, Button, CircularProgress, TextField, Typography } from '@mui/material'
import LockIcon from '@mui/icons-material/Lock'
import GroupIcon from '@mui/icons-material/Group'
import BlockIcon from '@mui/icons-material/Block'
import { CollectionService } from '../../services'
import { adminsOnly } from '../../common/website'
import { collectionThumbnailUrl, placeholderGradient, pluralVideos } from './collectionAccess'

const fieldSx = {
  '& .MuiOutlinedInput-root': {
    color: 'white',
    bgcolor: '#FFFFFF0D',
    '& fieldset': { borderColor: '#FFFFFF33' },
    '&:hover fieldset': { borderColor: '#FFFFFF66' },
    '&.Mui-focused fieldset': { borderColor: 'rgb(var(--fs-pale))' },
  },
  '& .MuiFormHelperText-root': { color: '#EF5350' },
}

/**
 * What a visitor sees in place of a collection they can't open yet: a password
 * prompt, a sign-in prompt, or a plain refusal.
 */
const CollectionLockScreen = ({ reason, collection, onUnlocked }) => {
  const navigate = useNavigate()
  const [password, setPassword] = React.useState('')
  const [error, setError] = React.useState(null)
  const [busy, setBusy] = React.useState(false)
  const thumb = reason === 'password' ? collectionThumbnailUrl(collection) : null

  const unlock = async () => {
    if (!password || busy) return
    setBusy(true)
    setError(null)
    try {
      await CollectionService.unlock(collection.uuid, password)
      onUnlocked()
    } catch (err) {
      const status = err.response?.status
      setError(
        status === 403
          ? 'Incorrect password.'
          : status === 429
            ? 'Too many attempts. Try again in a few minutes.'
            : 'Something went wrong.',
      )
      setBusy(false)
    }
  }

  const Icon = reason === 'password' ? LockIcon : reason === 'login' ? GroupIcon : BlockIcon

  return (
    <Box
      sx={{
        position: 'relative',
        minHeight: 'calc(100vh - 64px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        overflow: 'hidden',
        p: 3,
      }}
    >
      <Box
        sx={{
          position: 'absolute',
          inset: 0,
          background: thumb ? `url(${thumb}) center / cover` : placeholderGradient(collection?.uuid || ''),
          filter: 'blur(24px)',
          transform: 'scale(1.1)',
          opacity: 0.45,
        }}
      />
      <Box sx={{ position: 'absolute', inset: 0, bgcolor: 'rgb(var(--fs-panel) / 0.8)' }} />
      <Box
        sx={{
          position: 'relative',
          width: '100%',
          maxWidth: 380,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 2,
          textAlign: 'center',
        }}
      >
        <Box
          sx={{
            width: 64,
            height: 64,
            borderRadius: '50%',
            bgcolor: '#FFFFFF14',
            border: '1px solid #FFFFFF26',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <Icon sx={{ fontSize: 32, color: 'white' }} />
        </Box>
        {reason === 'password' && (
          <>
            <Box>
              <Typography sx={{ fontWeight: 800, fontSize: 22, color: 'white' }}>{collection?.title}</Typography>
              <Typography sx={{ fontSize: 14, color: '#FFFFFFB3', mt: 0.5 }}>
                {pluralVideos(collection?.video_count)} · Enter the password to watch.
              </Typography>
            </Box>
            <TextField
              fullWidth
              type="password"
              placeholder="Password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && unlock()}
              autoFocus
              error={Boolean(error)}
              helperText={error || ''}
              sx={fieldSx}
            />
            <Button
              fullWidth
              variant="contained"
              onClick={unlock}
              disabled={busy || !password}
              sx={{
                bgcolor: 'rgb(var(--fs-accent-deep))',
                '&:hover': { bgcolor: 'rgb(var(--fs-accent-deepest))' },
                py: 1.25,
              }}
            >
              {busy ? <CircularProgress size={22} sx={{ color: 'white' }} /> : 'Unlock'}
            </Button>
          </>
        )}
        {reason === 'login' && (
          <>
            <Box>
              <Typography sx={{ fontWeight: 800, fontSize: 22, color: 'white' }}>Sign in to watch</Typography>
              <Typography sx={{ fontSize: 14, color: '#FFFFFFB3', mt: 0.5 }}>
                {adminsOnly()
                  ? 'This collection is only for people with an account, and only administrators can use this website.'
                  : 'This collection is only for people with an account.'}
              </Typography>
            </Box>
            <Button
              fullWidth
              variant="contained"
              onClick={() => navigate('/login')}
              sx={{
                bgcolor: 'rgb(var(--fs-accent-deep))',
                '&:hover': { bgcolor: 'rgb(var(--fs-accent-deepest))' },
                py: 1.25,
              }}
            >
              Sign in
            </Button>
          </>
        )}
        {reason === 'forbidden' && (
          <Box>
            <Typography sx={{ fontWeight: 800, fontSize: 22, color: 'white' }}>No access</Typography>
            <Typography sx={{ fontSize: 14, color: '#FFFFFFB3', mt: 0.5 }}>
              This collection hasn’t been shared with your account.
            </Typography>
          </Box>
        )}
      </Box>
    </Box>
  )
}

export default CollectionLockScreen
