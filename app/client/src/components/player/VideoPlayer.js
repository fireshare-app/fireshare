import React, { Suspense, lazy } from 'react'

// MoviPlayer and its WebAssembly engine are several megabytes, so they load with the
// first video played rather than with the app.
const MoviVideoPlayer = lazy(() => import('./MoviVideoPlayer'))

const VideoPlayer = (props) => (
  <Suspense fallback={<div style={{ width: '100%', height: '100%', backgroundColor: '#000', ...props.style }} />}>
    <MoviVideoPlayer {...props} />
  </Suspense>
)

export default VideoPlayer
