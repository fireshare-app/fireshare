import React from 'react'

import wizard from './pipeWizardArt/stargazer'
import { FRAME_MS } from './pipeWizardArt/timeline'

// The frame shown, unmoving, to people who ask for less motion: pipe at his lips.
const STILL_AT = 800

/** How far the wizard rises above the edge he sits on, in CSS pixels. */
export const PIPE_WIZARD_HEADROOM = wizard.ledge * wizard.scale

/*
 * The pixel-art wizard who sits on the setup wizard's top edge, puffing his pipe
 * and swinging his legs. Place it so its top is PIPE_WIZARD_HEADROOM above the
 * edge: everything below that line hangs over it.
 */
export default function PipeWizard({ style }) {
  const canvasRef = React.useRef(null)

  React.useEffect(() => {
    const ctx = canvasRef.current.getContext('2d')
    const image = ctx.createImageData(wizard.width, wizard.height)
    const paint = (t) => {
      wizard.render(t, image.data)
      ctx.putImageData(image, 0, 0)
    }

    const lessMotion = window.matchMedia('(prefers-reduced-motion: reduce)')
    const start = performance.now()
    let raf = 0
    let shown = -1
    const tick = (now) => {
      const frame = Math.floor((now - start) / FRAME_MS)
      if (frame !== shown) {
        shown = frame
        paint(frame * FRAME_MS)
      }
      raf = requestAnimationFrame(tick)
    }
    const run = () => {
      cancelAnimationFrame(raf)
      shown = -1
      if (lessMotion.matches) paint(STILL_AT)
      else raf = requestAnimationFrame(tick)
    }

    run()
    lessMotion.addEventListener('change', run)
    return () => {
      cancelAnimationFrame(raf)
      lessMotion.removeEventListener('change', run)
    }
  }, [])

  return (
    <canvas
      ref={canvasRef}
      width={wizard.width}
      height={wizard.height}
      aria-hidden="true"
      style={{
        display: 'block',
        width: wizard.width * wizard.scale,
        height: wizard.height * wizard.scale,
        imageRendering: 'pixelated',
        pointerEvents: 'none',
        ...style,
      }}
    />
  )
}
