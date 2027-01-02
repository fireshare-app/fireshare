import React from 'react'
import { Link as RouterLink, useNavigate } from 'react-router-dom'
import { Box, Typography, TextField, Button, Divider } from '@mui/material'
import { AuthService } from '../../services'
import { loadUiConfig } from '../../common/uiConfig'
import { signupLabel } from '../../common/signup'
import SnackbarAlert from '../alert/SnackbarAlert'
import logo from '../../assets/logo.png'

const inputSx = {
  '& .MuiOutlinedInput-root': {
    color: 'rgb(var(--fs-text))',
    bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.039)',
    borderRadius: '10px',
    '& fieldset': { borderColor: 'rgb(var(--fs-line) / 0.2)' },
    '&:hover fieldset': { borderColor: 'rgb(var(--fs-line) / 0.4)' },
    '&.Mui-focused fieldset': { borderColor: 'rgb(var(--fs-accent))' },
  },
  '& .MuiInputLabel-root': {
    color: 'rgb(var(--fs-quiet, var(--fs-line) / 0.5))',
    '&.Mui-focused': { color: 'rgb(var(--fs-accent))' },
  },
}

const submitButtonSx = {
  mt: 1,
  py: 1.25,
  borderRadius: '10px',
  fontSize: 15,
  fontWeight: 600,
  textTransform: 'none',
  bgcolor: 'rgb(var(--fs-accent-strong))',
  '&:hover': { bgcolor: 'rgb(var(--fs-button-hover))' },
  '&.Mui-disabled': { bgcolor: 'rgb(var(--fs-accent-strong) / 0.2)', color: 'rgb(var(--fs-text) / max(0.3, var(--fs-least, 0)))' },
}

// Where to go after signing in: the page that sent the visitor here, when it is a
// path on this site. Anything else (another origin, "//host") goes home.
export const nextPath = () => {
  const next = new URLSearchParams(window.location.search).get('next')
  return next && next.startsWith('/') && !next.startsWith('//') && !next.startsWith('/\\') ? next : '/'
}

const LoginForm = function () {
  const [username, setUsername] = React.useState('')
  const [password, setPassword] = React.useState('')
  const [step, setStep] = React.useState('credentials')
  const [code, setCode] = React.useState('')
  const [loading, setLoading] = React.useState(false)
  const [alert, setAlert] = React.useState({ open: false })
  // The link to create an account or ask for one, where people can.
  const [signup, setSignup] = React.useState(null)
  const navigate = useNavigate()

  React.useEffect(() => {
    loadUiConfig()
      .then((config) => setSignup(signupLabel(config.account_signup)))
      .catch(() => {})
  }, [])

  function completeLogin() {
    navigate(nextPath())
  }

  function errorMessage(err) {
    const data = err.response?.data
    if (typeof data === 'string' && data) return data
    if (data?.error) return data.error
    return 'An unknown error occurred while trying to log in.'
  }

  async function login() {
    if (!username || !password) {
      setAlert({ type: 'error', message: 'Username and password are required.', open: true })
      return
    }
    setLoading(true)
    try {
      const res = await AuthService.login(username, password)
      if (res.data?.mfa_required) {
        setStep('mfa')
        setCode('')
        setLoading(false)
        return
      }
      await completeLogin()
    } catch (err) {
      const status = err.response?.status
      // 429 carries the throttle's own "try again in N seconds" text, which is the
      // only way the user finds out why a correct password is being refused.
      const showsServerMessage = status === 401 || status === 403 || status === 429
      setAlert({
        type: status === 401 || status === 429 ? 'warning' : 'error',
        message: showsServerMessage ? errorMessage(err) : 'An unknown error occurred while trying to log in.',
        open: true,
      })
      setLoading(false)
    }
  }

  async function verifyCode() {
    if (!code) return
    setLoading(true)
    try {
      await AuthService.loginMfa(code)
      await completeLogin()
    } catch (err) {
      if (err.response?.data?.restart) {
        setStep('credentials')
        setPassword('')
        setCode('')
      } else {
        setCode('')
      }
      setAlert({ type: 'warning', message: errorMessage(err), open: true })
      setLoading(false)
    }
  }

  function backToSignIn() {
    setStep('credentials')
    setPassword('')
    setCode('')
    setAlert({})
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && username && password) {
      e.preventDefault()
      login()
    }
  }

  const handleCodeKeyDown = (e) => {
    if (e.key === 'Enter' && code) {
      e.preventDefault()
      verifyCode()
    }
  }

  return (
    <Box
      sx={{
        width: '100%',
        maxWidth: 400,
        bgcolor: 'rgb(var(--fs-panel))',
        border: '1px solid rgb(var(--fs-line) / 0.12)',
        borderRadius: '16px',
        boxShadow: '0 24px 64px rgba(0, 0, 0, 0.6), 0 0 0 1px rgb(var(--fs-line) / 0.04)',
        p: { xs: 3, sm: 4 },
      }}
    >
      <SnackbarAlert
        severity={alert.type}
        open={alert.open}
        setOpen={(open) => setAlert({ ...alert, open })}
      >
        {alert.message}
      </SnackbarAlert>

      {/* Header */}
      <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', mb: 4 }}>
        <Box component="img" src={logo} alt="Fireshare logo" sx={{ height: 56, mb: 2 }} />
        <Typography
          sx={{ fontWeight: 700, fontSize: 26, color: 'rgb(var(--fs-text))', letterSpacing: '-0.01em', mb: 0.5 }}
        >
          Fireshare
        </Typography>
        <Typography sx={{ fontSize: 13, color: 'rgb(var(--fs-quiet, var(--fs-line) / 0.5))', fontWeight: 400 }}>
          {step === 'mfa' ? 'Two-factor authentication' : 'Sign in to your account'}
        </Typography>
      </Box>

      <Divider sx={{ borderColor: 'rgb(var(--fs-line) / 0.08)', mb: 3 }} />

      {step === 'credentials' ? (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          <TextField
            fullWidth
            id="username"
            label="Username"
            variant="outlined"
            autoFocus
            autoComplete="username"
            value={username}
            onChange={(e) => { setAlert({}); setUsername(e.target.value) }}
            onKeyDown={handleKeyDown}
            sx={inputSx}
          />
          <TextField
            fullWidth
            id="password"
            label="Password"
            type="password"
            variant="outlined"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            onKeyDown={handleKeyDown}
            sx={inputSx}
          />
          <Button
            variant="contained"
            size="large"
            fullWidth
            disabled={!username || !password || loading}
            onClick={login}
            sx={submitButtonSx}
          >
            {loading ? 'Signing in…' : 'Sign in'}
          </Button>
          {signup && (
            <Button
              fullWidth
              component={RouterLink}
              to={`/request-account${window.location.search}`}
              sx={{ textTransform: 'none', color: 'rgb(var(--fs-link))', fontSize: 14 }}
            >
              {signup}
            </Button>
          )}
        </Box>
      ) : (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          <Typography sx={{ fontSize: 13, color: 'rgb(var(--fs-quiet, var(--fs-line) / 0.5))', textAlign: 'center' }}>
            Enter the 6-digit code from your authenticator app.
          </Typography>
          <TextField
            fullWidth
            id="mfa-code"
            label="Authentication code"
            variant="outlined"
            autoFocus
            autoComplete="one-time-code"
            inputProps={{ inputMode: 'numeric', maxLength: 6, style: { letterSpacing: '0.3em', textAlign: 'center' } }}
            value={code}
            onChange={(e) => { setAlert({}); setCode(e.target.value.replace(/\D/g, '')) }}
            onKeyDown={handleCodeKeyDown}
            sx={inputSx}
          />
          <Button
            variant="contained"
            size="large"
            fullWidth
            disabled={!code || loading}
            onClick={verifyCode}
            sx={submitButtonSx}
          >
            {loading ? 'Verifying…' : 'Verify'}
          </Button>
          <Button
            fullWidth
            onClick={backToSignIn}
            sx={{ textTransform: 'none', color: 'rgb(var(--fs-quiet, var(--fs-line) / 0.5))', fontSize: 13 }}
          >
            Back to sign in
          </Button>
        </Box>
      )}
    </Box>
  )
}

export default LoginForm
