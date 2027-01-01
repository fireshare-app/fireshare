import React from 'react'
import Comments from '../comments/Comments'
import useComments from '../comments/useComments'

/** The comments a video has in this collection. They are kept here and not by the page, so
 * writing one doesn't draw the page again. `onCount(id, n)` is told how many there are, with
 * null where the server has no comments at all. */
const CollectionComments = React.memo(function CollectionComments({ uuid, video, onSeek, onCount }) {
  const data = useComments(video.id, true, uuid)
  const { status, state, total } = data
  React.useEffect(() => {
    if (status === 'ready') onCount(video.id, state === 'disabled' ? null : state === 'on' ? total : 0)
  }, [onCount, video.id, status, state, total])
  if (state === 'disabled') return null
  return (
    <section className="cl-talk" aria-label="Comments in this collection">
      <Comments data={data} collection duration={video.info?.duration} onSeek={onSeek} />
    </section>
  )
})

export default CollectionComments
