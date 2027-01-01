import React from 'react'
import { CommentService } from '../../services'

const EMPTY = { status: 'loading', state: 'on', comments: [], more: false, total: 0, reactions: {}, canReact: false, stopped: null, me: null }

/** Every comment through `change`, which returns null for one to leave out. */
const mapComments = (comments, change) =>
  comments.flatMap((c) => {
    const next = change({ ...c, replies: c.replies.flatMap((r) => change(r) ?? []) })
    return next ? [next] : []
  })

/** The words the server refused something with, and its code. */
export const refusalOf = (error, fallback) => {
  const data = error.response?.data
  return data?.message ? { text: data.message, code: data.code } : { text: fallback, code: null }
}

/** A video's comments and reactions, and what can be done with them. The Watch page and
 * the video window each keep one while the video is open. With `collection`, a collection's
 * uuid, they are the ones it has there, and `videoId` is its id in the collection; those have
 * no reactions. */
export default function useComments(videoId, enabled = true, collection = null) {
  const place = React.useMemo(
    () => (collection ? CommentService.inCollection(collection, videoId) : CommentService.onVideo(videoId)),
    [collection, videoId],
  )
  const [data, setData] = React.useState(EMPTY)
  const [sort, setSortState] = React.useState('newest')
  // An answer for another video, or an order since changed, is dropped.
  const asked = React.useRef(0)
  const latest = React.useRef()
  latest.current = { data, sort }

  const load = React.useCallback(
    (order) => {
      if (!videoId || !enabled) return Promise.resolve()
      asked.current += 1
      const mine = asked.current
      return place.list({ sort: order }).then(
        ({ data: d }) => {
          if (mine !== asked.current) return
          setData({
            status: 'ready',
            state: d.state,
            comments: d.comments,
            more: d.more,
            total: d.total ?? 0,
            stopped: d.stopped ?? null,
            me: d.me,
            reactions: d.reactions || {},
            canReact: Boolean(d.can_react),
          })
        },
        () => mine === asked.current && setData((s) => ({ ...s, status: 'failed' })),
      )
    },
    [videoId, enabled, place],
  )

  React.useEffect(() => {
    setData(EMPTY)
    setSortState('newest')
    load('newest')
    return () => {
      asked.current += 1
    }
  }, [load])

  const actions = React.useMemo(() => {
    const change = (fn) => setData((s) => ({ ...s, ...fn(s) }))
    const reload = () => load(latest.current.sort)
    return {
      reload,
      retry: () => {
        change(() => ({ status: 'loading' }))
        return reload()
      },
      setSort: (order) => {
        setSortState(order)
        change(() => ({ status: 'loading' }))
        return load(order)
      },
      loadMore: async () => {
        const { data: now, sort: order } = latest.current
        const mine = asked.current
        const after = now.comments.at(-1)?.id
        const { data: d } = await place.list({ sort: order, after })
        if (mine !== asked.current) return
        change((s) => {
          const have = new Set(s.comments.map((c) => c.id))
          return { comments: [...s.comments, ...d.comments.filter((c) => !have.has(c.id))], more: d.more }
        })
      },
      add: async (text, { parentId, name } = {}) => {
        const { data: c } = await place.add({ text, parentId, name })
        change((s) => ({
          total: s.total + 1,
          comments: c.parent_id
            ? s.comments.map((t) => (t.id === c.parent_id ? { ...t, replies: [...t.replies, c] } : t))
            : // At the top in either order: whoever wrote it wants to see it.
              [{ ...c, replies: [] }, ...s.comments],
        }))
      },
      edit: async (id, text) => {
        const { data: c } = await place.edit(id, text)
        change((s) => ({ comments: mapComments(s.comments, (x) => (x.id === id ? { ...x, ...c } : x)) }))
      },
      remove: async (id) => {
        await place.remove(id)
        change((s) => ({
          total: Math.max(0, s.total - 1),
          comments: mapComments(s.comments, (x) => {
            if (x.id === id) return x.replies?.length ? { id, at: x.at, deleted: true, replies: x.replies } : null
            // A deleted comment stays only for its replies.
            return x.deleted && !x.replies?.length ? null : x
          }),
        }))
      },
      restrict: async (id, seconds) => {
        const { data: r } = await place.restrict(id, seconds)
        await reload()
        return r
      },
      allowAgain: () => change(() => ({ stopped: null })),
      react: async (kind) => {
        const before = latest.current.data.reactions
        const [n = 0, mine] = before[kind] || []
        change((s) => ({ reactions: { ...s.reactions, [kind]: [n + (mine ? -1 : 1), !mine] } }))
        try {
          const { data: reactions } = await CommentService.react(videoId, kind, !mine)
          change(() => ({ reactions }))
        } catch (e) {
          change(() => ({ reactions: before }))
          throw e
        }
      },
    }
  }, [videoId, place, load])

  return { ...data, sort, ...actions }
}
