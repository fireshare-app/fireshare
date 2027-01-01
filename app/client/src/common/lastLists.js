// What the pages that list the library showed last, so that going back to one draws it at
// once while it asks for what is new. Only in memory, and only for who was signed in.

const lists = new Map()
let owner

/** Says whose lists these are. Someone else's are dropped. */
export const listsAreFor = (username) => {
  if (username === owner) return
  owner = username
  lists.clear()
}

export const lastList = (page) => lists.get(page)
export const keepList = (page, list) => lists.set(page, list)

/** After anything was changed: a list kept from before would show it as it was. */
export const forgetLists = () => lists.clear()

/** `next`, with each item of `prev` that is no different kept as it was, so that only the
 * cards of what changed are drawn again. `prev` itself when nothing did. */
export const mergeList = (prev, next, idOf, isEqual) => {
  if (!prev?.length) return next
  const before = new Map(prev.map((item) => [idOf(item), item]))
  const merged = next.map((item) => {
    const old = before.get(idOf(item))
    return old && isEqual(old, item) ? old : item
  })
  return merged.length === prev.length && merged.every((item, i) => item === prev[i]) ? prev : merged
}
