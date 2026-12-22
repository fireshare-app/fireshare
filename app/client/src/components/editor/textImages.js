import React from 'react'
import EditorService from '../../services/EditorService'

// The server draws the edit's text (fireshare/edit_text.py), and the preview shows the
// very image it will lay over the video. Pictures already drawn are kept, so moving a text
// about or undoing asks for nothing.

const drawn = new Map()
const KEEP = 60

const styleKey = (t, size) => JSON.stringify([t.text, t.size, t.color, t.back, t.align, size.width, size.height])

const draw = (text, size) => {
  const key = styleKey(text, size)
  if (!drawn.has(key)) {
    const asked = EditorService.getText({ text: text.text, size: text.size, color: text.color, back: text.back, align: text.align, w: size.width, h: size.height }).then(
      (res) =>
        new Promise((resolve, reject) => {
          const url = URL.createObjectURL(res.data)
          const img = new Image()
          img.onload = () => resolve({ key, url, width: img.naturalWidth, height: img.naturalHeight, undrawable: Number(res.headers['x-undrawable']) || 0 })
          img.onerror = reject
          img.src = url
        }),
    )
    asked.catch(() => drawn.delete(key))
    drawn.set(key, asked)
    if (drawn.size > KEEP) {
      const [oldest, was] = drawn.entries().next().value
      drawn.delete(oldest)
      // Not while a text on screen may still be showing it.
      was.then(({ url }) => setTimeout(() => URL.revokeObjectURL(url), 60000)).catch(() => {})
    }
  }
  return drawn.get(key)
}

/** {text id: {url, width, height, undrawable}}: each text as it is drawn for a frame of this
 * size. While a change is being drawn, the one before it. */
export const useTextImages = (texts, size) => {
  const [images, setImages] = React.useState({})
  React.useEffect(() => {
    let stopped = false
    const wanted = texts.filter((t) => t.text.trim())
    // A moment's wait, so typing and sliders ask once they pause.
    const timer = setTimeout(() => {
      for (const t of wanted)
        draw(t, size).then(
          (image) => !stopped && setImages((all) => (all[t.id]?.key === image.key ? all : { ...all, [t.id]: image })),
          () => {},
        )
    }, 90)
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [texts, size])
  return images
}
