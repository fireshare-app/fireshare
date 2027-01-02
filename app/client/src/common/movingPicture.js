import React from 'react'

// Profile pictures that move. The server gives each as a still one, and says in its
// address, with "animated=1", that it moves when "play=1" is added (User.avatar_url).

const moves = (url) => /[?&]animated=1(&|$)/.test(url || '')

/** Whether the mouse or the keyboard is on something, and the props that tell. For a name
 * beside a picture: the picture takes `play` while the name has it. */
export function useHover() {
  const [over, setOver] = React.useState(false)
  const props = React.useMemo(() => {
    const on = () => setOver(true)
    const off = () => setOver(false)
    return { onMouseEnter: on, onMouseLeave: off, onFocus: on, onBlur: off }
  }, [])
  return [over, props]
}

/** useHover for what is drawn in a list: its child is called with what useHover returns. */
export function Hover({ children }) {
  return children(...useHover())
}

/** What to show of a profile picture: the still one, or the moving one with `play` or while
 * the mouse is on it. `src` is null when there is none or it can't be loaded. */
export function usePicture(url, play) {
  const [over, hover] = useHover()
  const [failed, setFailed] = React.useState([])
  const moving = moves(url) && (play || over) ? `${url}&play=1` : null
  const src = moving && !failed.includes(moving) ? moving : url
  return {
    src: url && !failed.includes(url) ? src : null,
    onError: () => setFailed((all) => [...all, src]),
    hover,
  }
}
