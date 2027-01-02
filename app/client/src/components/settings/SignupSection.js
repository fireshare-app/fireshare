import React from 'react'
import { Button, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from '@mui/material'
import { Note, RadioRows, SButton, SettingRow, SettingsCard, SettingsSection, TextInput } from './SettingsUI'
import PermissionPicker from './PermissionPicker'
import { dialogTitleSx } from '../../common/modalStyles'
import { useMobileFullScreenDialog } from '../../common/utils'
import { APPROVAL, OFF, OPEN, signupOf } from '../../common/signup'
import { UserService } from '../../services'

// Settings › Access › New accounts: who can create one themselves, what it may do, and how many
// there can be before they wait for an administrator (server: signup.py).

/** A whole number from min to max. What is typed counts once it is one. */
function NumberInput({ value, min, max, onChange, ...rest }) {
  const [text, setText] = React.useState(String(value))
  // Changed from outside the field: a discard, or a reload.
  React.useEffect(() => {
    setText((current) => (current !== '' && Number(current) === value ? current : String(value)))
  }, [value])
  return (
    <TextInput
      type="number"
      min={min}
      max={max}
      step={1}
      inputMode="numeric"
      value={text}
      onChange={(e) => {
        setText(e.target.value)
        const number = Number(e.target.value)
        if (e.target.value !== '' && Number.isInteger(number) && number >= min && number <= max) onChange(number)
      }}
      onBlur={() => setText(String(value))}
      sx={{ width: 76 }}
      {...rest}
    />
  )
}

/** What new accounts may do, in words, and a dialog to change it. */
function PermissionsRow({ value, onChange, approval }) {
  const fullScreen = useMobileFullScreenDialog()
  const [access, setAccess] = React.useState(null)
  const [failed, setFailed] = React.useState(false)
  const [picked, setPicked] = React.useState(null)
  React.useEffect(() => {
    UserService.getSignupPermissions()
      .then((res) => setAccess(res.data))
      .catch(() => setFailed(true))
  }, [])

  const names = (access?.permissions || []).filter((p) => value.includes(p.key)).map((p) => p.label)
  return (
    <>
      <SettingRow
        title={approval ? 'What they can do, unless you choose otherwise' : 'What they can do'}
        description={
          failed
            ? 'Could not load the permissions. Reload the page to try again.'
            : access && (names.join(', ') || 'Only look at what is public, comment and react')
        }
        setting="app_config.signup_permissions"
      >
        <SButton disabled={!access} onClick={() => setPicked(value)}>
          Change
        </SButton>
      </SettingRow>
      <Dialog open={Boolean(picked)} onClose={() => setPicked(null)} fullWidth maxWidth="sm" {...fullScreen}>
        <DialogTitle sx={dialogTitleSx}>What new accounts can do</DialogTitle>
        <DialogContent>
          <Typography sx={{ fontSize: 13.5, color: 'rgb(var(--fs-muted))', mb: 2 }}>
            This is for accounts people create themselves, from now on. You can change each one later under Users.
            Permissions over other people’s things, and seeing private media, aren’t offered here.
          </Typography>
          {picked && <PermissionPicker access={access} value={picked} onChange={setPicked} />}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setPicked(null)} sx={{ color: 'rgb(var(--fs-muted))' }}>
            Cancel
          </Button>
          <Button
            variant="contained"
            onClick={() => {
              onChange(picked)
              setPicked(null)
            }}
          >
            Done
          </Button>
        </DialogActions>
      </Dialog>
    </>
  )
}

export default function SignupSection({ draft, setApp, openWebsite }) {
  const app = draft.app_config || {}
  const mode = signupOf(draft)
  const limits = {
    perAddress: app.signup_per_address ?? 1,
    days: app.signup_days ?? 7,
    perHour: app.signup_per_hour ?? 20,
  }

  return (
    <SettingsSection title="New accounts" description="On this website and in Hearth, the desktop app.">
      <SettingsCard>
        <RadioRows
          label="Who can create an account"
          setting="app_config.account_signup"
          value={mode}
          onChange={setApp('account_signup')}
          options={[
            {
              value: OFF,
              label: 'Only people you add or invite',
              description: 'You add them under Users, or send an invite link from Hearth.',
            },
            {
              value: APPROVAL,
              label: 'Anyone, once you approve',
              description: 'People ask for an account. It works after you approve it under Users.',
            },
            {
              value: OPEN,
              label: 'Anyone, right away',
              description: 'People create an account and are in. Unusual ones still wait for you.',
            },
          ]}
        />
      </SettingsCard>
      {mode === OPEN && openWebsite && (
        <Note tone="warn" sx={noteSx}>
          This website is for people with an account, and now anyone can create one. Whatever isn’t private can be seen
          by anyone who does.
        </Note>
      )}
      {mode !== OFF && (
        <SettingsCard>
          <PermissionsRow
            value={app.signup_permissions || []}
            onChange={setApp('signup_permissions')}
            approval={mode === APPROVAL}
          />
          {mode === OPEN && (
            <>
              <SettingRow
                title="Accounts from one address"
                description="After that, more people on the same internet connection wait for you. People who live together count as one."
                htmlFor="signup-per-address"
                setting="app_config.signup_per_address"
                stack
              >
                <NumberInput
                  id="signup-per-address"
                  min={1}
                  max={100}
                  value={limits.perAddress}
                  onChange={setApp('signup_per_address')}
                />
              </SettingRow>
              <SettingRow
                title="Counted over this many days"
                htmlFor="signup-days"
                setting="app_config.signup_days"
                nested
                stack
              >
                <NumberInput id="signup-days" min={1} max={365} value={limits.days} onChange={setApp('signup_days')} />
              </SettingRow>
              <SettingRow
                title="New accounts in an hour, from everywhere"
                description="After that, everyone waits for you until it is quieter. This slows down someone who keeps changing their address."
                htmlFor="signup-per-hour"
                setting="app_config.signup_per_hour"
                stack
              >
                <NumberInput
                  id="signup-per-hour"
                  min={1}
                  max={1000}
                  value={limits.perHour}
                  onChange={setApp('signup_per_hour')}
                />
              </SettingRow>
            </>
          )}
        </SettingsCard>
      )}
      {mode === OPEN && (
        <Note tone="blue" sx={noteSx}>
          Check that your own address is right under Visitor addresses, below. If it’s your proxy’s, everyone seems to
          come from one place, and almost everyone waits.
        </Note>
      )}
    </SettingsSection>
  )
}

const noteSx = { fontSize: 13.5, lineHeight: 1.5 }
