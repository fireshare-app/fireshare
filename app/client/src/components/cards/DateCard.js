import React from 'react'
import { cardPictureUrl } from './CardPicture'
import { SpotlightContext } from './Spotlight'
import './dateCards.css'

/**
 * The styles a date can have on Home (ui_config.home_date_cards). Most are nearly the size of
 * a video's card. A small one is a strip, on any page.
 */
export const DATE_CARD_STYLES = [
  {
    value: 'cutout',
    look: 'cutout',
    label: 'Cut-out',
    description: 'Huge numbers cut out of a bold color, showing that day’s clips.',
  },
  {
    value: 'poster',
    look: 'poster',
    label: 'Poster',
    description: 'That day’s first clip, printed in the color of its date.',
  },
  {
    value: 'week',
    look: 'week',
    label: 'Week',
    description: 'The day in its week, with the other days that have clips in white.',
  },
  {
    value: 'month',
    look: 'month',
    label: 'Calendar',
    description: 'The whole month, with a clip on every day that has any.',
  },
  {
    value: 'tearoff',
    look: 'tearoff',
    label: 'Tear-off',
    description: 'One page of a desk calendar, and nothing else.',
  },
  {
    value: 'cutout-small',
    look: 'cutout',
    small: true,
    label: 'Small cut-out',
    description: 'That day’s clips in the numbers, on a slim strip.',
  },
  {
    value: 'poster-small',
    look: 'poster',
    small: true,
    label: 'Small poster',
    description: 'That day’s first clip in one color, on a slim strip.',
  },
  {
    value: 'ticket',
    look: 'tearoff',
    small: true,
    label: 'Ticket',
    description: 'The tear-off page on its side, as a slim strip.',
  },
]
// The server's default too (constants.py): what a date looks like unless another is chosen.
const DEFAULT_STYLE = DATE_CARD_STYLES.find((s) => s.value === 'poster-small')
const styleOf = (value) => DATE_CARD_STYLES.find((s) => s.value === value) || DEFAULT_STYLE
export const dateCardStyle = (value) => styleOf(value).value

/** As tall as one gets, in pixels, however wide its column. */
export const DATE_CARD_HEIGHT = 177

// The shapes dateCards.css draws them for. The first is that tall in a column 366 wide.
const LARGE = 419 / 202.5
const STRIP = 6
const BAND = 390 / 148
/** Width over height: in a waterfall or, `across` the page, where that has one column. */
export const dateCardRatio = (style, across) => {
  const { look, small } = styleOf(style)
  if (small) return STRIP
  return across && look !== 'week' ? BAND : LARGE
}

/** What a day goes by: the key of its picture in `days`. */
export const dayKey = (date) => (date ? `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}` : 'none')

// Dates that follow each other differ, and it takes a week of them to come round.
const COLORS = ['#57AEFF', '#A78BFF', '#FF7DB6', '#FF8B5E', '#FFC84A', '#5EDBA2', '#4FD3DD']
export const dateColor = (n) => COLORS[n % COLORS.length]

const mixed = (hex, part, other) =>
  `rgb(${[1, 3, 5].map((i) => Math.round(parseInt(hex.slice(i, i + 2), 16) * part + other * (1 - part))).join(' ')})`
const darker = (hex, part) => mixed(hex, part, 0)
const lighter = (hex, part) => mixed(hex, part, 255)

// How wide each month's name is in Anton, in em.
const MONTH_WIDTH = [3.33, 3.65, 2.68, 2.06, 1.65, 1.85, 1.75, 2.77, 4.27, 3.21, 3.98, 3.9]
const NO_DATE_WIDTH = 2.99

const name = (date, options) => date.toLocaleDateString('en-US', options)

// "Tuesday", "Today" or, for a day in another year, "Tue, 2024".
function dayName(date) {
  const now = new Date()
  const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate())
  const daysAgo = Math.round((midnight(now) - midnight(date)) / 86400000)
  if (daysAgo === 0) return 'Today'
  if (daysAgo === 1) return 'Yesterday'
  if (date.getFullYear() === now.getFullYear()) return name(date, { weekday: 'long' })
  return `${name(date, { weekday: 'short' })}, ${date.getFullYear()}`
}

// Each number stays on one line with its word.
function countOf(items) {
  const videos = items.filter((i) => i.type === 'video').length
  const photos = items.length - videos
  return [
    videos > 0 && `${videos}\u00a0${videos === 1 ? 'video' : 'videos'}`,
    photos > 0 && `${photos}\u00a0${photos === 1 ? 'photo' : 'photos'}`,
  ]
    .filter(Boolean)
    .join(', ')
}

const pictureOf = ({ type, item }) => cardPictureUrl(type, type === 'video' ? item.video_id : item.image_id)

const dayClass = (date, day, days) =>
  dayKey(day) === dayKey(date) ? 'day this' : days?.has(dayKey(day)) ? 'day some' : 'day'

// The seven days around it, from Sunday.
const Week = ({ date, days }) => (
  <div className="days">
    {[...'SMTWTFS'].map((letter, i) => {
      const day = new Date(date.getFullYear(), date.getMonth(), date.getDate() - date.getDay() + i)
      return (
        <span key={i} className={dayClass(date, day, days)}>
          <small>{letter}</small>
          {day.getDate()}
        </span>
      )
    })}
  </div>
)

// The days of its month, from Sunday, each with its picture.
const Month = ({ date, days }) => {
  const [year, month] = [date.getFullYear(), date.getMonth()]
  const before = new Date(year, month, 1).getDay()
  const count = new Date(year, month + 1, 0).getDate()
  return (
    <div className="days">
      {Array.from({ length: count }, (_, i) => {
        const day = new Date(year, month, i + 1)
        const kind = dayClass(date, day, days)
        return (
          <span key={i} className={kind} style={i ? undefined : { gridColumnStart: before + 1 }}>
            {kind === 'day some' && <img src={days.get(dayKey(day))} alt="" decoding="async" />}
            <span>{i + 1}</span>
          </span>
        )
      })}
    </div>
  )
}

/**
 * The start of a day among the cards of Home: a card of its own in the waterfall or, where
 * that has one column, a band across the page. The small ones are a strip in both.
 *
 * style: one of DATE_CARD_STYLES' values. date: null for what has none.
 * items: [{ type, item }] of that day. days: a picture of every day that has any, by dayKey.
 * group: what Spotlight lights up for it. Left out, the card is only looked at.
 */
const DateCard = ({ style, date, items, days, color, across = false, group }) => {
  const { look, small } = styleOf(style)
  const shape = small ? 'strip' : across || look === 'week' ? 'band' : 'large'
  const { kept, toggle } = React.useContext(SpotlightContext)
  const day = date ? String(date.getDate()) : '?'
  const digits = date ? [...day.padStart(2, '0')] : ['?']
  const count = countOf(items)
  const title = date
    ? name(date, {
        weekday: 'long',
        month: 'long',
        day: 'numeric',
        year: 'numeric',
      })
    : 'No date'
  const pictures = items.slice(0, digits.length).map(pictureOf)

  const number = <div className="number">{look === 'tearoff' ? day : digits.join('')}</div>
  const month = <div className="month">{date ? name(date, { month: 'long' }) : 'No date'}</div>
  const details = (
    <div className="details">
      <span>{date && dayName(date)}</span>
      <span>{count}</span>
    </div>
  )
  const picture = pictures[0] && <img src={pictures[0]} alt="" decoding="async" />

  const faces = {
    cutout: () => (
      <>
        <div className="number">
          {digits.map((digit, i) => {
            const url = pictures[i % pictures.length]
            return (
              <span key={i} style={url && { backgroundImage: `var(--veil), url("${url}")` }}>
                {digit}
              </span>
            )
          })}
        </div>
        {month}
        {details}
      </>
    ),
    poster: () => (
      <>
        {picture}
        <div className="print">{picture}</div>
        <div className="foot" />
        {number}
        {month}
        {details}
      </>
    ),
    week: () => (
      <>
        {number}
        {month}
        {details}
        {date && <Week date={date} days={days} />}
      </>
    ),
    month: () => (
      <>
        <div className="head">
          {number}
          <div>
            {month}
            {details}
          </div>
        </div>
        {shape === 'large' && (date ? <Month date={date} days={days} /> : <div className="picture">{picture}</div>)}
      </>
    ),
    tearoff: () => (
      <>
        {month}
        {number}
        {details}
      </>
    ),
  }

  return (
    <section
      className={`dc ${look} ${shape}`}
      style={{
        '--color': color,
        '--deep': darker(color, 0.34),
        '--light': darker(color, 0.76),
        '--paper': lighter(color, 0.14),
        '--wide': date ? MONTH_WIDTH[date.getMonth()] : NO_DATE_WIDTH,
        '--most': `${DATE_CARD_HEIGHT}px`,
        aspectRatio: `${dateCardRatio(style, across)}`,
        maxHeight: 'var(--most)',
      }}
    >
      <h2>
        {title}, {count}
      </h2>
      <div className="face" aria-hidden="true">
        {faces[look]()}
      </div>
      {!across && group && (
        <button
          type="button"
          data-lights={group}
          aria-pressed={kept === group}
          aria-label={`Light up ${date ? name(date, { month: 'long', day: 'numeric' }) : 'what has no date'}`}
          onClick={() => toggle(group)}
        />
      )}
    </section>
  )
}

export default React.memo(DateCard)
