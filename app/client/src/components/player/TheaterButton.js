import React, { createContext, useContext } from 'react'
import { Button } from '../videojs/ui/button'
import { ButtonTooltip } from '../videojs/ui/button-tooltip'

/** { on, toggle } for a player on a page that can give it more room, else null. VideoJSPlayer
 * provides it. */
export const TheaterContext = createContext(null)

/** In the player's bar, beside full screen. The page hides `.theater-button` where it has no
 * more room to give. */
export function TheaterButton() {
  const theater = useContext(TheaterContext)
  if (!theater) return null
  const label = theater.on ? 'Default view' : 'Theater mode'
  return (
    <ButtonTooltip side="top" label={`${label} (t)`}>
      <Button
        type="button"
        className="theater-button"
        aria-label={label}
        aria-pressed={theater.on}
        onClick={theater.toggle}
      >
        <svg
          className="media-button-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          {theater.on ? <path d="M3 5.5h18v13H3zM14.5 5.5v13" /> : <path d="M2 6.5h20v11H2z" />}
        </svg>
      </Button>
    </ButtonTooltip>
  )
}
