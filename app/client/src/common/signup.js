// Who can create an account themselves (server: signup.py).
//
// The admin config has it as app_config.account_signup, which is null until someone chooses.
// Until then the switch from before says it.

export const OFF = 'off'
export const APPROVAL = 'approval'
export const OPEN = 'open'

export const signupOf = (config) =>
  config?.app_config?.account_signup || (config?.app_config?.allow_account_requests ? APPROVAL : OFF)

/** What the link to the form says, by the public config's account_signup. Nothing while it is off. */
export const signupLabel = (mode) =>
  mode === OPEN ? 'Create an account' : mode === APPROVAL ? 'Request an account' : null

/** Why someone waits for an administrator though anyone can create an account, by a request's `reason`. */
export const WAITS_BECAUSE = {
  address: 'Another account was made from this address recently.',
  busy: 'Many accounts were being made at the time.',
  removed: 'An account from this address was disabled or deleted.',
}
