import React from 'react'
import { createTheme } from '@mui/material/styles'
import darkTheme from './darkTheme'
import { mediaStyle, themeOf, themeVariables } from './themes'
import './themes/solarized.css'
import './themes/win98.css'
import { getSetting } from './utils'

let current = null
const media = document.head.appendChild(document.createElement('style'))
const listeners = new Set()

/** Puts a theme on the page. `value`: as in ui_config.theme. */
export const applyTheme = (value) => {
  const theme = themeOf(value)
  if (theme === current) return
  current = theme
  for (const [name, channels] of Object.entries(themeVariables(theme))) {
    document.documentElement.style.setProperty(name, channels)
  }
  document.documentElement.dataset.theme = theme.value
  media.textContent = mediaStyle(theme)
  listeners.forEach((listener) => listener())
}

/** Puts the saved theme on the page, as it was when the config was last fetched. */
export const applySavedTheme = () => applyTheme(getSetting('ui_config')?.theme)

const subscribe = (listener) => {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** The theme on the page, as MUI has it. */
export const useMuiTheme = () => {
  const theme = React.useSyncExternalStore(subscribe, () => current || themeOf())
  return React.useMemo(() => createTheme(darkTheme(theme)), [theme])
}
