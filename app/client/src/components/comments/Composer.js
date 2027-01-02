import React from 'react'
import Box from '@mui/material/Box'
import IconButton from '@mui/material/IconButton'
import EmojiEmotionsOutlinedIcon from '@mui/icons-material/EmojiEmotionsOutlined'
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline'
import { SButton } from '../settings/SettingsUI'
import { Avatar, LIVE_COLORS as C } from '../live/liveUi'
import EmotePicker from '../live/EmotePicker'
import { useEmoteCompletion } from '../live/emotes'
import { usePlayClock } from '../../common/playClock'
import { clock as timeText } from '../live/liveUi'
import { refusalOf } from './useComments'

export const MAX_TEXT = 1000

const LEADING_TIME = /^\s*(?:\d{1,2}:)?\d{1,2}:[0-5]\d(?:\s+|$)/

/** Puts the time the player is at in front of the comment, which makes it one of the video's
 * moments. */
function TagTime({ clock, onTag }) {
  const second = usePlayClock(clock, Math.floor)
  return (
    <SButton
      size="sm"
      variant="ghost"
      title="Make this comment a moment in the video"
      onClick={() => onTag(timeText(clock.get()))}
    >
      Tag {timeText(second)}
    </SButton>
  )
}

/** The box comments are written and edited in. `who` is the avatar beside it, none while
 * editing. `onSend(text)` rejects with the server's refusal, which is shown under it with
 * the text left as it was. With `clock`, a video's play clock, a comment can be tagged with
 * where it is. `bar` is one line with its button beside it, until it is used. */
export default function Composer({
  who,
  size = 34,
  value = '',
  open,
  placeholder = 'Add a comment…',
  action = 'Comment',
  names,
  note,
  above,
  ready = true,
  onSend,
  onCancel,
  clock,
  bar,
}) {
  const [text, setText] = React.useState(value)
  const [focus, setFocus] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState(null)
  const [picking, setPicking] = React.useState(null)
  const ref = React.useRef(null)
  const box = React.useRef(null)
  const show = Boolean(open || focus || text || picking)
  const onTab = useEmoteCompletion(text, setText, ref, names, MAX_TEXT)

  React.useEffect(() => {
    if (!open) return
    ref.current?.focus({ preventScroll: true })
    ref.current?.setSelectionRange(text.length, text.length)
    // Once, as it opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  // As tall as what is in it.
  React.useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 260)}px`
  }, [text, show])

  const cancel = () => {
    setText(value)
    setError(null)
    setFocus(false)
    ref.current?.blur()
    onCancel?.()
  }
  const tag = (time) => {
    setError(null)
    setText((t) => `${time} ${t.replace(LEADING_TIME, '')}`.slice(0, MAX_TEXT))
    ref.current?.focus()
  }
  const send = async () => {
    if (!text.trim() || busy || !ready) return
    setBusy(true)
    setError(null)
    try {
      await onSend(text)
      if (!open) {
        setText('')
        setFocus(false)
        ref.current?.blur()
      }
    } catch (e) {
      setError(refusalOf(e, 'That couldn’t be sent. Try again.').text)
    }
    setBusy(false)
  }
  return (
    <Box sx={{ display: 'flex', gap: bar ? '8px' : '12px', alignItems: 'flex-start' }}>
      {who && !bar && <Avatar name={who.name} src={who.avatar_url} size={size} />}
      <Box
        ref={box}
        sx={{ flex: 1, minWidth: 0 }}
        onFocus={() => setFocus(true)}
        onBlur={(e) => !box.current?.contains(e.relatedTarget) && setFocus(false)}
      >
        {show && above}
        <Box
          className="fs-field"
          sx={{
            borderRadius: '10px',
            border: `1px solid ${error ? 'var(--fs-bad, #FF7A86)' : open || focus ? 'rgb(var(--fs-accent))' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.16)'}`,
            bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.04)',
            p: '9px 6px 7px 12px',
            ...(bar && {
              minHeight: 40,
              bgcolor: 'rgb(var(--fs-well))',
              ...(!error && !focus && { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.239)' }),
            }),
          }}
        >
          <Box
            component="textarea"
            ref={ref}
            aria-label={placeholder}
            placeholder={placeholder}
            rows={show ? 2 : 1}
            maxLength={MAX_TEXT}
            value={text}
            onChange={(e) => {
              setError(null)
              setText(e.target.value)
            }}
            onKeyDown={(e) => {
              // The player's keys, and a dialog's Escape, don't reach past the box.
              e.stopPropagation()
              if (onTab(e)) return
              if (e.key === 'Escape') cancel()
              if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) send()
            }}
            sx={{
              display: 'block',
              boxSizing: 'border-box',
              width: '100%',
              p: 0,
              border: 0,
              outline: 0,
              resize: 'none',
              bgcolor: 'transparent',
              color: 'rgb(var(--fs-text))',
              font: 'inherit',
              fontSize: bar ? 14 : 14.5,
              lineHeight: 1.45,
              '&::placeholder': { color: C.faint, opacity: 1 },
            }}
          />
          {show && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px', mt: '6px' }}>
              <IconButton
                size="small"
                aria-label="Emotes"
                onClick={(e) => setPicking(e.currentTarget)}
                sx={{ color: picking ? 'rgb(var(--fs-text))' : C.muted, ml: '-6px' }}
              >
                <EmojiEmotionsOutlinedIcon sx={{ fontSize: 20 }} />
              </IconButton>
              {clock && <TagTime clock={clock} onTag={tag} />}
              <Box sx={{ flex: 1 }} />
              {text.length > 700 && <Box sx={{ fontSize: 12, color: C.faint }}>{MAX_TEXT - text.length}</Box>}
              <SButton size="sm" variant="ghost" onClick={cancel}>
                Cancel
              </SButton>
              <SButton size="sm" variant="primary" disabled={!text.trim() || busy || !ready} onClick={send}>
                {action}
              </SButton>
            </Box>
          )}
        </Box>
        {(error || (show && note)) && (
          <Box
            role={error ? 'alert' : undefined}
            sx={{
              display: 'flex',
              gap: '6px',
              mt: '7px',
              fontSize: 12.5,
              lineHeight: 1.5,
              color: error ? C.danger : C.faint,
              '& svg': { fontSize: 16, mt: '1px' },
            }}
          >
            {error && <ErrorOutlineIcon />}
            <Box>{error || note}</Box>
          </Box>
        )}
        <EmotePicker
          anchor={picking}
          where="a comment"
          onClose={() => {
            setPicking(null)
            ref.current?.focus()
          }}
          onPick={(code) => setText((t) => `${t}${t && !/\s$/.test(t) ? ' ' : ''}${code} `.slice(0, MAX_TEXT))}
        />
      </Box>
      {bar && !show && (
        <SButton variant="primary" sx={{ height: 40 }} onClick={() => ref.current?.focus()}>
          {action}
        </SButton>
      )}
    </Box>
  )
}
