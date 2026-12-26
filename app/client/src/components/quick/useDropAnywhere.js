import React from 'react'

/** Files dropped anywhere on the page or pasted go to onFile while `open`. Returns whether one
 * is being dragged over it. */
export default function useDropAnywhere(open, onFile) {
  const [over, setOver] = React.useState(false)
  React.useEffect(() => {
    let depth = 0
    const hasFiles = (e) => e.dataTransfer?.types?.includes('Files')
    const handlers = {
      dragenter: (e) => {
        if (!hasFiles(e)) return
        e.preventDefault()
        depth += 1
        setOver(true)
      },
      dragover: (e) => hasFiles(e) && e.preventDefault(),
      dragleave: (e) => {
        if (!hasFiles(e)) return
        depth = Math.max(0, depth - 1)
        if (!depth) setOver(false)
      },
      drop: (e) => {
        if (!hasFiles(e)) return
        // Even when nothing can be uploaded now: the browser would open the file instead.
        e.preventDefault()
        depth = 0
        setOver(false)
        if (open) onFile(e.dataTransfer.files[0])
      },
      paste: (e) => {
        const file = e.clipboardData?.files?.[0]
        if (file && open) onFile(file)
      },
    }
    Object.entries(handlers).forEach(([name, fn]) => window.addEventListener(name, fn))
    return () => Object.entries(handlers).forEach(([name, fn]) => window.removeEventListener(name, fn))
  }, [open, onFile])
  return over
}
