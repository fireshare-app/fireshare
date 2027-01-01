import React from 'react'
import { momentAt, momentKey } from '../../common/moments'
import { usePlayClock } from '../../common/playClock'
import './playerMoments.css'

/** A video's moments, for its player to show: { moments, clock, duration }. VideoJSPlayer
 * provides it. */
export const PlayerMomentsContext = React.createContext(null)

function useCurrent({ moments, clock, duration }) {
  const key = usePlayClock(clock, (time) => momentKey(momentAt(moments, time, duration)))
  return key && moments.find((m) => momentKey(m) === key)
}

function Pins({ context }) {
  const current = useCurrent(context)
  const { moments, duration } = context
  return moments.map((m) => (
    <span
      key={momentKey(m)}
      className={m === current ? 'moment-pin on' : 'moment-pin'}
      style={{ left: `${Math.min(100, (m.at / duration) * 100)}%` }}
    />
  ))
}

/** A dot for each moment, on the seek bar. */
export function MomentPins() {
  const context = React.useContext(PlayerMomentsContext)
  return context?.duration > 0 ? <Pins context={context} /> : null
}

function Caption({ context }) {
  const current = useCurrent(context)
  if (!current) return null
  return (
    <div className="moment-caption">
      {current.name && <b>{current.name}</b>} {current.text}
    </div>
  )
}

/** The words of the moment being played, over the picture. */
export function MomentCaption() {
  const context = React.useContext(PlayerMomentsContext)
  return context ? <Caption context={context} /> : null
}
