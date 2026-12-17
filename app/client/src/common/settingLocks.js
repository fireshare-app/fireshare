import React from 'react'

// Settings the server holds fixed. /api/admin/config lists them under `locked`, keyed
// by their path in config.json joined with dots ("app_config.allow_public_upload"):
// { source: 'env', variable: 'ALLOW_PUBLIC_UPLOAD' } for one an environment variable
// sets. Settings shows a locked setting disabled, with lockNote() under it; the server
// ignores a save's value for it either way.

export const SettingLocksContext = React.createContext({})

/** The lock on a setting, or null when it can be changed here. */
export function useSettingLock(key) {
  const locks = React.useContext(SettingLocksContext)
  return (key && locks?.[key]) || null
}

/** What a locked setting says under it. */
export function lockNote(lock) {
  if (lock?.source === 'env' && lock.variable) {
    return (
      <>
        Set by the <code>{lock.variable}</code> environment variable. Remove it to change this here.
      </>
    )
  }
  return 'This setting is fixed on this server.'
}
