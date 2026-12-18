import React from 'react'
import Box from '@mui/material/Box'
import { UserService } from '../../services'
import SnackbarAlert from '../alert/SnackbarAlert'
import { SettingsSection, SettingsCard, Field, TextInput, SButton, SETTINGS_COLORS as C } from './SettingsUI'
import { PASSWORD_MIN_LENGTH } from '../../common/constants'

const ChangePassword = () => {
  const [current, setCurrent] = React.useState('')
  const [next, setNext] = React.useState('')
  const [confirm, setConfirm] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState(null)
  const [alert, setAlert] = React.useState({ open: false })

  const tooShort = next.length > 0 && next.length < PASSWORD_MIN_LENGTH
  const mismatch = confirm.length > 0 && next !== confirm
  const sameAsOld = next.length > 0 && next === current
  const canSubmit = current.length > 0 && next.length >= PASSWORD_MIN_LENGTH && next === confirm && !sameAsOld && !busy

  const submit = async (event) => {
    event.preventDefault()
    if (!canSubmit) return
    setBusy(true)
    setError(null)
    try {
      await UserService.changePassword(current, next)
      setCurrent('')
      setNext('')
      setConfirm('')
      setAlert({ open: true, type: 'success', message: 'Password changed.' })
    } catch (err) {
      setError(err.response?.data?.error || 'Could not change your password.')
    }
    setBusy(false)
  }

  return (
    <SettingsSection title="Password">
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert({ ...alert, open })}>
        {alert.message}
      </SnackbarAlert>
      <SettingsCard>
        <Box
          component="form"
          onSubmit={submit}
          sx={{ display: 'flex', flexDirection: 'column', gap: 2, p: { xs: '16px', sm: '20px' }, maxWidth: 460 }}
        >
          <Field label="Current password" htmlFor="pw-cur">
            <TextInput
              id="pw-cur"
              type="password"
              autoComplete="current-password"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
          </Field>
          <Field
            label="New password"
            htmlFor="pw-new"
            error={
              sameAsOld
                ? 'Choose something different from your current password.'
                : tooShort
                  ? `At least ${PASSWORD_MIN_LENGTH} characters.`
                  : null
            }
            hint={`At least ${PASSWORD_MIN_LENGTH} characters, and different from your current one.`}
          >
            <TextInput
              id="pw-new"
              type="password"
              autoComplete="new-password"
              error={tooShort || sameAsOld}
              value={next}
              onChange={(e) => setNext(e.target.value)}
            />
          </Field>
          <Field label="Confirm new password" htmlFor="pw-confirm" error={mismatch && "The passwords don't match."}>
            <TextInput
              id="pw-confirm"
              type="password"
              autoComplete="new-password"
              error={mismatch}
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
            />
          </Field>
          {error && (
            <Box role="alert" sx={{ fontSize: 13, color: C.danger }}>
              {error}
            </Box>
          )}
          <Box>
            <SButton type="submit" variant="primary" disabled={!canSubmit}>
              {busy ? 'Changing…' : 'Change password'}
            </SButton>
          </Box>
        </Box>
      </SettingsCard>
    </SettingsSection>
  )
}

export default ChangePassword
