import './common/storageFallback'
import React from 'react'
import ReactDOM from 'react-dom/client'
import '@fontsource/inter'
// The weights the interface asks for. Without them the browser fakes bold from the
// regular face, which renders wider and softer than Inter's real bold.
import '@fontsource/inter/500.css'
import '@fontsource/inter/600.css'
import '@fontsource/inter/700.css'
import '@fontsource/inter/800.css'
// The dates on Home.
import '@fontsource/anton/latin.css'
import './index.css'
import 'typeface-roboto'
import App from './App'
import { applySavedTheme } from './common/useTheme'

// Before anything is drawn, so a page does not change colour as it opens.
applySavedTheme()

const root = ReactDOM.createRoot(document.getElementById('root'))
root.render(<App />)
