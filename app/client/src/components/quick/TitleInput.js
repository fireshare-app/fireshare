import React from 'react'
import { TextInput } from '../settings/SettingsUI'
import { keyOf } from '../../common/quickShare'
import { showToast } from '../../common/trash'
import { QuickShareService } from '../../services'

/** Changes an upload's title, for the browser that made it. Saved with Enter or on leaving
 * the field; Escape puts it back. `onSaved` gets the new title, `onDone` is told when the
 * field is finished with, either way. */
export default function TitleInput({ share, onSaved, onDone, ...rest }) {
  const [text, setText] = React.useState(share.name)
  const undone = React.useRef(false)
  React.useEffect(() => setText(share.name), [share.name])
  const leave = async () => {
    const name = text.trim()
    if (undone.current || !name || name === share.name) {
      undone.current = false
      setText(share.name)
      onDone?.()
      return
    }
    try {
      const { data } = await QuickShareService.rename(share.code, keyOf(share.code), name)
      setText(data.name)
      onSaved(data.name)
    } catch {
      setText(share.name)
      showToast({ severity: 'error', message: 'The title wasn’t saved. Try again.' })
    }
    onDone?.()
  }
  return (
    <TextInput
      aria-label="Title"
      maxLength={150}
      value={text}
      onChange={(e) => setText(e.target.value)}
      onBlur={leave}
      onKeyDown={(e) => {
        // Not the Enter that picks a word in a Japanese or Chinese keyboard.
        if (e.nativeEvent.isComposing || !['Enter', 'Escape'].includes(e.key)) return
        undone.current = e.key === 'Escape'
        e.target.blur()
      }}
      {...rest}
    />
  )
}
