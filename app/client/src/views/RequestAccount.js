import React from 'react'
import { Link as RouterLink, Navigate } from 'react-router-dom'
import { Box, Button, Paper, Stack, TextField, Typography } from '@mui/material'
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline'
import AddAPhotoOutlinedIcon from '@mui/icons-material/AddAPhotoOutlined'
import { UserService } from '../services'
import { loadUiConfig } from '../common/uiConfig'
import { DisableDragDrop } from '../components/utils/GlobalDragDropOverlay'
import UserAvatar from '../components/user/UserAvatar'
import { inputSx, helperTextSx } from '../common/modalStyles'
import {
  BIO_MAX,
  DISPLAY_NAME_MAX,
  PASSWORD_MIN_LENGTH,
  USERNAME_MAX,
  USERNAME_MIN,
  displayNameError,
} from '../common/constants'

// Asking for an account, where an administrator lets people (Settings → Access). They
// approve it before it can be signed in to.
const RequestAccount = ({ authenticated, account, loginAllowed }) => {
  const [offered, setOffered] = React.useState(null)
  const [form, setForm] = React.useState({ username: '', displayName: '', bio: '', password: '', confirm: '' })
  const [picture, setPicture] = React.useState(null)
  const [pictureUrl, setPictureUrl] = React.useState(null)
  const [submitting, setSubmitting] = React.useState(false)
  const [error, setError] = React.useState(null)
  const [done, setDone] = React.useState(false)
  const fileRef = React.useRef(null)

  React.useEffect(() => {
    loadUiConfig()
      .then((config) => setOffered(Boolean(config.account_requests)))
      .catch(() => setOffered(false))
  }, [])

  React.useEffect(() => {
    if (!picture) {
      setPictureUrl(null)
      return undefined
    }
    const url = URL.createObjectURL(picture)
    setPictureUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [picture])

  if (authenticated || account) return <Navigate to="/" replace />
  if (loginAllowed === false) return <Navigate to="/" replace />
  if (offered === null) return null
  if (!offered) return <Navigate to="/login" replace />

  const set = (key) => (e) => {
    const { value } = e.target
    setForm((f) => ({ ...f, [key]: value }))
  }
  const username = form.username.trim()
  const tooShort = form.password.length > 0 && form.password.length < PASSWORD_MIN_LENGTH
  const mismatch = form.confirm.length > 0 && form.password !== form.confirm
  const nameTooShort = username.length > 0 && username.length < USERNAME_MIN
  const displayNameProblem = displayNameError(form.displayName)
  const canSubmit =
    username.length >= USERNAME_MIN &&
    !displayNameProblem &&
    form.password.length >= PASSWORD_MIN_LENGTH &&
    form.password === form.confirm &&
    !submitting

  const submit = async (event) => {
    event.preventDefault()
    if (!canSubmit) return
    setSubmitting(true)
    setError(null)
    try {
      await UserService.requestAccount({
        username,
        password: form.password,
        display_name: form.displayName.trim(),
        bio: form.bio.trim(),
        file: picture,
      })
      setDone(true)
    } catch (err) {
      setError(err.response?.data?.error || 'Could not send your request. Try again.')
    }
    setSubmitting(false)
  }

  return (
    <DisableDragDrop>
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          minHeight: '100%',
          px: 2,
          py: 6,
          background: `
            radial-gradient(ellipse 80% 50% at 50% -10%, rgba(38, 132, 255, 0.12) 0%, transparent 70%),
            #001E3C
          `,
        }}
      >
        <Paper
          variant="outlined"
          sx={{ width: '100%', maxWidth: 460, p: { xs: 3, sm: 3.5 }, borderColor: '#1E4976', bgcolor: '#0A1929' }}
        >
          {done ? (
            <Stack spacing={2} alignItems="center" sx={{ textAlign: 'center', py: 2 }}>
              <CheckCircleOutlineIcon sx={{ fontSize: 46, color: '#1DB45A' }} />
              <Typography sx={{ fontSize: 19, fontWeight: 700 }}>Request sent</Typography>
              <Typography sx={{ fontSize: 13.5, color: '#B2BAC2' }}>
                An administrator has to approve your account. Once they have, sign in as{' '}
                <Box component="span" sx={{ fontFamily: 'monospace', color: '#66B2FF' }}>
                  {username}
                </Box>{' '}
                with the password you chose.
              </Typography>
              <Button component={RouterLink} to="/" variant="outlined" sx={{ mt: 1 }}>
                Go to the home page
              </Button>
            </Stack>
          ) : (
            <Box component="form" onSubmit={submit}>
              <Stack spacing={2.25}>
                <Stack spacing={0.75} alignItems="center" sx={{ textAlign: 'center' }}>
                  <Typography sx={{ fontSize: 20, fontWeight: 700 }}>Request an account</Typography>
                  <Typography sx={{ fontSize: 13.5, color: '#B2BAC2' }}>
                    An administrator approves it before you can sign in.
                  </Typography>
                </Stack>

                <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                  <UserAvatar
                    user={{ username: username || '?', name: form.displayName || username, avatar_url: pictureUrl }}
                    size={72}
                  />
                  <Box>
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                      <Button
                        size="small"
                        variant="outlined"
                        startIcon={<AddAPhotoOutlinedIcon />}
                        onClick={() => fileRef.current?.click()}
                      >
                        {picture ? 'Change picture' : 'Add a picture'}
                      </Button>
                      {picture && (
                        <Button size="small" onClick={() => setPicture(null)} sx={{ color: '#B2BAC2' }}>
                          Remove
                        </Button>
                      )}
                    </Box>
                    <Typography sx={{ mt: 0.75, fontSize: 12.5, color: '#8A9BAD' }}>Optional, up to 5 MB.</Typography>
                  </Box>
                  <input
                    ref={fileRef}
                    type="file"
                    accept="image/png,image/jpeg,image/webp,image/gif"
                    aria-label="Profile picture"
                    hidden
                    onChange={(e) => {
                      const file = e.target.files?.[0]
                      e.target.value = ''
                      if (file) setPicture(file)
                    }}
                  />
                </Box>

                <TextField
                  label="Username"
                  value={form.username}
                  onChange={set('username')}
                  autoFocus
                  autoComplete="username"
                  inputProps={{ maxLength: USERNAME_MAX }}
                  error={nameTooShort}
                  fullWidth
                  sx={inputSx}
                  helperText="5 to 20 letters, numbers, dots, dashes and underscores. It’s in your profile’s address."
                  FormHelperTextProps={{ sx: helperTextSx }}
                />
                <TextField
                  label="Display name (optional)"
                  value={form.displayName}
                  onChange={set('displayName')}
                  inputProps={{ maxLength: DISPLAY_NAME_MAX }}
                  error={Boolean(displayNameProblem)}
                  helperText={displayNameProblem}
                  FormHelperTextProps={{ sx: helperTextSx }}
                  autoComplete="nickname"
                  fullWidth
                  sx={inputSx}
                />
                <TextField
                  label="Bio (optional)"
                  value={form.bio}
                  onChange={set('bio')}
                  inputProps={{ maxLength: BIO_MAX }}
                  multiline
                  minRows={2}
                  fullWidth
                  sx={inputSx}
                />
                <TextField
                  type="password"
                  label="Password"
                  value={form.password}
                  onChange={set('password')}
                  autoComplete="new-password"
                  fullWidth
                  sx={inputSx}
                  error={tooShort}
                  helperText={`At least ${PASSWORD_MIN_LENGTH} characters.`}
                  FormHelperTextProps={{ sx: helperTextSx }}
                />
                <TextField
                  type="password"
                  label="Confirm password"
                  value={form.confirm}
                  onChange={set('confirm')}
                  autoComplete="new-password"
                  fullWidth
                  sx={inputSx}
                  error={mismatch}
                  helperText={mismatch ? 'Passwords do not match.' : ''}
                  FormHelperTextProps={{ sx: helperTextSx }}
                />

                {error && (
                  <Typography role="alert" sx={{ fontSize: 13, color: '#FF6B6B' }}>
                    {error}
                  </Typography>
                )}

                <Button type="submit" variant="contained" size="large" disabled={!canSubmit} fullWidth>
                  {submitting ? 'Sending…' : 'Send request'}
                </Button>
                <Button component={RouterLink} to="/login" sx={{ color: '#B2BAC2', textTransform: 'none' }}>
                  I already have an account
                </Button>
              </Stack>
            </Box>
          )}
        </Paper>
      </Box>
    </DisableDragDrop>
  )
}

export default RequestAccount
