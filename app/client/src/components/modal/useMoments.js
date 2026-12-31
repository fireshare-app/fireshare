import React from 'react'
import { MomentService } from '../../services'

const EMPTY = { moments: [], canAdd: false }

/** A video's moments, what can be done with them, and `reload`, for when it was cut. `comments` is useComments': one that
 * starts with a time is a moment too, so a change to those reads the list again. */
export default function useMoments(videoId, comments) {
  const [data, setData] = React.useState(EMPTY)
  const asked = React.useRef(0)

  const load = React.useCallback(() => {
    asked.current += 1
    const mine = asked.current
    return MomentService.list(videoId).then(
      ({ data: d }) => mine === asked.current && setData({ moments: d.moments, canAdd: d.can_add }),
      // Left as it was: there is a video to watch either way.
      () => {},
    )
  }, [videoId])

  const tagged = comments.comments
    .filter((c) => c.moment != null)
    .map((c) => `${c.id}:${c.text}`)
    .sort()
    .join('\n')
  React.useEffect(() => {
    load()
    return () => {
      asked.current += 1
    }
  }, [load, tagged])

  const actions = React.useMemo(
    () => ({
      add: (at, text) => MomentService.add(videoId, { at, text }).then(load),
      update: (id, changes) => MomentService.update(id, changes).then(load),
      remove: (id) => MomentService.remove(id).then(load),
    }),
    [videoId, load],
  )
  return { ...data, ...actions, reload: load }
}
