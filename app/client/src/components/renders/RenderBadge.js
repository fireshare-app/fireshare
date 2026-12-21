import React from 'react'
import './renders.css'
import { useVideoRender } from './rendersStore'
import { jobProgress } from '../editor/editModel'

/** On a video's thumbnail while its edit renders: "Rendering 62%" and a bar along the
 * bottom, or "Edit waiting" while it is queued. Nothing otherwise. */
const RenderBadge = ({ videoId }) => {
  const job = useVideoRender(videoId)
  if (!job) return null
  const { percent } = jobProgress(job)
  const running = job.status === 'running'
  return (
    <>
      <span className="rbadge">
        <span className="rspin" aria-hidden="true" />
        {running ? `Rendering ${percent}%` : 'Edit waiting'}
      </span>
      {running && (
        <span className="rbar" aria-hidden="true">
          <i style={{ width: `${percent}%` }} />
        </span>
      )}
    </>
  )
}

export default RenderBadge
