import React from 'react'
import ReactDOM from 'react-dom/client'
import '@fontsource/inter/latin-400.css'
import '@fontsource/inter/latin-500.css'
import '@fontsource/inter/latin-600.css'
import '@fontsource/inter/latin-700.css'
import '@fontsource/inter/latin-800.css'
import '@app/index.css'
import '@app/components/editor/editor.css'
import './review.css'
import Frame from './Frame'
import { CLIPS } from './clips'
import { EDITOR } from './editor'
import { COMMENTS } from './comments'
import { LIVE } from './live'
import { SHARING } from './sharing'
import { TRASH } from './trash'

const SETS = [
  { title: '1. Clips', screens: CLIPS },
  { title: '2. Editor', screens: EDITOR },
  { title: '3. Comments', screens: COMMENTS },
  { title: '4. Live', screens: LIVE },
  { title: '5. Sharing and player', screens: SHARING },
  { title: '6. Trash', screens: TRASH },
]
const ALL = SETS.flatMap((s) => s.screens)
const SIZES = { desktop: ['Desktop', 1440, 900], narrow: ['1100 px', 1100, 800], phone: ['Phone', 375, 812] }

const read = () => {
  const [id, st, size, flag] = window.location.hash.slice(1).split('--')
  const screen = ALL.find((s) => s.id === id) || ALL[0]
  const state = screen.states.find((s) => s[0] === st) || screen.states[0]
  return { screen, state: state[0], size: screen.sizes.includes(size) ? size : screen.sizes[0], bare: flag === 'bare' }
}

function App() {
  const [at, setAt] = React.useState(read)
  const [actual, setActual] = React.useState(false)
  const stage = React.useRef(null)
  const [room, setRoom] = React.useState([1200, 800])
  React.useEffect(() => {
    const on = () => setAt(read())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  React.useLayoutEffect(() => {
    if (!stage.current) return undefined
    const ro = new ResizeObserver(([e]) => setRoom([e.contentRect.width, e.contentRect.height]))
    ro.observe(stage.current)
    return () => ro.disconnect()
  }, [])
  const go = (id, state, size) => {
    const s = ALL.find((x) => x.id === id)
    const hash = `#${id}--${s.states.some((x) => x[0] === state) ? state : s.states[0][0]}--${s.sizes.includes(size) ? size : s.sizes[0]}`
    window.history.replaceState(null, '', hash)
    setAt(read())
  }
  const { screen, state, size, bare } = at
  const [, w, h] = SIZES[size]
  const height = screen.height?.[size] || h
  const frame = (scale) => (
    <Frame key={`${screen.id}/${state}/${size}`} width={w} height={height} scale={scale} title={screen.title}>
      {screen.render({ state, size, phone: size === 'phone', go: (id, st) => go(id, st, size) })}
    </Frame>
  )
  if (bare) return frame(1)
  const fit = Math.min(1, room[0] / w, size === 'phone' ? 1 : room[1] / height)
  const note = screen.states.find((s) => s[0] === state)[2] || screen.note
  return (
    <div className="rv">
      <nav className="rv-nav" aria-label="Screens">
        <div className="rv-h">Fireshare design mocks</div>
        {SETS.map((s) => (
          <div key={s.title}>
            <div className="rv-set">{s.title}</div>
            {s.screens.map((x) => (
              <button key={x.id} type="button" className={x.id === screen.id ? 'on' : ''} onClick={() => go(x.id, null, size)}>
                {x.title}
              </button>
            ))}
          </div>
        ))}
      </nav>
      <main className="rv-main">
        <header className="rv-top">
          <select className="rv-pick" aria-label="Screen" value={screen.id} onChange={(e) => go(e.target.value, null, size)}>
            {SETS.map((s) => (
              <optgroup key={s.title} label={s.title}>
                {s.screens.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.title}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
          <div className="rv-seg" role="group" aria-label="State">
            {screen.states.map(([k, label]) => (
              <button key={k} type="button" aria-pressed={k === state} onClick={() => go(screen.id, k, size)}>
                {label}
              </button>
            ))}
          </div>
          <span style={{ flex: 1 }} />
          <div className="rv-seg" role="group" aria-label="Size">
            {screen.sizes.map((k) => (
              <button key={k} type="button" aria-pressed={k === size} onClick={() => go(screen.id, state, k)}>
                {SIZES[k][0]}
              </button>
            ))}
          </div>
          <div className="rv-seg rv-zoom" role="group" aria-label="Zoom">
            <button type="button" aria-pressed={!actual} onClick={() => setActual(false)}>
              Fit
            </button>
            <button type="button" aria-pressed={actual} onClick={() => setActual(true)}>
              100%
            </button>
          </div>
        </header>
        <p className="rv-note">{note}</p>
        <div className="rv-stage" ref={stage}>
          {frame(actual ? 1 : fit)}
        </div>
      </main>
    </div>
  )
}

// For export-images.mjs.
window.mocks = ALL.map(({ id, title, sizes, height, states }) => ({ id, title, sizes, height, states: states.map(([k, label]) => [k, label]), set: SETS.find((s) => s.screens.some((x) => x.id === id)).title }))

ReactDOM.createRoot(document.getElementById('root')).render(<App />)
