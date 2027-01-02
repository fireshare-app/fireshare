import React from 'react'
import Box from '@mui/material/Box'
import IconButton from '@mui/material/IconButton'
import CloseIcon from '@mui/icons-material/Close'
import { CommentService } from '../../../services'
import { useSettingLock } from '../../../common/settingLocks'
import RestrictionsDialog from '../../moderation/RestrictionsDialog'
import {
  LockNote,
  SButton,
  SETTINGS_COLORS as C,
  SettingRow,
  SettingsCard,
  SettingsPage,
  SettingsSection,
  SwitchRow,
  TextInput,
} from '../SettingsUI'

// What the server keeps (moderation.py MAX_WORDS, MAX_WORD_LENGTH).
const MAX_WORDS = 500
const MAX_LENGTH = 60

function BlockedWords({ words, onChange }) {
  const [text, setText] = React.useState('')
  const lock = useSettingLock('community.blocked_words')
  const add = (e) => {
    e.preventDefault()
    const word = text.trim().replace(/\s+/g, ' ').toLowerCase()
    if (word && !words.includes(word)) onChange([...words, word])
    setText('')
  }
  const full = words.length >= MAX_WORDS
  return (
    <SettingsSection
      title="Blocked words"
      description="For comments and live chat. A message with one isn’t sent, and its writer is told why. Moderators aren’t checked."
    >
      <SettingsCard sx={{ p: { xs: '16px', sm: '20px' } }}>
        <Box component="form" onSubmit={add} sx={{ display: 'flex', gap: '10px' }}>
          <TextInput
            placeholder="Add a word or phrase"
            aria-label="Add a word or phrase"
            maxLength={MAX_LENGTH}
            autoCapitalize="none"
            disabled={Boolean(lock) || full}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <SButton type="submit" disabled={Boolean(lock) || full || !text.trim()} sx={{ height: 38 }}>
            Add
          </SButton>
        </Box>
        {words.length > 0 && (
          <Box component="ul" sx={{ display: 'flex', flexWrap: 'wrap', gap: '8px', m: 0, mt: '14px', p: 0 }}>
            {words.map((w) => (
              <Box
                key={w}
                component="li"
                sx={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  minHeight: 30,
                  pl: '11px',
                  pr: lock ? '11px' : '3px',
                  borderRadius: '8px',
                  bgcolor: 'rgb(var(--fs-raised))',
                  border: '1px solid rgb(var(--fs-edge))',
                  fontSize: 13,
                  fontWeight: 600,
                  overflowWrap: 'anywhere',
                }}
              >
                {w}
                {!lock && (
                  <IconButton
                    size="small"
                    aria-label={`Remove ${w}`}
                    onClick={() => onChange(words.filter((x) => x !== w))}
                    sx={{ p: '3px', ml: '4px', color: C.muted, '&:hover': { color: 'rgb(var(--fs-text))' } }}
                  >
                    <CloseIcon sx={{ fontSize: 15 }} />
                  </IconButton>
                )}
              </Box>
            ))}
          </Box>
        )}
        <Box sx={{ mt: '14px', fontSize: 12.5, color: C.faint, lineHeight: 1.5 }}>
          Matches whole words in any case, and simple swaps such as g4rbage. “Trashed” isn’t caught by “trash”.
        </Box>
        <LockNote lock={lock} />
      </SettingsCard>
    </SettingsSection>
  )
}

export default function CommentsPane({ draft, patch, onOpenUsers }) {
  const community = draft.community || {}
  const set = (key, value) => patch('community', key, value)
  const [count, setCount] = React.useState(null)
  const [open, setOpen] = React.useState(false)
  React.useEffect(() => {
    if (open) return
    CommentService.getRestrictions()
      .then((r) => setCount(r.data.length))
      .catch(() => setCount(null))
  }, [open])
  const on = community.comments !== false
  return (
    <SettingsPage title="Comments & chat" description="What people can say under videos and in live chat.">
      <SettingsSection title="Comments">
        <SettingsCard>
          <SwitchRow
            id="comments-on"
            setting="community.comments"
            title="Comments on videos"
            description="Anyone who can watch a video can read its comments. Each video can also turn them off."
            checked={on}
            onChange={(v) => set('comments', v)}
          />
          <SwitchRow
            id="comments-guests"
            setting="community.guests_can_comment"
            nested
            title="Guests can comment"
            description="Signed-out visitors comment under a nickname, and are timed out and banned by IP address."
            checked={community.guests_can_comment === true}
            onChange={(v) => set('guests_can_comment', v)}
            disabled={!on}
          />
        </SettingsCard>
      </SettingsSection>
      <BlockedWords words={community.blocked_words || []} onChange={(words) => set('blocked_words', words)} />
      <SettingsSection
        title="Moderation"
        description="Uploaders moderate their own videos, and streamers their own chat."
      >
        <SettingsCard>
          <SettingRow
            title="Timed out and banned"
            description={`One list for comments and live chat.${
              count === null ? '' : ` ${count === 0 ? 'Nobody is' : count === 1 ? '1 person is' : `${count} people are`} on it.`
            }`}
          >
            <SButton onClick={() => setOpen(true)}>View</SButton>
          </SettingRow>
          <SettingRow
            title="Who moderates everything"
            description="Give an account the Moderate comments permission in Users."
          >
            <SButton onClick={onOpenUsers}>Open Users</SButton>
          </SettingRow>
        </SettingsCard>
      </SettingsSection>
      <RestrictionsDialog open={open} onClose={() => setOpen(false)} />
    </SettingsPage>
  )
}
