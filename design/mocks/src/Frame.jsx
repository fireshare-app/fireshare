import React from 'react'
import { createPortal } from 'react-dom'
import createCache from '@emotion/cache'
import { CacheProvider } from '@emotion/react'
import { ThemeProvider, createTheme } from '@mui/material'
import CssBaseline from '@mui/material/CssBaseline'
import { MemoryRouter } from 'react-router-dom'
import darkTheme from '@app/common/darkTheme'

// A screen drawn in its own frame at a real page width, so the app's breakpoints apply to it.
const HTML = '<!DOCTYPE html><html><head></head><body><div id="root"></div></body></html>'

export default function Frame({ width, height, scale = 1, title, children }) {
  const ref = React.useRef(null)
  const [doc, setDoc] = React.useState(null)
  const load = () => {
    const d = ref.current?.contentDocument
    if (!d?.getElementById('root')) return
    const copy = () => {
      d.querySelectorAll('style[data-copied]').forEach((s) => s.remove())
      // In the page's own order, ahead of the emotion styles, so overrides land as they do in the app.
      const all = d.createDocumentFragment()
      document.querySelectorAll('head style:not([data-emotion])').forEach((s) => {
        const c = d.createElement('style')
        c.setAttribute('data-copied', '')
        c.textContent = s.textContent
        all.append(c)
      })
      d.head.prepend(all)
    }
    copy()
    const mo = new MutationObserver((m) => m.some((x) => [...x.addedNodes].some((n) => !n.dataset?.emotion)) && copy())
    mo.observe(document.head, { childList: true })
    setDoc(d)
  }
  const env = React.useMemo(() => {
    if (!doc) return null
    return {
      cache: createCache({ key: 'mk', container: doc.head }),
      theme: createTheme({
        ...darkTheme,
        components: { ...darkTheme.components, MuiUseMediaQuery: { defaultProps: { matchMedia: (q) => doc.defaultView.matchMedia(q) } } },
      }),
    }
  }, [doc])
  return (
    <div style={{ width: width * scale, height: height * scale, flex: 'none', overflow: 'hidden' }}>
      <iframe
        ref={ref}
        title={title}
        srcDoc={HTML}
        onLoad={load}
        style={{ width, height, border: 0, display: 'block', transform: `scale(${scale})`, transformOrigin: '0 0', background: '#001E3C' }}
      />
      {env &&
        createPortal(
          <CacheProvider value={env.cache}>
            <ThemeProvider theme={env.theme}>
              <CssBaseline />
              <MemoryRouter>{children}</MemoryRouter>
            </ThemeProvider>
          </CacheProvider>,
          doc.getElementById('root'),
        )}
    </div>
  )
}
