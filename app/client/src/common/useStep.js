import React from 'react'

/**
 * Going through a page's list from the one that is open: returns (by) => the item that many
 * further on, or undefined at either end.
 *
 * An edit can take the open one out of the list, when it no longer fits the page's filter or
 * search. Its place is kept: the next is then the one that came after it, and the previous the
 * one before.
 */
export default function useStep(list, idOf, openId) {
  const place = React.useRef({ id: null, at: -1 })
  const at = openId == null || !list ? -1 : list.findIndex((item) => idOf(item) === openId)
  if (at >= 0) place.current = { id: openId, at }
  return (by) => {
    if (at >= 0) return list[at + by]
    if (openId == null || !list || place.current.id !== openId) return undefined
    return list[place.current.at + (by > 0 ? by - 1 : by)]
  }
}

export const videoIdOf = (video) => video.video_id
export const imageIdOf = (image) => image.image_id
