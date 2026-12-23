import React from 'react'
import Box from '@mui/material/Box'
import Tooltip from '@mui/material/Tooltip'
import { LiveStreamService } from '../../services'
import { getUrl } from '../../common/utils'

// Chat's emotes: BetterTTV's best-known ones, typed by their Twitch codes
// (catJAM, KEKW). The list and the images come from the server
// (live_emotes.py), which keeps its own copy of each image.

let loading = null
let cached = null

function loadEmotes() {
  if (!loading) {
    loading = LiveStreamService.getEmotes()
      .then((r) => {
        const list = Array.isArray(r.data) ? r.data : []
        cached = { list, byCode: new Map(list.map((e) => [e.code, e])) }
        return cached
      })
      .catch(() => {
        loading = null
        return { list: [], byCode: new Map() }
      })
  }
  return loading
}

const EMPTY = { list: [], byCode: new Map() }

export function useEmotes() {
  const [emotes, setEmotes] = React.useState(cached || EMPTY)
  React.useEffect(() => {
    if (cached) return undefined
    let alive = true
    loadEmotes().then((e) => alive && setEmotes(e))
    return () => {
      alive = false
    }
  }, [])
  return emotes
}

export const emoteUrl = (id, size = '1x') => `${getUrl()}/api/live-stream/emotes/${id}/${size}`

export function EmoteImg({ emote, size = 28, sx }) {
  return (
    <Box
      component="img"
      src={emoteUrl(emote.id, '1x')}
      srcSet={`${emoteUrl(emote.id, '1x')} 1x, ${emoteUrl(emote.id, '2x')} 2x`}
      alt={emote.code}
      draggable={false}
      sx={{ height: size, width: 'auto', maxWidth: size * 3, ...sx }}
    />
  )
}

/** How a name is matched in an @mention: case aside, spaces left out, so
 * "@bigshane" reaches "Big Shane". */
export const mentionKey = (name) =>
  String(name || '')
    .toLowerCase()
    .replace(/\s+/g, '')

const MENTION_RE = /^@([^\s]+?)[.,!?:;)]*$/

/** Whether `text` @mentions `name`. */
export function mentions(text, name) {
  const key = mentionKey(name)
  if (!key || !text) return false
  return String(text)
    .split(/\s+/)
    .some((w) => {
      const m = w.match(MENTION_RE)
      return m && mentionKey(m[1]) === key
    })
}

/** A message's text with every word that is exactly an emote's code (case and
 * all, as on Twitch) shown as that emote, and @mentions in bold. `word(text, key)`
 * may draw a word some other way; null leaves it as it is. */
export function MessageText({ text, word: draw }) {
  const { byCode } = useEmotes()
  if (!text) return text
  return String(text)
    .split(/(\s+)/)
    .map((word, i) => {
      const e = byCode.get(word)
      if (!e) {
        if (MENTION_RE.test(word))
          return (
            <Box key={i} component="span" sx={{ fontWeight: 700, color: '#fff' }}>
              {word}
            </Box>
          )
        return draw?.(word, i) ?? word
      }
      return (
        <Tooltip
          key={i}
          disableInteractive
          placement="top"
          title={
            <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '4px', py: '4px' }}>
              <Box component="img" src={emoteUrl(e.id, '2x')} alt="" sx={{ height: 56, width: 'auto' }} />
              <Box sx={{ fontWeight: 700, fontSize: 12.5 }}>{e.code}</Box>
            </Box>
          }
        >
          <EmoteImg emote={e} sx={{ verticalAlign: 'middle', my: '-4px', mx: '1px' }} />
        </Tooltip>
      )
    })
}

/** Tab completion, as on Twitch: Tab after the start of an emote's code fills in
 * the first emote that starts with it (case aside), and after "@" the first of
 * `names` (people who chatted lately, latest first); Tab again goes to the next.
 * Returns a keydown handler; it calls preventDefault only when it completes
 * something, so Tab still moves focus otherwise. */
export function useEmoteCompletion(text, setText, inputRef, names = [], max = 300) {
  const { list } = useEmotes()
  const cycle = React.useRef(null)
  React.useEffect(() => {
    // Anything typed ends a cycle; the completion's own setText keeps it.
    if (cycle.current && cycle.current.text !== text) cycle.current = null
  }, [text])
  return React.useCallback(
    (e) => {
      if (e.key !== 'Tab' || e.shiftKey || e.altKey || e.ctrlKey || e.metaKey) return false
      const input = inputRef.current
      const caret = input?.selectionStart ?? text.length
      let c = cycle.current
      if (!c) {
        const before = text.slice(0, caret)
        const word = before.match(/\S+$/)?.[0]
        if (!word) return false
        let matches
        if (word.startsWith('@')) {
          const key = mentionKey(word.slice(1))
          matches = names.filter((n) => mentionKey(n).startsWith(key)).map((n) => `@${n.replace(/\s+/g, '')}`)
        } else {
          const lower = word.toLowerCase()
          matches = list.filter((m) => m.code.toLowerCase().startsWith(lower)).map((m) => m.code)
        }
        if (!matches.length) return false
        c = { start: caret - word.length, end: caret, matches, i: -1, after: text.slice(caret) }
      }
      e.preventDefault()
      c.i = (c.i + 1) % c.matches.length
      const code = c.matches[c.i]
      const head = text.slice(0, c.start) + code
      const after = c.after.startsWith(' ') ? c.after : ` ${c.after}`
      const next = (head + after).slice(0, max)
      c.text = next
      cycle.current = c
      setText(next)
      const pos = Math.min(next.length, head.length + 1)
      requestAnimationFrame(() => input?.setSelectionRange(pos, pos))
      return true
    },
    [list, names, text, setText, inputRef, max],
  )
}
