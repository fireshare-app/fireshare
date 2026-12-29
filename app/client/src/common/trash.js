import React from 'react'
import { TrashService } from '../services'
import { getSetting, setSetting, uploadErrorReason } from './utils'

/**
 * Deleting and restoring videos and images, for every page that offers it.
 *
 * deleteMedia() moves them to the trash without asking, as Undo brings them back. Where
 * the server keeps no trash it asks first. The message, the question and Undo are shown
 * by <TrashHost />, mounted once in App, so they outlive the card or page that asked.
 *
 * One that was sent to a room in the desktop app only is asked about either way: it goes
 * from the room too, where others see it, and nothing on the website shows that.
 *
 * items: [{ type: 'video' | 'image', id, title, chatOnly }]
 */

let state = { toast: null, confirm: null, found: null }
let nextKey = 1
const listeners = new Set()
const set = (patch) => {
  state = { ...state, ...patch }
  listeners.forEach((fn) => fn(state))
}

export const useTrashState = () => {
  const [value, setValue] = React.useState(state)
  React.useEffect(() => {
    listeners.add(setValue)
    setValue(state)
    return () => listeners.delete(setValue)
  }, [])
  return value
}

/** Days the trash keeps things; 0 when deleting is for good. Null until the config has loaded. */
export const trashDays = () => getSetting('ui_config')?.trash_days ?? null

export const showToast = (toast) => set({ toast: { severity: 'success', key: nextKey++, ...toast } })
export const closeToast = () => set({ toast: null })

/** Ask before something that can't be undone. Resolves true or false. trash: it can be, from
    the trash, and only the icon differs. */
export const confirmForGood = ({ title, body, action, trash = false }) =>
  new Promise((resolve) => {
    state.confirm?.resolve(false)
    set({
      confirm: {
        title,
        body,
        action,
        trash,
        resolve: (answer) => {
          set({ confirm: null })
          resolve(answer)
        },
      },
    })
  })

export const plural = (count, word) => `${count.toLocaleString()} ${word}${count === 1 ? '' : 's'}`

/** "3 videos", "1 image", or "4 items" for a mix. */
export const countItems = (items) => {
  const types = new Set(items.map((i) => i.type))
  return plural(items.length, types.size === 1 ? [...types][0] : 'item')
}

const named = (items) => (items.length === 1 && items[0].title ? `“${items[0].title}”` : countItems(items))
const are = (items) => (items.length === 1 ? 'is' : 'are')

/** A size as the trash shows it: 412 MB, 1.5 GB. */
export const sizeLabel = (bytes) => {
  if (!bytes) return '0 MB'
  const mb = bytes / 1024 / 1024
  if (mb < 1) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  if (mb < 1000) return `${Math.round(mb)} MB`
  const gb = mb / 1024
  return `${gb >= 100 ? Math.round(gb) : gb.toFixed(1)} GB`
}

/** The checkbox label when a game or tag is deleted along with its videos. */
export const alsoDeleteVideos = (count) => {
  const whose = count === 1 ? 'its' : 'their'
  const label = trashDays() === 0 ? `Also delete ${whose} videos for good` : `Also move ${whose} videos to the trash`
  if (!getSetting('ui_config')?.rooms_enabled) return label
  return `${label}. That includes any shared in the desktop app, which disappear from there too.`
}

const RESTORED = 'media_restored'

/** A number that goes up when something came back from the trash: a page lists it among
    the dependencies of the effect that fetches its media. */
export const useRestoredTick = () => {
  const [tick, setTick] = React.useState(0)
  React.useEffect(() => {
    const bump = () => setTick((t) => t + 1)
    window.addEventListener(RESTORED, bump)
    return () => window.removeEventListener(RESTORED, bump)
  }, [])
  return tick
}

const pick = (items, answered) => {
  const keys = new Set(answered.map((i) => `${i.type}:${i.id}`))
  return items.filter((i) => keys.has(`${i.type}:${i.id}`))
}

/** What deleting does in the desktop app, for the items that were shared there only. '' for none. */
export const goneFromDesktop = (items) => {
  const shared = items.filter((i) => i.chatOnly).length
  if (shared === 0) return ''
  if (shared === items.length)
    return `${shared === 1 ? 'This was' : 'These were'} shared in the desktop app, so ${shared === 1 ? 'it' : 'they'} will disappear from there too, including from the chats ${shared === 1 ? 'it was' : 'they were'} posted in.`
  return `${shared.toLocaleString()} of them ${shared === 1 ? 'was' : 'were'} shared in the desktop app and will disappear from there too, including from the chats ${shared === 1 ? 'it was' : 'they were'} posted in.`
}

const askShared = (items, warning) => {
  const days = trashDays()
  return confirmForGood({
    title: `Move ${named(items)} to the trash?`,
    body: `${warning} ${days ? `You can restore ${items.length === 1 ? 'it' : 'them'} from the trash for ${plural(days, 'day')}.` : ''}`.trim(),
    action: 'Move to trash',
    trash: true,
  })
}

const askForGood = (items) => {
  const one = items.length === 1
  return confirmForGood({
    title: one ? `Delete this ${items[0].type} for good?` : `Delete ${countItems(items)} for good?`,
    body: `${one
      ? `This server doesn’t keep deleted ${items[0].type}s, so it can’t be brought back. ${items[0].type === 'video' ? 'Its comments and links go too.' : 'Its links stop working.'}`
      : 'This server doesn’t keep what is deleted, so they can’t be brought back. Their comments and links go too.'} ${goneFromDesktop(items)}`.trim(),
    action: 'Delete',
  })
}

/** Delete media. Resolves with the items that were deleted, [] when it was called off or failed. */
export async function deleteMedia(items) {
  let forGood = trashDays() === 0
  const warning = goneFromDesktop(items)
  if (forGood ? !(await askForGood(items)) : warning && !(await askShared(items, warning))) return []
  let data
  try {
    data = (await TrashService.deleteMedia(items, forGood)).data
  } catch (err) {
    if (err.response?.data?.error === 'trash_off') {
      // The setting changed after this page loaded.
      setSetting('ui_config', { ...getSetting('ui_config'), trash_days: 0 })
      return deleteMedia(items)
    }
    failed(items, uploadErrorReason(err))
    return []
  }
  const gone = pick(items, data.deleted)
  if (data.errors.length > 0) {
    failed(pick(items, data.errors), data.errors[0].error, gone)
    return gone
  }
  if (!data.trashed) {
    showToast({ message: `${items.length === 1 ? named(items) : countItems(items)} ${items.length === 1 ? 'was' : 'were'} deleted.` })
    return gone
  }
  showToast({
    message: `${named(gone)} ${are(gone)} in the trash.`,
    action: { label: 'Undo', onClick: () => restoreMedia(gone, { undo: true }) },
  })
  return gone
}

function failed(items, reason, gone = []) {
  const what = items.length === 1 ? 'it' : gone.length > 0 ? `${items.length} of them` : 'them'
  showToast({
    severity: 'error',
    message: `Couldn’t move ${what} to the trash.${reason && !/couldn't be moved/.test(reason) ? ` ${reason}` : ''}`,
    // The page dropped nothing, so a second go can only be offered with a reload after it.
    action: {
      label: 'Try again',
      onClick: async () => {
        const deleted = await deleteMedia(items)
        if (deleted.length > 0) window.dispatchEvent(new Event(RESTORED))
      },
    },
  })
}

const pathOf = (item) => (item.type === 'video' ? `/watch/${item.id}` : `/image/${item.id}`)

/** Bring media back. Resolves with what came back. `undo` words it for a delete just made,
    `uploaded` for a file someone tried to upload again. */
export async function restoreMedia(items, { undo = false, uploaded = false } = {}) {
  let data
  try {
    data = (await TrashService.restore(items)).data
  } catch (err) {
    showToast({ severity: 'error', message: uploadErrorReason(err) || `Couldn’t restore ${items.length === 1 ? 'it' : 'them'}.` })
    return []
  }
  const back = pick(items, data.restored)
  if (back.length > 0) window.dispatchEvent(new Event(RESTORED))
  if (data.errors.length > 0) {
    showToast({
      severity: 'error',
      message: `${back.length > 0 ? `Restored ${back.length} of ${items.length}. ` : 'Couldn’t restore it. '}${data.errors[0].error}`,
    })
  } else if (undo) {
    showToast({ message: `${named(back)} ${are(back)} back.` })
  } else {
    const kinds = new Set(back.map((i) => i.type))
    showToast({
      message: `Restored ${named(back)}.${uploaded ? ' Nothing was uploaded twice.' : ''}`,
      action: {
        label: 'View',
        to: back.length === 1 ? pathOf(back[0]) : kinds.has('video') ? '/videos' : '/images',
      },
    })
  }
  return back
}

/**
 * What an upload form found in the trash, once its files were sent. answers: the server's
 * 409 `in_trash` bodies; others: how many of the files were uploaded as usual.
 */
export function foundInTrash(answers, others = 0) {
  const items = answers.flatMap((a) => (a.can_restore ? a.items : []))
  const refused = answers.filter((a) => !a.can_restore)
  if (refused.length > 0) {
    showToast({
      severity: 'info',
      message: refused.length === 1 ? refused[0].message : `${refused.length} of those files were deleted from this server. An administrator can restore them.`,
    })
  }
  if (items.length > 0) set({ found: { items, others } })
}
export const closeFound = () => set({ found: null })
