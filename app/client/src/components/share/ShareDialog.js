import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import CircularProgress from '@mui/material/CircularProgress'
import Dialog from '@mui/material/Dialog'
import CheckIcon from '@mui/icons-material/Check'
import CodeIcon from '@mui/icons-material/Code'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import LinkIcon from '@mui/icons-material/Link'
import LockIcon from '@mui/icons-material/Lock'
import TimerOutlinedIcon from '@mui/icons-material/TimerOutlined'
import { ShareService } from '../../services'
import { copyToClipboard, useMobileFullScreenDialog } from '../../common/utils'
import { DialogHead } from '../live/clips/ClipDialog'
import { LIVE_COLORS as C } from '../live/liveUi'
import { ChipToggle, Field, SButton, Segmented, TextInput } from '../settings/SettingsUI'
import { embedUrl, endText, readStart, shareOrigin, startText } from './shareText'

// One dialog for every way to share a video: its link, at a time or not; an embed; and, for
// those who may edit it, links that end, and whether its own link works at all.

const mono = { fontFamily: 'Consolas, Menlo, Monaco, monospace', fontSize: 13, color: 'rgb(var(--fs-soft))' }
const label = { fontSize: 13, fontWeight: 600, color: 'rgb(var(--fs-bright))' }
const COPIED_MS = 2500
const LIVES = [
  ['1 hour', 1],
  ['1 day', 24],
  ['7 days', 24 * 7],
  ['Pick a date', null],
]

const refusal = (error) => error?.response?.data?.message || 'That didn’t work. Check your connection and try again.'

/** Copies, and says so for a moment: [what was copied last, copy(text, key)]. */
function useCopied() {
  const [copied, setCopied] = React.useState(null)
  const timer = React.useRef(0)
  React.useEffect(() => () => clearTimeout(timer.current), [])
  const copy = React.useCallback(
    (text, key = text) =>
      Promise.resolve()
        .then(() => copyToClipboard(text))
        .then(
          () => {
            clearTimeout(timer.current)
            setCopied(key)
            timer.current = setTimeout(() => setCopied(null), COPIED_MS)
          },
          () => setCopied(null),
        ),
    [],
  )
  return [copied, copy]
}

function CopyBox({ value, disabled }) {
  const [copied, copy] = useCopied()
  const done = copied === value
  return (
    <Box sx={{ display: 'flex', gap: '8px', opacity: disabled ? 0.45 : 1 }}>
      <Box
        sx={{
          flex: 1,
          minWidth: 0,
          height: 42,
          display: 'flex',
          alignItems: 'center',
          px: '14px',
          borderRadius: '9px',
          border: `1px solid ${C.border}`,
          bgcolor: 'rgb(var(--fs-card))',
        }}
      >
        <Box sx={{ ...mono, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{value}</Box>
      </Box>
      <SButton
        variant="primary"
        disabled={disabled}
        onClick={() => copy(value)}
        startIcon={done ? <CheckIcon /> : <ContentCopyIcon />}
        sx={{ height: 42, minWidth: 104 }}
      >
        {done ? 'Copied' : 'Copy'}
      </SButton>
    </Box>
  )
}

function Tick({ on, onChange, children }) {
  return (
    <ButtonBase
      role="checkbox"
      aria-checked={on}
      onClick={() => onChange(!on)}
      sx={{
        gap: '10px',
        fontFamily: 'inherit',
        fontSize: 14,
        fontWeight: 500,
        color: 'rgb(var(--fs-text))',
        minHeight: 32,
        justifyContent: 'flex-start',
        borderRadius: '6px',
        '&.Mui-focusVisible': { outline: `2px solid ${C.link}`, outlineOffset: 2 },
      }}
    >
      <Box
        sx={{
          width: 18,
          height: 18,
          borderRadius: '5px',
          border: `2px solid ${on ? 'rgb(var(--fs-accent))' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)'}`,
          bgcolor: on ? 'rgb(var(--fs-accent))' : 'transparent',
          display: 'grid',
          placeItems: 'center',
        }}
      >
        {on && <CheckIcon sx={{ fontSize: 15 }} />}
      </Box>
      {children}
    </ButtonBase>
  )
}

/** "Start at" and its time. `seconds` is null when the time can't be read. */
function StartAt({ on, onToggle, text, onText }) {
  const bad = on && readStart(text) === null
  return (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
      <Tick on={on} onChange={onToggle}>
        Start at
      </Tick>
      <Box
        component="input"
        aria-label="Start time"
        aria-invalid={bad}
        value={text}
        disabled={!on}
        onChange={(e) => onText(e.target.value)}
        sx={{
          width: 72,
          height: 32,
          px: '10px',
          borderRadius: '8px',
          border: `1px solid ${bad ? 'var(--fs-bad, #FF7A86)' : C.border}`,
          bgcolor: 'rgb(var(--fs-card))',
          color: 'rgb(var(--fs-text))',
          font: 'inherit',
          fontSize: 13.5,
          textAlign: 'center',
          fontVariantNumeric: 'tabular-nums',
          opacity: on ? 1 : 0.4,
          outline: 0,
          '&:focus': { borderColor: bad ? '#FF7A86' : 'rgb(var(--fs-accent))' },
        }}
      />
    </Box>
  )
}

function Radio({ on, title, body, disabled, onClick }) {
  return (
    <ButtonBase
      role="radio"
      aria-checked={on}
      disabled={disabled}
      onClick={onClick}
      sx={{
        display: 'flex',
        alignItems: 'flex-start',
        justifyContent: 'flex-start',
        gap: '12px',
        width: '100%',
        p: '12px 14px',
        borderRadius: '10px',
        border: `1px solid ${on ? 'rgb(var(--fs-accent))' : C.border}`,
        bgcolor: on ? 'rgb(var(--fs-accent) / 0.1)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.02)',
        color: 'rgb(var(--fs-text))',
        fontFamily: 'inherit',
        textAlign: 'left',
        '&.Mui-focusVisible': { outline: `2px solid ${C.link}`, outlineOffset: 2 },
      }}
    >
      <Box
        sx={{
          width: 18,
          height: 18,
          mt: '1px',
          flexShrink: 0,
          borderRadius: '50%',
          border: `2px solid ${on ? 'rgb(var(--fs-accent))' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)'}`,
          display: 'grid',
          placeItems: 'center',
        }}
      >
        {on && <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: 'rgb(var(--fs-accent))' }} />}
      </Box>
      <Box>
        <Box sx={{ fontSize: 14, fontWeight: 600 }}>{title}</Box>
        <Box sx={{ fontSize: 12.5, color: C.muted, mt: '2px', lineHeight: 1.45 }}>{body}</Box>
      </Box>
    </ButtonBase>
  )
}

const ErrorText = ({ children }) =>
  children ? (
    <Box role="alert" sx={{ fontSize: 13, color: C.danger, lineHeight: 1.5 }}>
      {children}
    </Box>
  ) : null

function LinkTab({ url, start, owner, restricted, linksAllowed = true, busy, error, onRestrict, onMakeLink }) {
  const [at, setAt] = React.useState(false)
  const [text, setText] = React.useState(startText(start))
  const seconds = at ? readStart(text) : null
  return (
    <>
      <Box sx={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
        <CopyBox value={seconds ? `${url}?t=${seconds}` : url} disabled={restricted} />
        {restricted ? (
          <Box sx={{ fontSize: 13, color: C.muted, lineHeight: 1.5 }}>
            {owner
              ? 'This link now works only for you and administrators. '
              : 'It opens only through links its owner makes.'}
            {owner && linksAllowed && (
              <Box
                component="button"
                type="button"
                onClick={onMakeLink}
                sx={{
                  all: 'unset',
                  cursor: 'pointer',
                  color: C.link,
                  fontWeight: 600,
                  '&:focus-visible': { outline: `2px solid ${C.link}`, outlineOffset: 2 },
                }}
              >
                Create a link to share
              </Box>
            )}
          </Box>
        ) : (
          <StartAt on={at} onToggle={setAt} text={text} onText={setText} />
        )}
      </Box>
      {owner && (
        <Box
          role="radiogroup"
          aria-label="Who can open it"
          sx={{
            pt: '18px',
            borderTop: `1px solid ${C.rowBorder}`,
            display: 'flex',
            flexDirection: 'column',
            gap: '8px',
          }}
        >
          <Box sx={{ ...label, mb: '2px' }}>Who can open it</Box>
          <Radio
            on={!restricted}
            disabled={busy}
            onClick={() => restricted && onRestrict(false)}
            title="Anyone with the link"
            body="The video’s own link always works."
          />
          {(linksAllowed || restricted) && (
            <Radio
              on={restricted}
              disabled={busy || (!linksAllowed && !restricted)}
              onClick={() => !restricted && linksAllowed && onRestrict(true)}
              title="Only links I create"
              body={
                !linksAllowed && !restricted
                  ? 'Share links are turned off on this server.'
                  : 'The video leaves the public feed, and each link you make can expire or be turned off.'
              }
            />
          )}
          <ErrorText>{error}</ErrorText>
        </Box>
      )}
    </>
  )
}

function EmbedTab({ videoId, start, restricted, phone }) {
  const [at, setAt] = React.useState(false)
  const [text, setText] = React.useState(startText(start))
  const [autoplay, setAutoplay] = React.useState(false)
  const [loop, setLoop] = React.useState(false)
  const [copied, copy] = useCopied()
  if (restricted)
    return (
      <Box sx={{ p: '28px 20px', borderRadius: '12px', border: `1px dashed ${C.border}`, textAlign: 'center' }}>
        <LockIcon sx={{ color: C.muted }} />
        <Box sx={{ fontWeight: 700, fontSize: 15, mt: '8px' }}>This video can’t be embedded</Box>
        <Box sx={{ fontSize: 13.5, color: C.muted, mt: '4px', lineHeight: 1.5 }}>
          It opens only through links you create. Choose “Anyone with the link” to embed it.
        </Box>
      </Box>
    )
  const options = { start: at ? readStart(text) : null, autoplay, loop }
  const preview = embedUrl(window.location.origin, videoId, options)
  const code =
    `<iframe src="${embedUrl(shareOrigin(), videoId, options).replace(/&/g, '&amp;')}" width="640" height="360" ` +
    'allow="autoplay; fullscreen" allowfullscreen></iframe>'
  return (
    <>
      <Box
        sx={{
          aspectRatio: '16 / 9',
          width: phone ? '100%' : 380,
          mx: 'auto',
          flexShrink: 0,
          borderRadius: '10px',
          overflow: 'hidden',
          border: `1px solid ${C.border}`,
          bgcolor: '#000',
        }}
      >
        <Box
          component="iframe"
          key={preview}
          title="Preview of the embedded player"
          src={`${preview}${preview.includes('?') ? '&' : '?'}preview=1`}
          allow="autoplay; fullscreen"
          sx={{ display: 'block', width: '100%', height: '100%', border: 0 }}
        />
      </Box>
      <Box sx={{ display: 'flex', columnGap: '22px', rowGap: '4px', flexWrap: 'wrap', alignItems: 'center' }}>
        <StartAt on={at} onToggle={setAt} text={text} onText={setText} />
        <Tick on={autoplay} onChange={setAutoplay}>
          Play automatically, muted
        </Tick>
        <Tick on={loop} onChange={setLoop}>
          Loop
        </Tick>
      </Box>
      <Box
        sx={{ borderRadius: '10px', border: `1px solid ${C.border}`, bgcolor: 'rgb(var(--fs-card))', p: '12px 14px' }}
      >
        <Box sx={{ ...mono, fontSize: 12.5, lineHeight: 1.6, overflowWrap: 'anywhere' }}>{code}</Box>
      </Box>
      <Box sx={{ display: 'flex', justifyContent: 'flex-end', mt: '-6px' }}>
        <SButton
          variant="primary"
          onClick={() => copy(code)}
          startIcon={copied === code ? <CheckIcon /> : <ContentCopyIcon />}
        >
          {copied === code ? 'Copied' : 'Copy code'}
        </SButton>
      </Box>
    </>
  )
}

const pad = (n) => String(n).padStart(2, '0')
/** A datetime-local value, in this browser's time zone. */
const localTime = (d) =>
  `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
const inTwoWeeks = () => {
  const d = new Date()
  d.setDate(d.getDate() + 14)
  d.setHours(18, 0, 0, 0)
  return localTime(d)
}

function LinkRow({ link, first, fresh, copied, phone, asking, busy, onCopy, onAsk, onEnd }) {
  const over = link.state !== 'on'
  return (
    <Box
      component="li"
      sx={{
        p: '11px 10px 11px 14px',
        borderTop: first ? 0 : `1px solid ${C.rowBorder}`,
        bgcolor: fresh ? 'rgb(var(--fs-accent) / 0.1)' : 'transparent',
      }}
    >
      <Box sx={{ display: 'flex', alignItems: 'center', gap: '10px', opacity: over ? 0.6 : 1 }}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Box
            sx={{ fontSize: 14, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
          >
            {link.name || 'No name'}
          </Box>
          <Box
            sx={{
              fontSize: 12.5,
              color: C.muted,
              mt: '2px',
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
            }}
          >
            {endText(link)} · {link.views.toLocaleString()} {link.views === 1 ? 'view' : 'views'}
            {!phone && (
              <Box component="span" sx={{ ...mono, fontSize: 12, ml: '12px', color: C.faint }}>
                {`${shareOrigin()}${link.path}`.replace(/^https?:\/\//, '')}
              </Box>
            )}
          </Box>
        </Box>
        {!over && (
          <SButton size="sm" onClick={onCopy} startIcon={copied ? <CheckIcon /> : <ContentCopyIcon />}>
            {copied ? 'Copied' : 'Copy'}
          </SButton>
        )}
        <SButton size="sm" variant="ghost" disabled={busy} onClick={over ? onEnd : () => onAsk(true)}>
          {over ? 'Remove' : 'Turn off'}
        </SButton>
      </Box>
      {asking && !over && (
        <Box
          role="group"
          aria-label="Turn off this link"
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            flexWrap: 'wrap',
            mt: '10px',
            mr: '4px',
            p: '10px 10px 10px 14px',
            borderRadius: '10px',
            bgcolor: 'rgba(255,122,134,0.07)',
            border: '1px solid rgba(255,122,134,0.3)',
            fontSize: 13.5,
          }}
        >
          <Box sx={{ flex: phone ? '1 1 100%' : '1 1 170px', lineHeight: 1.45 }}>
            Turn it off now? Anyone who has it loses access, and it can’t be turned back on.
          </Box>
          <SButton size="sm" variant="ghost" autoFocus onClick={() => onAsk(false)}>
            Keep it
          </SButton>
          <SButton size="sm" variant="danger" disabled={busy} onClick={onEnd}>
            Turn off
          </SButton>
        </Box>
      )}
    </Box>
  )
}

function ExpiringTab({ videoId, phone, links, restricted, onSharing }) {
  const [life, setLife] = React.useState('7 days')
  const [until, setUntil] = React.useState(inTwoWeeks)
  const [name, setName] = React.useState('')
  const [fresh, setFresh] = React.useState(null)
  const [asking, setAsking] = React.useState(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState(null)
  const [copied, copy] = useCopied()
  const hours = LIVES.find(([text]) => text === life)[1]

  const run = (call) => {
    setBusy(true)
    setError(null)
    return call
      .then(({ data }) => {
        onSharing(data)
        return data
      })
      .catch((e) => setError(refusal(e)))
      .finally(() => setBusy(false))
  }
  const address = (link) => `${shareOrigin()}${link.path}`
  const create = async (e) => {
    e.preventDefault()
    const end = new Date(until)
    if (!hours && Number.isNaN(end.getTime())) {
      setError('Pick when the link stops working.')
      return
    }
    const made = await run(
      ShareService.createLink(videoId, { name: name.trim(), ...(hours ? { hours } : { until: end.toISOString() }) }),
    )
    if (!made) return
    setName('')
    setFresh(made.link.id)
    copy(address(made.link), made.link.id)
  }
  return (
    <>
      <Box component="form" onSubmit={create} sx={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
        <Field label="Works for">
          <Box role="group" aria-label="Works for" sx={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
            {LIVES.map(([text]) => (
              <ChipToggle key={text} selected={life === text} onClick={() => setLife(text)}>
                {text}
              </ChipToggle>
            ))}
          </Box>
        </Field>
        {!hours && (
          <Field label="Until" htmlFor="share-until">
            <TextInput
              id="share-until"
              type="datetime-local"
              value={until}
              min={localTime(new Date())}
              onChange={(e) => setUntil(e.target.value)}
              sx={{ width: phone ? '100%' : 240, colorScheme: 'var(--fs-scheme, dark)' }}
            />
          </Field>
        )}
        <Field label="Name" htmlFor="share-name" hint="Only you see it." error={error}>
          <Box sx={{ display: 'flex', gap: '8px' }}>
            <TextInput
              id="share-name"
              placeholder="Who or what it’s for"
              maxLength={100}
              autoComplete="off"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <SButton variant="primary" type="submit" disabled={busy} sx={{ height: 38 }}>
              Create link
            </SButton>
          </Box>
        </Field>
      </Box>
      {!links && (
        <Box sx={{ display: 'grid', placeItems: 'center', py: 2 }}>
          <CircularProgress size={22} aria-label="Loading your links" />
        </Box>
      )}
      {links?.length > 0 && (
        <Box>
          <Box sx={{ ...label, mb: '8px' }}>Your links</Box>
          <Box
            component="ul"
            sx={{
              m: 0,
              p: 0,
              listStyle: 'none',
              borderRadius: '12px',
              border: `1px solid ${C.rowBorder}`,
              bgcolor: 'rgb(var(--fs-card))',
              overflow: 'hidden',
            }}
          >
            {links.map((link, i) => (
              <LinkRow
                key={link.id}
                link={link}
                first={i === 0}
                fresh={fresh === link.id && link.state === 'on'}
                copied={copied === link.id}
                phone={phone}
                busy={busy}
                asking={asking === link.id}
                onCopy={() => copy(address(link), link.id)}
                onAsk={(on) => setAsking(on ? link.id : null)}
                onEnd={() => run(ShareService.endLink(videoId, link.id)).then(() => setAsking(null))}
              />
            ))}
          </Box>
        </Box>
      )}
      {links?.length === 0 && !restricted && (
        <Box
          sx={{
            fontSize: 13,
            color: C.muted,
            lineHeight: 1.5,
            p: '14px 16px',
            borderRadius: '10px',
            border: `1px dashed ${C.border}`,
          }}
        >
          While “Anyone with the link” is on, the video’s own link still opens it after these expire. Change that under
          Link.
        </Box>
      )}
    </>
  )
}

/**
 * Sharing a video. `owner`: whoever may edit it, who also gets the links that expire and
 * says whether the video's own link works. `start` is where the player was as it opened.
 * `token` is the share link it was opened with, which is then the one to pass on.
 * `onAccess({ links_only, private })` is told when who can open it changes.
 */
export default function ShareDialog({
  open,
  onClose,
  videoId,
  title,
  start,
  owner,
  token,
  linksOnly = false,
  onAccess,
}) {
  const { fullScreen: phone, PaperProps } = useMobileFullScreenDialog()
  const [tab, setTab] = React.useState('link')
  const [sharing, setSharing] = React.useState(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState(null)
  const restricted = sharing?.links_only ?? linksOnly
  // The server can turn share links off for everyone (ENABLE_SHARE_LINKS). A video that
  // is already links-only can still be switched back to anyone; nothing new can be made.
  const linksAllowed = sharing?.allowed !== false
  const passOn = !owner && token

  React.useEffect(() => {
    if (!open) return undefined
    let gone = false
    setTab('link')
    setSharing(null)
    setError(null)
    if (owner)
      ShareService.getLinks(videoId).then(
        ({ data }) => !gone && setSharing(data),
        (e) => !gone && setError(refusal(e)),
      )
    return () => {
      gone = true
    }
  }, [open, owner, videoId])

  const restrict = (on) => {
    setBusy(true)
    setError(null)
    ShareService.setAccess(videoId, on ? 'links' : 'anyone')
      .then(({ data }) => {
        setSharing(data)
        onAccess?.({ links_only: data.links_only, private: data.private })
      })
      .catch((e) => setError(refusal(e)))
      .finally(() => setBusy(false))
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      fullScreen={phone}
      maxWidth={false}
      aria-label="Share"
      // The page's own keys (play, next video) are not for what is typed or pressed here.
      onKeyDown={(e) => e.key !== 'Escape' && e.stopPropagation()}
      PaperProps={{
        sx: {
          ...PaperProps.sx,
          color: 'rgb(var(--fs-text))',
          backgroundImage: 'none',
          overflow: 'hidden',
          ...(!phone && { width: 580, maxHeight: 'calc(100% - 32px)', m: 2 }),
        },
      }}
    >
      <DialogHead title="Share" sub={title} phone={phone} onClose={onClose} />
      {(owner || !restricted) && (
        <Box sx={{ px: phone ? 2 : 3, pb: '4px', flexShrink: 0 }}>
          <Segmented
            fullWidth
            label="How to share"
            value={tab}
            onChange={setTab}
            options={[
              { value: 'link', label: 'Link', icon: <LinkIcon /> },
              { value: 'embed', label: 'Embed', icon: <CodeIcon /> },
              ...(owner && linksAllowed
                ? [{ value: 'expiring', label: phone ? 'Expiring' : 'Expiring links', icon: <TimerOutlinedIcon /> }]
                : []),
            ]}
          />
        </Box>
      )}
      <Box
        sx={{
          p: phone ? '18px 16px 24px' : '18px 24px 24px',
          overflowY: 'auto',
          display: 'flex',
          flexDirection: 'column',
          gap: '20px',
        }}
      >
        {tab === 'link' && (
          <LinkTab
            linksAllowed={linksAllowed}
            url={`${shareOrigin()}${passOn ? `/s/${token}` : `/w/${videoId}`}`}
            start={start}
            owner={owner}
            restricted={restricted && !passOn}
            busy={busy}
            error={error}
            onRestrict={restrict}
            onMakeLink={() => setTab('expiring')}
          />
        )}
        {tab === 'embed' && <EmbedTab videoId={videoId} start={start} restricted={restricted} phone={phone} />}
        {tab === 'expiring' && (
          <ExpiringTab
            videoId={videoId}
            phone={phone}
            links={sharing?.links ?? (error ? [] : null)}
            restricted={restricted}
            onSharing={setSharing}
          />
        )}
      </Box>
    </Dialog>
  )
}
