import React from 'react'
import { SetupService } from '../services'

/**
 * The first-time setup wizard's progress, shared by the sidebar card, the wizard
 * itself and Settings → General. The server keeps it (/api/admin/setup); this module
 * holds one copy per page load so every MainNavbar mount reads the same answer
 * without asking again, and so a change in one place shows in the others.
 */

export const SETUP_STEPS = [
  { key: 'account', label: 'Your account' },
  { key: 'sharing', label: 'Sharing' },
  { key: 'proxies', label: 'Visitor addresses' },
  { key: 'artwork', label: 'Game artwork' },
  { key: 'discord', label: 'Discord alerts' },
  { key: 'hearth', label: 'Hearth' },
  { key: 'clips', label: 'Add your media' },
]

/**
 * The steps this run of the wizard shows. The account step is left out when the
 * signed-in administrator has already changed the default password and turned on
 * two-factor, unless it was already done or skipped in this run, so the count an
 * administrator has seen never shrinks under them. The proxies step is left out when
 * the TRUSTED_PROXIES variable holds that setting, as there is nothing to change. The
 * Hearth step is left out when ENABLE_HEARTH is false; while it is unset, the step links to how
 * its rooms are turned on.
 */
export const wizardSteps = (state) => {
  if (!state) return SETUP_STEPS
  const touched = (state.done || []).includes('account') || (state.skipped || []).includes('account')
  const needed = state.default_password === true || state.mfa_enabled === false
  const hidden = {
    account: !needed && !touched,
    proxies: state.proxies_locked === true,
    hearth: state.hearth === 'off',
  }
  return SETUP_STEPS.filter((s) => !hidden[s.key])
}

let current = null
let pending = null
let saveSeq = 0
const listeners = new Set()

const publish = (state) => {
  current = state
  listeners.forEach((fn) => fn(state))
}

export const getSetupState = () => current

export const subscribeSetupState = (fn) => {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

export const loadSetupState = ({ refresh = false } = {}) => {
  if (current && !refresh) return Promise.resolve(current)
  if (pending && !refresh) return pending
  const request = SetupService.getState().then((res) => {
    publish(res.data)
    return res.data
  })
  request
    .catch(() => {})
    .finally(() => {
      if (pending === request) pending = null
    })
  pending = request
  return request
}

/**
 * Save part of the state. It shows everywhere at once; the server's answer then
 * replaces it, unless a later save has gone out since, whose answer will.
 */
export const saveSetupState = (patch) => {
  const seq = ++saveSeq
  if (current) publish({ ...current, ...patch })
  const request = SetupService.updateState(patch).then((res) => {
    if (seq === saveSeq) publish(res.data)
    return res.data
  })
  request.catch((err) => console.error(err))
  return request
}

/** Sent on window after the wizard saves a setting, for pages holding a copy of the config. */
export const ADMIN_CONFIG_SAVED = 'fireshare:admin-config-saved'

/**
 * Start over from the welcome screen, which opens the wizard straight away. It waits
 * for the server: a hidden wizard has no facts yet (default password,
 * two-factor, locked proxies), and the wizard reads them the moment it opens.
 */
export const restartSetup = () => {
  const seq = ++saveSeq
  return SetupService.updateState({ status: 'pending', step: 'welcome', done: [], skipped: [] }).then((res) => {
    if (seq === saveSeq) publish(res.data)
    return res.data
  })
}

/** The wizard's state for an administrator, and nothing for anyone else. */
export const useSetupState = (enabled) => {
  const [state, setState] = React.useState(() => (enabled ? current : null))
  React.useEffect(() => {
    if (!enabled) {
      setState(null)
      return undefined
    }
    const unsubscribe = subscribeSetupState(setState)
    loadSetupState()
      .then(setState)
      .catch(() => setState(null))
    return unsubscribe
  }, [enabled])
  return state
}
