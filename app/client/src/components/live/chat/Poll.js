import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import IconButton from '@mui/material/IconButton'
import AddIcon from '@mui/icons-material/Add'
import CheckIcon from '@mui/icons-material/Check'
import CloseIcon from '@mui/icons-material/Close'
import PollOutlinedIcon from '@mui/icons-material/PollOutlined'
import { ChipToggle, Field, SButton } from '../../settings/SettingsUI'
import { LIVE_COLORS as C } from '../liveUi'
import { fieldSx } from './parts'

const MAX_ANSWERS = 5
const LENGTHS = [
  [30, '30 sec'],
  [60, '1 min'],
  [120, '2 min'],
  [300, '5 min'],
  [600, '10 min'],
]

function TimeLeft({ endsAt }) {
  const [, tick] = React.useState(0)
  React.useEffect(() => {
    const t = setInterval(() => tick((n) => n + 1), 500)
    return () => clearInterval(t)
  }, [])
  const s = Math.max(0, Math.ceil((endsAt - Date.now()) / 1000))
  return (
    <Box sx={{ color: C.muted, fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>
      {Math.floor(s / 60)}:{String(s % 60).padStart(2, '0')} left
    </Box>
  )
}

/** A poll above the chat, or in the replay where it was asked. `poll` is the server's
 * (live_polls.as_json) with `endsAt` by this device's clock. Its `counts` are there once
 * the viewer may see them. */
export default function Poll({ poll, onVote, onEnd, onHide, replay, sx }) {
  const { ended, counts, mine } = poll
  const top = counts ? Math.max(...counts) : 0
  return (
    <Box
      sx={{
        m: '12px 12px 4px',
        p: '14px',
        borderRadius: '12px',
        bgcolor: 'rgb(var(--fs-card))',
        border: `1px solid ${ended ? C.border : 'rgb(var(--fs-edge))'}`,
        color: 'rgb(var(--fs-text))',
        flexShrink: 0,
        ...sx,
      }}
    >
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: '7px',
          fontSize: 12,
          fontWeight: 700,
          color: ended ? C.muted : 'rgb(var(--fs-pale))',
          '& > svg': { fontSize: 17 },
        }}
      >
        <PollOutlinedIcon />
        {ended ? 'Poll ended' : 'Poll'}
        <Box sx={{ flex: 1 }} />
        {!ended && <TimeLeft endsAt={poll.endsAt} />}
        {!ended && onEnd && (
          <SButton size="sm" onClick={onEnd} sx={{ height: 26, px: '9px', ml: '4px', fontSize: 12 }}>
            End now
          </SButton>
        )}
        {ended && !replay && (
          <IconButton size="small" aria-label="Hide the poll" onClick={onHide} sx={{ color: C.muted, p: '2px', my: '-3px' }}>
            <CloseIcon sx={{ fontSize: 17 }} />
          </IconButton>
        )}
      </Box>
      <Box sx={{ fontSize: 15, fontWeight: 700, mt: '7px', mb: '10px', overflowWrap: 'anywhere' }}>{poll.question}</Box>
      <Box
        role={ended ? 'list' : 'radiogroup'}
        aria-label={poll.question}
        sx={{ display: 'flex', flexDirection: 'column', gap: '7px' }}
      >
        {poll.options.map((label, i) => {
          const pct = counts && poll.votes ? Math.round((counts[i] / poll.votes) * 100) : 0
          const won = ended && top > 0 && counts?.[i] === top
          const picked = mine === i
          return (
            <ButtonBase
              key={i}
              role={ended ? 'listitem' : 'radio'}
              aria-checked={ended ? undefined : picked}
              disabled={ended}
              onClick={() => onVote(i)}
              sx={{
                position: 'relative',
                overflow: 'hidden',
                width: '100%',
                minHeight: 38,
                px: '12px',
                py: '8px',
                gap: '8px',
                borderRadius: '8px',
                justifyContent: 'flex-start',
                textAlign: 'left',
                fontFamily: 'inherit',
                fontSize: 13.5,
                fontWeight: 600,
                lineHeight: 1.4,
                border: `1px solid ${picked ? 'rgb(var(--fs-accent))' : C.border}`,
                bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.03)',
                opacity: ended && !won ? 0.72 : 1,
                '&:hover, &.Mui-focusVisible': { borderColor: 'rgb(var(--fs-accent))' },
              }}
            >
              {counts && (
                <Box
                  sx={{
                    position: 'absolute',
                    left: 0,
                    top: 0,
                    bottom: 0,
                    width: `${pct}%`,
                    transition: 'width .3s',
                    bgcolor: won || picked ? 'rgb(var(--fs-accent) / 0.32)' : 'rgb(var(--fs-line) / 0.11)',
                  }}
                />
              )}
              <Box component="span" sx={{ position: 'relative', minWidth: 0, overflowWrap: 'anywhere' }}>
                {label}
              </Box>
              {picked && <CheckIcon sx={{ position: 'relative', fontSize: 17, color: 'rgb(var(--fs-pale))' }} />}
              {counts && (
                <Box component="span" sx={{ position: 'relative', ml: 'auto', fontVariantNumeric: 'tabular-nums' }}>
                  {pct}%
                </Box>
              )}
            </ButtonBase>
          )
        })}
      </Box>
      <Box sx={{ mt: '9px', fontSize: 12.5, color: C.faint }}>
        {poll.votes.toLocaleString()} vote{poll.votes === 1 ? '' : 's'}
        {!ended && mine != null && ' · You can change yours until it ends'}
      </Box>
    </Box>
  )
}

/** In the chat's place while a moderator writes a poll. */
export function PollForm({ onStart, onClose, error }) {
  const [question, setQuestion] = React.useState('')
  const [answers, setAnswers] = React.useState(['', ''])
  const [seconds, setSeconds] = React.useState(120)
  const ready = question.trim() && answers.filter((a) => a.trim()).length >= 2
  return (
    <Box
      component="form"
      aria-label="New poll"
      onSubmit={(e) => {
        e.preventDefault()
        if (ready) onStart({ question, options: answers.filter((a) => a.trim()), seconds })
      }}
      onKeyDown={(e) => e.key === 'Escape' && onClose()}
      sx={{
        position: 'absolute',
        inset: 0,
        top: 56,
        zIndex: 5,
        bgcolor: C.panel,
        display: 'flex',
        flexDirection: 'column',
        color: 'rgb(var(--fs-text))',
      }}
    >
      <Box
        sx={{
          flex: 1,
          minHeight: 0,
          overflowY: 'auto',
          p: '16px',
          display: 'flex',
          flexDirection: 'column',
          gap: '16px',
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'center' }}>
          <Box component="h2" sx={{ m: 0, fontSize: 16, fontWeight: 700, flex: 1 }}>
            New poll
          </Box>
          <IconButton size="small" aria-label="Close" onClick={onClose} sx={{ color: C.muted }}>
            <CloseIcon sx={{ fontSize: 20 }} />
          </IconButton>
        </Box>
        <Field label="Question" htmlFor="poll-question">
          <Box
            component="input"
            id="poll-question"
            autoFocus
            autoComplete="off"
            maxLength={200}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            sx={fieldSx}
          />
        </Field>
        <Field label="Answers" hint={answers.length < MAX_ANSWERS ? '2 to 5' : 'That’s the most a poll can have'}>
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {answers.map((answer, i) => (
              <Box key={i} sx={{ display: 'flex', gap: '4px', alignItems: 'center' }}>
                <Box
                  component="input"
                  aria-label={`Answer ${i + 1}`}
                  placeholder={`Answer ${i + 1}`}
                  autoComplete="off"
                  maxLength={80}
                  value={answer}
                  onChange={(e) => setAnswers(answers.map((x, k) => (k === i ? e.target.value : x)))}
                  sx={fieldSx}
                />
                {answers.length > 2 && (
                  <IconButton
                    size="small"
                    aria-label={`Remove answer ${i + 1}`}
                    onClick={() => setAnswers(answers.filter((_, k) => k !== i))}
                    sx={{ color: C.muted }}
                  >
                    <CloseIcon sx={{ fontSize: 18 }} />
                  </IconButton>
                )}
              </Box>
            ))}
            {answers.length < MAX_ANSWERS && (
              <SButton
                size="sm"
                variant="ghost"
                startIcon={<AddIcon sx={{ fontSize: 17 }} />}
                onClick={() => setAnswers([...answers, ''])}
                sx={{ alignSelf: 'flex-start' }}
              >
                Add answer
              </SButton>
            )}
          </Box>
        </Field>
        <Field label="Runs for">
          <Box sx={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
            {LENGTHS.map(([value, label]) => (
              <ChipToggle key={value} selected={seconds === value} onClick={() => setSeconds(value)}>
                {label}
              </ChipToggle>
            ))}
          </Box>
        </Field>
        {error && (
          <Box role="alert" sx={{ fontSize: 12.5, color: C.danger }}>
            {error}
          </Box>
        )}
      </Box>
      <Box sx={{ p: '14px 16px', borderTop: `1px solid ${C.rowBorder}`, display: 'flex', gap: '8px' }}>
        <SButton variant="primary" type="submit" disabled={!ready} sx={{ flex: 1 }}>
          Start poll
        </SButton>
        <SButton variant="ghost" onClick={onClose}>
          Cancel
        </SButton>
      </Box>
    </Box>
  )
}
