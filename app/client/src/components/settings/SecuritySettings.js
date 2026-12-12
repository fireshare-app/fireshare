import React from 'react'
import {
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  TextField,
  Typography,
} from '@mui/material'
import { AuthService } from '../../services'
import SnackbarAlert from '../alert/SnackbarAlert'
import { dialogPaperSx, dialogTitleSx, inputSx, helperTextSx } from '../../common/modalStyles'
import { SettingsSection, SettingsCard, SettingRow, IconTile, Pill, SButton } from './SettingsUI'
import { PhoneCheckIcon } from './settingsIcons'

const SecuritySettings = () => {
  const [status, setStatus] = React.useState(null)
  const [setupData, setSetupData] = React.useState(null)
  const [enableOpen, setEnableOpen] = React.useState(false)
  const [disableOpen, setDisableOpen] = React.useState(false)
  const [code, setCode] = React.useState('')
  const [loading, setLoading] = React.useState(false)
  const [alert, setAlert] = React.useState({ open: false })

  const fetchStatus = React.useCallback(async () => {
    try {
      setStatus((await AuthService.getMfaStatus()).data)
    } catch (err) {
      setAlert({ type: 'error', message: 'Failed to load two-factor authentication status.', open: true })
    }
  }, [])

  React.useEffect(() => {
    fetchStatus()
  }, [fetchStatus])

  const errorMessage = (err, fallback) => err.response?.data?.error || fallback

  const handleEnableClick = async () => {
    setLoading(true)
    try {
      setSetupData((await AuthService.setupMfa()).data)
      setCode('')
      setEnableOpen(true)
    } catch (err) {
      setAlert({ type: 'error', message: errorMessage(err, 'Failed to start two-factor setup.'), open: true })
    }
    setLoading(false)
  }

  const handleConfirm = async () => {
    setLoading(true)
    try {
      await AuthService.confirmMfa(code)
      setEnableOpen(false)
      setSetupData(null)
      setAlert({ type: 'success', message: 'Two-factor authentication is now enabled.', open: true })
      await fetchStatus()
    } catch (err) {
      setAlert({ type: 'error', message: errorMessage(err, 'Failed to enable two-factor authentication.'), open: true })
    }
    setLoading(false)
  }

  const handleDisable = async () => {
    setLoading(true)
    try {
      await AuthService.disableMfa(code)
      setDisableOpen(false)
      setAlert({ type: 'success', message: 'Two-factor authentication has been disabled.', open: true })
      await fetchStatus()
    } catch (err) {
      setAlert({
        type: 'error',
        message: errorMessage(err, 'Failed to disable two-factor authentication.'),
        open: true,
      })
    }
    setLoading(false)
  }

  const codeField = (onSubmit) => (
    <TextField
      fullWidth
      size="small"
      label="6-digit code"
      autoFocus
      autoComplete="one-time-code"
      inputProps={{ inputMode: 'numeric', maxLength: 6, style: { letterSpacing: '0.3em', textAlign: 'center' } }}
      value={code}
      onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
      onKeyDown={(e) => {
        if (e.key === 'Enter' && code) {
          e.preventDefault()
          onSubmit()
        }
      }}
      sx={{ ...inputSx, mt: 2 }}
    />
  )

  const enabled = Boolean(status?.enabled)

  return (
    <SettingsSection title="Two-factor authentication">
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert({ ...alert, open })}>
        {alert.message}
      </SnackbarAlert>

      <SettingsCard>
        <SettingRow
          sx={{ flexWrap: 'wrap' }}
          icon={
            <IconTile>
              <PhoneCheckIcon size={20} />
            </IconTile>
          }
          title={
            <>
              Authenticator app
              {status?.supported && (enabled ? <Pill tone="on">On</Pill> : <Pill tone="off">Off</Pill>)}
            </>
          }
          description={
            status && !status.supported
              ? 'Two-factor authentication is turned off in demo mode.'
              : 'Ask for a one-time code from an app like Authy, Bitwarden or Google Authenticator each time you sign in, as well as your password.'
          }
        >
          {!status ? (
            <CircularProgress size={22} />
          ) : !status.supported ? null : enabled ? (
            <SButton
              variant="danger"
              onClick={() => {
                setCode('')
                setDisableOpen(true)
              }}
            >
              Turn off
            </SButton>
          ) : (
            <SButton variant="primary" disabled={loading} onClick={handleEnableClick}>
              Set up
            </SButton>
          )}
        </SettingRow>
      </SettingsCard>

      {/* Enable dialog: QR + confirmation code */}
      <Dialog
        open={enableOpen}
        onClose={() => setEnableOpen(false)}
        PaperProps={{ sx: dialogPaperSx }}
        maxWidth="xs"
        fullWidth
      >
        <DialogTitle sx={dialogTitleSx}>Set up Two-Factor Authentication</DialogTitle>
        <DialogContent>
          <Typography sx={helperTextSx}>
            Scan this QR code with your authenticator app, then enter the 6-digit code it displays to confirm.
          </Typography>
          {setupData && (
            <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', mt: 2 }}>
              <Box
                component="img"
                src={setupData.qr}
                alt="TOTP QR code"
                sx={{ width: 200, height: 200, borderRadius: '8px', bgcolor: 'white', p: 1 }}
              />
              <Typography sx={{ ...helperTextSx, fontSize: 12, mt: 2 }}>
                Can't scan? Enter this key manually:
              </Typography>
              <Typography
                sx={{ fontFamily: 'monospace', fontSize: 13, color: 'white', wordBreak: 'break-all', mt: 0.5 }}
              >
                {setupData.secret}
              </Typography>
            </Box>
          )}
          {codeField(handleConfirm)}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setEnableOpen(false)} sx={{ textTransform: 'none' }}>
            Cancel
          </Button>
          <Button
            variant="contained"
            disabled={code.length !== 6 || loading}
            onClick={handleConfirm}
            sx={{ textTransform: 'none' }}
          >
            {loading ? <CircularProgress size={20} /> : 'Confirm'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Disable dialog: requires a current code */}
      <Dialog
        open={disableOpen}
        onClose={() => setDisableOpen(false)}
        PaperProps={{ sx: dialogPaperSx }}
        maxWidth="xs"
        fullWidth
      >
        <DialogTitle sx={dialogTitleSx}>Disable Two-Factor Authentication</DialogTitle>
        <DialogContent>
          <Typography sx={helperTextSx}>
            Enter a current code from your authenticator app to confirm disabling two-factor authentication.
          </Typography>
          {codeField(handleDisable)}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDisableOpen(false)} sx={{ textTransform: 'none' }}>
            Cancel
          </Button>
          <Button
            variant="contained"
            color="error"
            disabled={code.length !== 6 || loading}
            onClick={handleDisable}
            sx={{ textTransform: 'none' }}
          >
            {loading ? <CircularProgress size={20} /> : 'Disable'}
          </Button>
        </DialogActions>
      </Dialog>
    </SettingsSection>
  )
}

export default SecuritySettings
