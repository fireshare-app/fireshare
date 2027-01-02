import React from 'react'
import { cardPictureUrl } from '../cards/CardPicture'
import DateCard, { DATE_CARD_STYLES, dateCardStyle, dateColor, dayKey } from '../cards/DateCard'
import { lastList } from '../../common/lastLists'
import { ImageService, VideoService } from '../../services'
import PictureChoices from './PictureChoices'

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
  const media = useSomeMedia()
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
    <PictureChoices
      title="Date cards"
      description={
        <>
          How each new date looks among the videos and images on Home, for everyone.
          {darkens && ' Point at one there to darken everything from other days.'}
        </>
      }
      options={DATE_CARD_STYLES.map((option, i) => ({
        ...option,
        // The small ones have rows of their own.
        newRow: option.small && !DATE_CARD_STYLES[i - 1].small,
        // Its heading is of no use here.
        picture: <DateCard style={option.value} date={date} items={items} days={days} color={dateColor(i)} />,
      }))}
      value={dateCardStyle(value)}
      onChange={onChange}
      setting={setting}
    />
  )
}
