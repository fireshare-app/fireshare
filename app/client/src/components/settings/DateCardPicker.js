import React from 'react'
import Box from '@mui/material/Box'
import { cardPictureUrl } from '../cards/CardPicture'
import DateCard, { DATE_CARD_STYLES, dateCardStyle, dateColor, dayKey } from '../cards/DateCard'
import { lastList } from '../../common/lastLists'
import { useSettingLock } from '../../common/settingLocks'
import { ImageService, VideoService } from '../../services'
import { LockNote, SETTINGS_COLORS as C } from './SettingsUI'

// How many days before today have clips on the examples.
const SOME_DAYS = [1, 2, 5, 9, 10, 15, 16, 20]
const MANY = SOME_DAYS.length

// The pictures on the examples: some from Home, which the page may have already.
function useSomeMedia() {
  const [media, setMedia] = React.useState([])
  React.useEffect(() => {
    let gone = false
    const show = ({ videos = [], images = [] }) => {
      const all = [
        ...videos.slice(0, MANY).map((item) => ({ type: 'video', item })),
        ...images.slice(0, MANY).map((item) => ({ type: 'image', item })),
      ]
      if (!gone) setMedia(all.slice(0, MANY))
    }
    const last = lastList('home')
    if (last) show(last)
    else {
      Promise.allSettled([VideoService.getHomeVideos(), ImageService.getHomeImages()]).then(([v, i]) =>
        show({ videos: v.value?.data.videos, images: i.value?.data.images }),
      )
    }
    return () => {
      gone = true
    }
  }, [])
  return media
}

/** How the dates on Home look, chosen from what they look like. `darkens`: whether pointing at one
 * there does anything. `setting`: as for SettingRow. */
export default function DateCardPicker({ value, onChange, setting, darkens = true }) {
  const lock = useSettingLock(setting)
  const media = useSomeMedia()
  const name = React.useId()
  const chosen = dateCardStyle(value)
  const items = React.useMemo(() => media.slice(0, 2), [media])
  const [date, days] = React.useMemo(() => {
    const today = new Date()
    const before = (n) => new Date(today.getFullYear(), today.getMonth(), today.getDate() - n)
    const pictures = media.map(({ type, item }) =>
      cardPictureUrl(type, type === 'video' ? item.video_id : item.image_id),
    )
    return [
      today,
      new Map(pictures.length ? SOME_DAYS.map((n, i) => [dayKey(before(n)), pictures[i % pictures.length]]) : []),
    ]
  }, [media])

  return (
    <Box sx={{ p: { xs: '14px 16px', sm: '16px 20px' } }}>
      <Box id={name} sx={{ fontSize: 14, fontWeight: 600, lineHeight: 1.4 }}>
        Date cards
      </Box>
      <Box sx={{ mt: '2px', fontSize: 13, lineHeight: 1.5, color: C.muted }}>
        How each new date looks among the videos and images on Home, for everyone.
        {darkens && ' Point at one there to darken everything from other days.'}
      </Box>
      <Box
        role="radiogroup"
        aria-labelledby={name}
        sx={{
          mt: '14px',
          display: 'grid',
          gridTemplateColumns: {
            xs: 'repeat(2, minmax(0, 1fr))',
            sm: 'repeat(3, minmax(0, 1fr))',
          },
          gap: { xs: '8px', sm: '14px' },
        }}
      >
        {DATE_CARD_STYLES.map((option, i) => {
          const on = option.value === chosen
          return (
            <Box
              key={option.value}
              component="label"
              sx={{
                // The small ones have rows of their own.
                gridColumnStart: option.small && !DATE_CARD_STYLES[i - 1].small ? 1 : 'auto',
                position: 'relative',
                display: 'flex',
                flexDirection: 'column',
                gap: '10px',
                minWidth: 0,
                p: { xs: '6px', sm: '10px' },
                borderRadius: '14px',
                border: `1px solid ${on ? C.accent : C.cardBorder}`,
                boxShadow: on ? `inset 0 0 0 1px ${C.accent}` : 'none',
                opacity: lock && !on ? 0.45 : 1,
                cursor: lock ? 'default' : 'pointer',
                '&:has(:focus-visible)': {
                  outline: `2px solid ${C.link}`,
                  outlineOffset: 2,
                },
              }}
            >
              <Box
                component="input"
                type="radio"
                name={name}
                value={option.value}
                checked={on}
                disabled={Boolean(lock)}
                onChange={() => onChange(option.value)}
                aria-label={option.label}
                aria-describedby={`${name}-${option.value}`}
                sx={{
                  position: 'absolute',
                  opacity: 0,
                  width: 1,
                  height: 1,
                  m: 0,
                  cursor: 'inherit',
                }}
              />
              {/* Its heading is of no use here. */}
              <Box aria-hidden="true" sx={{ borderRadius: '9px', overflow: 'hidden' }}>
                <DateCard style={option.value} date={date} items={items} days={days} color={dateColor(i)} />
              </Box>
              <Box sx={{ px: '2px', pb: '2px' }}>
                <Box sx={{ fontSize: 14, fontWeight: 600, lineHeight: 1.4 }}>{option.label}</Box>
                <Box
                  id={`${name}-${option.value}`}
                  sx={{
                    display: { xs: 'none', sm: 'block' },
                    mt: '2px',
                    fontSize: 13,
                    lineHeight: 1.45,
                    color: C.muted,
                  }}
                >
                  {option.description}
                </Box>
              </Box>
            </Box>
          )
        })}
      </Box>
      {lock && <LockNote lock={lock} sx={{ mt: '10px' }} />}
    </Box>
  )
}
