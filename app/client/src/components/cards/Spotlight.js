import React from 'react'
import './dateCards.css'

export const SpotlightContext = React.createContext({ kept: null, toggle: () => {} })

// The pointer passes over dates on its way elsewhere, and while the page is scrolled.
const ON_MS = 30
// And over the gaps between the cards on its way from a date to one of its own. Anywhere else
// the lights come back at once.
const GAP_MS = 80

/**
 * Turns the lights down on all but one group of a Waterfall's cards: while its date is
 * pointed at, and until it is clicked again once that was clicked. Everything else that
 * darkens with them has the class `dims`.
 *
 * groups: the Set of those there are. off: nothing is darkened.
 */
const Spotlight = ({ groups, off = false, children }) => {
  const [over, setOver] = React.useState(null)
  const [kept, setKept] = React.useState(null)
  const timer = React.useRef(null)
  const later = (group, ms) => {
    clearTimeout(timer.current)
    timer.current = setTimeout(() => setOver(group), ms)
  }
  React.useEffect(() => () => clearTimeout(timer.current), [])

  const context = React.useMemo(
    () => ({
      kept,
      toggle: (group) => {
        clearTimeout(timer.current)
        setOver(null)
        setKept((current) => (current === group ? null : group))
      },
    }),
    [kept],
  )

  const handlePointerOver = (e) => {
    if (off || e.pointerType === 'touch') return
    const group = e.target.closest?.('[data-group]')?.dataset.group
    if (e.target.closest?.('[data-lights]')) {
      if (group === over) clearTimeout(timer.current)
      else later(group, over === null ? ON_MS : 0)
    } else if (group !== undefined && group === over) {
      clearTimeout(timer.current)
    } else {
      later(null, group === undefined ? GAP_MS : 0)
    }
  }

  const lit = off ? null : ([over, kept].find((group) => group !== null && groups.has(group)) ?? null)

  React.useEffect(() => {
    if (lit === null) return undefined
    document.body.dataset.spotlight = ''
    return () => delete document.body.dataset.spotlight
  }, [lit])

  return (
    <SpotlightContext.Provider value={context}>
      {/* A rule rather than a prop on each card, so that none of them is drawn again. */}
      {lit !== null && (
        <style>{`
          [data-group]:not([data-group="${lit}"])::after { opacity: var(--dark) }
          [data-group="${lit}"] .dc.poster .print { opacity: 0 }
        `}</style>
      )}
      <div onPointerOver={handlePointerOver} onPointerLeave={() => later(null, 0)}>
        {children}
      </div>
    </SpotlightContext.Provider>
  )
}

export default Spotlight
