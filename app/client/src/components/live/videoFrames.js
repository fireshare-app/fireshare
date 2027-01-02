import React from 'react'
import Box from '@mui/material/Box'

const WIDTH = 416

/** Pictures of a video at these times (seconds), drawn one after the other from a copy of
 * it nobody sees, once `wanted`. Returns {time: canvas}, filling up as they are drawn.
 * Drawn here rather than on the server: the browser is playing this file already. */
export function useVideoFrames(src, times, wanted) {
  const [frames, setFrames] = React.useState({})
  const have = React.useRef({})
  const key = times.join(',')
  React.useEffect(() => {
    have.current = {}
    setFrames({})
  }, [src])
  React.useEffect(() => {
    const todo = times.filter((t) => !have.current[t])
    if (!wanted || !src || todo.length === 0) return undefined
    const video = document.createElement('video')
    Object.assign(video, { muted: true, playsInline: true, preload: 'auto', src })
    const next = () => {
      if (todo.length === 0) return
      video.currentTime = Math.min(todo[0], Math.max(0, (video.duration || Infinity) - 0.1))
    }
    video.onloadedmetadata = next
    video.onseeked = () => {
      const t = todo.shift()
      if (video.videoWidth) {
        const canvas = document.createElement('canvas')
        canvas.width = WIDTH
        canvas.height = (WIDTH * 9) / 16
        const k = Math.max(canvas.width / video.videoWidth, canvas.height / video.videoHeight)
        const [w, h] = [video.videoWidth * k, video.videoHeight * k]
        canvas.getContext('2d').drawImage(video, (canvas.width - w) / 2, (canvas.height - h) / 2, w, h)
        have.current[t] = canvas
        setFrames({ ...have.current })
      }
      next()
    }
    return () => {
      video.onloadedmetadata = null
      video.onseeked = null
      video.removeAttribute('src')
      video.load()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [src, key, wanted])
  return frames
}

/** One of those pictures, or the space for it while it is being drawn. */
export function FramePicture({ frame, sx }) {
  const ref = React.useRef(null)
  React.useEffect(() => {
    if (!frame || !ref.current) return
    ref.current.width = frame.width
    ref.current.height = frame.height
    ref.current.getContext('2d').drawImage(frame, 0, 0)
  }, [frame])
  return (
    <Box
      component="canvas"
      ref={ref}
      aria-hidden
      sx={{ display: 'block', aspectRatio: '16 / 9', bgcolor: 'rgb(var(--fs-lift))', ...sx }}
    />
  )
}
