import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import Popover from '@mui/material/Popover'
import { CheckIcon, InfoIcon, LockIcon } from './settingsIcons'
import { lockNote, useSettingLock } from '../../common/settingLocks'

// The building blocks every Settings page is made from: a page header, sections
// of cards, rows of name + description + control, and the controls themselves.
// Colours are the navy theme's; status accents are white, warnings amber.

export const SETTINGS_COLORS = {
  card: 'rgb(var(--fs-card))',
  cardBorder: 'rgb(var(--fs-line) / 0.11)',
  rowBorder: 'rgb(var(--fs-line) / 0.08)',
  nested: 'rgb(var(--fs-void) / 0.35)',
  raised: 'rgb(var(--fs-raised))',
  raisedBorder: 'rgb(var(--fs-edge))',
  text: 'rgb(var(--fs-text))',
  soft: 'rgb(var(--fs-bright))',
  muted: 'rgb(var(--fs-muted))',
  faint: 'rgb(var(--fs-faint))',
  link: 'rgb(var(--fs-link))',
  accent: 'rgb(var(--fs-accent))',
  primary: 'rgb(var(--fs-primary))',
  warn: 'var(--fs-warn, #FFDC48)',
  danger: 'var(--fs-bad, #FF99A2)',
}

const C = SETTINGS_COLORS

// The API serialises these columns as naive UTC, so the zone has to be supplied.
export const parseUtc = (value) => {
  if (!value) return null
  const parsed = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(value) ? value : `${value}Z`)
  return Number.isNaN(parsed.getTime()) ? null : parsed
}

export const shortDate = (date) =>
  date.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    ...(date.getFullYear() !== new Date().getFullYear() && { year: 'numeric' }),
  })

/** "Just now", "12 minutes ago", "3 hours ago", "Yesterday", then a date. */
export const relativeTime = (value) => {
  const date = parseUtc(value)
  if (!date) return null
  const minutes = Math.round((Date.now() - date.getTime()) / 60000)
  if (minutes < 2) return 'Just now'
  if (minutes < 60) return `${minutes} minutes ago`
  const startOfToday = new Date()
  startOfToday.setHours(0, 0, 0, 0)
  if (date >= startOfToday) {
    const hours = Math.round(minutes / 60)
    return hours === 1 ? 'An hour ago' : `${hours} hours ago`
  }
  const startOfYesterday = new Date(startOfToday.getTime() - 86400000)
  if (date >= startOfYesterday) return 'Yesterday'
  return shortDate(date)
}

export const settingsLinkSx = {
  color: C.link,
  textDecoration: 'none',
  fontWeight: 500,
  '&:hover': { textDecoration: 'underline' },
}

/** A page: title, one line on what it is for, an optional action on the right, then its sections. */
export function SettingsPage({ title, description, action, children }) {
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      <Box
        component="header"
        sx={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', gap: 2, flexWrap: 'wrap' }}
      >
        <Box sx={{ minWidth: 0 }}>
          <Box component="h1" sx={{ m: 0, fontSize: 26, fontWeight: 700, letterSpacing: '-0.015em', lineHeight: 1.4 }}>
            {title}
          </Box>
          {description && (
            <Box
              component="p"
              sx={{
                m: 0,
                mt: '6px',
                fontSize: 14,
                lineHeight: 1.55,
                color: C.muted,
                maxWidth: 560,
                '& a': settingsLinkSx,
              }}
            >
              {description}
            </Box>
          )}
        </Box>
        {action}
      </Box>
      {children}
    </Box>
  )
}

/** A titled group of settings. On a phone the title shrinks to a small caps label, like a native settings list. */
export function SettingsSection({ title, description, aside, children, sx }) {
  return (
    <Box component="section" sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, ...sx }}>
      {(title || aside) && (
        <Box sx={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 1.5 }}>
          <Box>
            {title && (
              <Box
                component="h2"
                sx={{
                  m: 0,
                  px: { xs: '6px', sm: 0 },
                  fontSize: { xs: 11, sm: 15 },
                  fontWeight: { xs: 700, sm: 600 },
                  letterSpacing: { xs: '0.09em', sm: 0 },
                  textTransform: { xs: 'uppercase', sm: 'none' },
                  color: { xs: C.faint, sm: C.text },
                  lineHeight: 1.4,
                }}
              >
                {title}
              </Box>
            )}
            {description && (
              <Box
                component="p"
                sx={{ m: 0, mt: '3px', px: { xs: '6px', sm: 0 }, fontSize: 13, lineHeight: 1.5, color: C.muted }}
              >
                {description}
              </Box>
            )}
          </Box>
          {aside && <Box sx={{ fontSize: 13, color: C.muted, flexShrink: 0 }}>{aside}</Box>}
        </Box>
      )}
      {children}
    </Box>
  )
}

export function SettingsCard({ children, sx, ...rest }) {
  return (
    <Box
      className="fs-box"
      sx={{
        bgcolor: C.card,
        border: `1px solid ${C.cardBorder}`,
        borderRadius: '14px',
        overflow: 'hidden',
        ...sx,
      }}
      {...rest}
    >
      {children}
    </Box>
  )
}

const rowTitleSx = {
  fontSize: 14,
  fontWeight: 600,
  color: C.text,
  display: 'flex',
  alignItems: 'center',
  gap: 1,
  flexWrap: 'wrap',
  lineHeight: 1.4,
}

/** The line under a setting a server lock holds: why it can't be changed here. */
export function LockNote({ lock, sx }) {
  if (!lock) return null
  return (
    <Box
      sx={{
        display: 'flex',
        alignItems: 'flex-start',
        gap: '6px',
        mt: '6px',
        fontSize: 12.5,
        lineHeight: 1.5,
        color: C.faint,
        '& svg': { flexShrink: 0, mt: '2px' },
        '& code': { ...monoSx, fontSize: 12, color: C.soft },
        ...sx,
      }}
    >
      <LockIcon size={14} />
      <span>{lockNote(lock)}</span>
    </Box>
  )
}

/** More about a setting than its one line: opens on a click, a tap, or Enter, and Escape closes it. */
export function InfoButton({ about, children }) {
  const [anchor, setAnchor] = React.useState(null)
  const id = React.useId()
  return (
    <>
      <ButtonBase
        aria-label={`More about ${about}`}
        aria-expanded={Boolean(anchor)}
        aria-controls={anchor ? id : undefined}
        onClick={(e) => setAnchor(e.currentTarget)}
        sx={{
          width: 28,
          height: 28,
          m: '-6px',
          borderRadius: '50%',
          color: C.faint,
          '&:hover': { color: 'rgb(var(--fs-text))' },
          '&.Mui-focusVisible': { outline: `2px solid ${C.link}`, outlineOffset: -2 },
        }}
      >
        <InfoIcon size={16} />
      </ButtonBase>
      <Popover
        id={id}
        open={Boolean(anchor)}
        anchorEl={anchor}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }}
        slotProps={{
          paper: {
            sx: {
              mt: '6px',
              maxWidth: 320,
              p: '12px 14px',
              borderRadius: '12px',
              bgcolor: C.raised,
              backgroundImage: 'none',
              border: `1px solid ${C.raisedBorder}`,
              boxShadow: '0 18px 44px rgba(0, 0, 0, 0.55)',
              fontSize: 13,
              lineHeight: 1.55,
              color: C.soft,
              '& p': { m: 0 },
              '& p + p': { mt: '8px' },
              '& a': settingsLinkSx,
            },
          },
        }}
      >
        {children}
      </Popover>
    </>
  )
}

/**
 * One choice of a few, each with a line about it, as the rows of a card. Each option:
 * { value, label, description, info }. `setting` is its key in config.json, as for SettingRow.
 */
export function RadioRows({ label, value, onChange, options, setting }) {
  const lock = useSettingLock(setting)
  const name = React.useId()
  return (
    <Box role="radiogroup" aria-label={label}>
      {options.map((opt, n) => {
        const on = opt.value === value
        const id = `${name}-${opt.value}`
        return (
          <Box
            key={opt.value}
            sx={{
              display: 'flex',
              alignItems: 'center',
              gap: '12px',
              pr: { xs: '16px', sm: '20px' },
              borderTop: n ? `1px solid ${C.rowBorder}` : 0,
              opacity: lock && !on ? 0.45 : 1,
            }}
          >
            <Box
              component="label"
              htmlFor={id}
              sx={{ flex: 1, minWidth: 0, display: 'flex', gap: '12px', pl: { xs: '16px', sm: '20px' }, py: '13px', cursor: lock ? 'default' : 'pointer' }}
            >
              <Box
                component="input"
                type="radio"
                id={id}
                name={name}
                checked={on}
                disabled={Boolean(lock)}
                onChange={() => onChange(opt.value)}
                sx={{ m: 0, mt: '2px', width: 16, height: 16, flexShrink: 0, accentColor: C.accent, cursor: 'inherit' }}
              />
              <Box sx={{ minWidth: 0 }}>
                <Box sx={{ fontSize: 14, fontWeight: 600, lineHeight: 1.4 }}>{opt.label}</Box>
                {opt.description && (
                  <Box sx={{ mt: '2px', fontSize: 13, lineHeight: 1.5, color: C.muted }}>{opt.description}</Box>
                )}
              </Box>
            </Box>
            {opt.info && <InfoButton about={opt.label}>{opt.info}</InfoButton>}
          </Box>
        )
      })}
      {lock && (
        <Box sx={{ px: { xs: '16px', sm: '20px' }, pb: '12px', pt: '6px', borderTop: `1px solid ${C.rowBorder}` }}>
          <LockNote lock={lock} />
        </Box>
      )}
    </Box>
  )
}

// A fieldset disables every control inside it.
const lockedFieldsetSx = { border: 0, p: 0, m: 0, minWidth: 0, display: 'contents' }

/**
 * One setting: its name and what it does on the left, its control on the right.
 * `stack` puts a wide control (a field or a select) under the text on a phone;
 * `nested` indents a row that depends on the one above it, and `disabled` fades
 * it while that parent is off. `htmlFor` makes the name the control's label, so
 * clicking it works the control too. `setting` is its key in config.json
 * ("app_config.allow_public_upload"): when the server locks it the control is
 * disabled and the row says why.
 */
export function SettingRow({ title, description, children, htmlFor, icon, nested, disabled, top, stack, setting, sx }) {
  const lock = useSettingLock(setting)
  return (
    <Box
      sx={{
        display: 'flex',
        flexDirection: stack ? { xs: 'column', sm: 'row' } : 'row',
        alignItems: stack ? { xs: 'stretch', sm: top ? 'flex-start' : 'center' } : top ? 'flex-start' : 'center',
        gap: { xs: stack ? '10px' : '14px', sm: '20px' },
        px: { xs: '16px', sm: '20px' },
        py: { xs: '14px', sm: '16px' },
        pl: nested ? { xs: '32px', sm: '56px' } : undefined,
        borderTop: `1px solid ${C.rowBorder}`,
        '&:first-of-type': { borderTop: 0 },
        bgcolor: nested ? C.nested : undefined,
        opacity: disabled ? 0.45 : 1,
        transition: 'opacity 0.15s',
        ...sx,
      }}
    >
      {icon}
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Box
          component={htmlFor ? 'label' : 'div'}
          htmlFor={htmlFor}
          sx={{ ...rowTitleSx, cursor: htmlFor ? 'pointer' : undefined }}
        >
          {title}
        </Box>
        {description && (
          <Box sx={{ fontSize: 13, lineHeight: 1.5, color: C.muted, mt: '3px', '& a': settingsLinkSx }}>
            {description}
          </Box>
        )}
        <LockNote lock={lock} />
      </Box>
      {lock ? (
        <Box component="fieldset" disabled sx={lockedFieldsetSx}>
          {children}
        </Box>
      ) : (
        children
      )}
    </Box>
  )
}

/** An on/off switch. A real button with role="switch", so a disabled fieldset disables it too. */
export function SettingSwitch({ checked, onChange, id, label, disabled }) {
  return (
    <Box
      component="button"
      type="button"
      role="switch"
      id={id}
      aria-checked={Boolean(checked)}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      sx={{
        position: 'relative',
        width: 38,
        height: 22,
        borderRadius: '11px',
        border: 0,
        p: 0,
        bgcolor: checked ? C.accent : 'rgb(var(--fs-track))',
        cursor: 'pointer',
        flexShrink: 0,
        transition: 'background-color 0.15s',
        '&::after': {
          content: '""',
          position: 'absolute',
          top: 3,
          left: 3,
          width: 16,
          height: 16,
          borderRadius: '50%',
          bgcolor: '#fff',
          transition: 'transform 0.15s',
          transform: checked ? 'translateX(16px)' : 'none',
        },
        '&:focus-visible': { outline: `2px solid ${C.link}`, outlineOffset: 2 },
        '&:disabled': { cursor: 'default', opacity: 0.6 },
      }}
    />
  )
}

/** The common case: a row whose control is a switch, with the name wired up as its label. */
export function SwitchRow({ id, title, description, checked, onChange, disabled, nested, top, setting }) {
  const lock = useSettingLock(setting)
  return (
    <SettingRow
      title={title}
      description={description}
      htmlFor={id}
      nested={nested}
      disabled={disabled}
      top={top}
      setting={setting}
    >
      <SettingSwitch id={id} checked={checked} onChange={onChange} disabled={disabled || Boolean(lock)} />
    </SettingRow>
  )
}

const BUTTON_VARIANTS = {
  primary: { bgcolor: C.primary, borderColor: C.primary, color: '#fff', '&:hover': { bgcolor: 'rgb(var(--fs-button))' } },
  outline: {
    bgcolor: 'transparent',
    borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.18)',
    color: 'rgb(var(--fs-text))',
    '&:hover': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.07)' },
  },
  ghost: {
    bgcolor: 'transparent',
    borderColor: 'transparent',
    color: 'rgb(var(--fs-soft))',
    '&:hover': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.07)' },
  },
  danger: {
    bgcolor: 'transparent',
    borderColor: 'rgba(255, 122, 134, 0.45)',
    color: C.danger,
    '&:hover': { bgcolor: 'rgba(255, 122, 134, 0.08)' },
  },
  warn: {
    bgcolor: 'transparent',
    borderColor: 'rgba(255, 220, 72, 0.5)',
    color: C.warn,
    '&:hover': { bgcolor: 'rgba(255, 220, 72, 0.08)' },
  },
}

/** The Settings button. Not MUI's Button: the theme's small-size negative margin and caps would fight the design. */
export const SButton = React.forwardRef(function SButton(
  { variant = 'outline', size = 'md', startIcon, endIcon, children, sx, ...rest },
  ref,
) {
  const small = size === 'sm'
  return (
    <ButtonBase
      ref={ref}
      className="fs-btn"
      data-variant={variant}
      sx={{
        display: 'inline-flex',
        alignItems: 'center',
        justifyContent: 'center',
        gap: '8px',
        height: small ? 30 : 36,
        px: small ? '10px' : '14px',
        borderRadius: '9px',
        border: '1px solid',
        fontFamily: 'inherit',
        fontSize: small ? 12.5 : 13,
        fontWeight: 600,
        lineHeight: 1,
        whiteSpace: 'nowrap',
        flexShrink: 0,
        textDecoration: 'none',
        transition: 'background-color 0.15s, border-color 0.15s',
        '& svg': { width: 16, height: 16 },
        '&.Mui-focusVisible': { outline: `2px solid ${C.link}`, outlineOffset: 2 },
        '&.Mui-disabled': { opacity: 0.5 },
        ...BUTTON_VARIANTS[variant],
        ...sx,
      }}
      {...rest}
    >
      {startIcon}
      {children}
      {endIcon}
    </ButtonBase>
  )
})

/** A square icon-only button. Always give it an aria-label. */
export const IconBtn = React.forwardRef(function IconBtn({ children, tone, size = 34, sx, ...rest }, ref) {
  return (
    <ButtonBase
      ref={ref}
      sx={{
        width: size,
        height: size,
        borderRadius: '8px',
        flexShrink: 0,
        color: tone === 'danger' ? C.danger : C.muted,
        transition: 'background-color 0.15s, color 0.15s',
        '& svg': { width: 17, height: 17 },
        '&:hover': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.07)', color: tone === 'danger' ? C.danger : 'rgb(var(--fs-text))' },
        '&.Mui-focusVisible': { outline: `2px solid ${C.link}`, outlineOffset: 1 },
        '&.Mui-disabled': { opacity: 0.4 },
        ...sx,
      }}
      {...rest}
    >
      {children}
    </ButtonBase>
  )
})

export const inputBaseSx = (error) => ({
  width: '100%',
  height: 38,
  px: '12px',
  boxSizing: 'border-box',
  borderRadius: '9px',
  border: `1px solid ${error ? 'var(--fs-bad, #FF7A86)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.16)'}`,
  bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.04)',
  color: 'rgb(var(--fs-text))',
  fontFamily: 'inherit',
  fontSize: 14,
  colorScheme: 'var(--fs-scheme, dark)',
  transition: 'border-color 0.15s, box-shadow 0.15s',
  '&::placeholder': { color: C.faint, opacity: 1 },
  '&:focus': {
    outline: 'none',
    borderColor: error ? '#FF7A86' : C.accent,
    boxShadow: `0 0 0 3px ${error ? 'rgba(255, 122, 134, 0.25)' : 'rgb(var(--fs-accent) / 0.25)'}`,
  },
  '&:disabled': { opacity: 0.6 },
})

const MONO = 'Consolas, Menlo, Monaco, monospace'

export const TextInput = React.forwardRef(function TextInput({ mono, multiline, error, sx, ...rest }, ref) {
  return (
    <Box
      component={multiline ? 'textarea' : 'input'}
      ref={ref}
      sx={{
        ...inputBaseSx(error),
        ...(mono && { fontFamily: MONO, fontSize: 12.5 }),
        ...(multiline && { height: 'auto', py: '10px', lineHeight: 1.5, resize: 'vertical' }),
        ...sx,
      }}
      {...rest}
    />
  )
})

export function SelectInput({ children, sx, ...rest }) {
  return (
    <Box
      component="select"
      sx={{ ...inputBaseSx(false), cursor: 'pointer', '& option': { bgcolor: C.card, color: 'rgb(var(--fs-text))' }, ...sx }}
      {...rest}
    >
      {children}
    </Box>
  )
}

/** A labelled field: label above, control, then a hint (or the error, in its place). */
export function Field({ label, htmlFor, hint, error, setting, children, sx }) {
  const lock = useSettingLock(setting)
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: '6px', minWidth: 0, ...sx }}>
      {label && (
        <Box component="label" htmlFor={htmlFor} sx={{ fontSize: 13, fontWeight: 600, color: C.soft }}>
          {label}
        </Box>
      )}
      {children}
      {(error || hint) && (
        <Box sx={{ fontSize: 12.5, lineHeight: 1.5, color: error ? C.danger : C.muted, '& a': settingsLinkSx }}>
          {error || hint}
        </Box>
      )}
      <LockNote lock={lock} sx={{ mt: 0 }} />
    </Box>
  )
}

/**
 * A row of mutually exclusive choices. Each option: { value, label, icon, count }.
 * `fullWidth` stretches it across its row: true always, 'xs' only on a phone.
 */
export function Segmented({ value, onChange, options, label, fullWidth, sx }) {
  const stretch = fullWidth === 'xs' ? { xs: 1, sm: 'none' } : fullWidth ? 1 : 'none'
  return (
    <Box
      role="group"
      aria-label={label}
      className="fs-seg"
      sx={{
        display: fullWidth === 'xs' ? { xs: 'flex', sm: 'inline-flex' } : fullWidth ? 'flex' : 'inline-flex',
        p: '3px',
        gap: '2px',
        borderRadius: '10px',
        bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.06)',
        flexShrink: 0,
        ...sx,
      }}
    >
      {options.map((opt) => {
        const on = opt.value === value
        return (
          <ButtonBase
            key={opt.value}
            aria-pressed={on}
            disabled={opt.disabled}
            onClick={() => onChange(opt.value)}
            sx={{
              flex: stretch,
              height: 32,
              px: '14px',
              gap: '7px',
              borderRadius: '7px',
              fontFamily: 'inherit',
              fontSize: 13,
              fontWeight: 600,
              whiteSpace: 'nowrap',
              color: on ? 'rgb(var(--fs-text))' : C.muted,
              bgcolor: on ? 'rgb(var(--fs-selected))' : 'transparent',
              boxShadow: on ? '0 1px 2px rgba(0, 0, 0, 0.35)' : 'none',
              transition: 'background-color 0.15s, color 0.15s',
              '& svg': { width: 15, height: 15 },
              '&:hover': { color: 'rgb(var(--fs-text))' },
              '&.Mui-focusVisible': { outline: `2px solid ${C.link}`, outlineOffset: 1 },
              '&.Mui-disabled': { opacity: 0.4 },
            }}
          >
            {opt.icon}
            {opt.label}
            {opt.count !== undefined && (
              <Box component="span" sx={{ color: on ? 'rgb(var(--fs-pale))' : 'inherit' }}>
                {opt.count}
              </Box>
            )}
          </ButtonBase>
        )
      })}
    </Box>
  )
}

/** A pill-shaped toggle for picking several of a few options (the qualities to transcode). */
export function ChipToggle({ selected, onClick, disabled, children }) {
  return (
    <ButtonBase
      aria-pressed={selected}
      onClick={onClick}
      disabled={disabled}
      sx={{
        height: 32,
        px: '12px',
        gap: '7px',
        borderRadius: '16px',
        border: `1px solid ${selected ? C.accent : 'rgb(var(--fs-tint, var(--fs-text)) / 0.18)'}`,
        bgcolor: selected ? C.raised : 'transparent',
        color: selected ? 'rgb(var(--fs-text))' : C.muted,
        fontFamily: 'inherit',
        fontSize: 13,
        fontWeight: 600,
        transition: 'background-color 0.15s, border-color 0.15s, color 0.15s',
        '&.Mui-focusVisible': { outline: `2px solid ${C.link}`, outlineOffset: 1 },
        '&.Mui-disabled': { opacity: 0.6 },
      }}
    >
      {selected && <CheckIcon size={14} />}
      {children}
    </ButtonBase>
  )
}

const PILL_TONES = {
  on: { color: 'var(--fs-ink, #F3F6F9)', border: 'rgb(var(--fs-tint, var(--fs-text)) / 0.2)', bg: 'rgb(var(--fs-tint, var(--fs-text)) / 0.07)', dot: 'rgb(var(--fs-text))' },
  off: { color: C.muted, border: 'rgb(var(--fs-tint, var(--fs-text)) / 0.14)', bg: 'transparent', dot: null },
  warn: { color: C.warn, border: 'rgba(255, 220, 72, 0.38)', bg: 'rgba(255, 220, 72, 0.08)', dot: C.warn },
  red: { color: C.danger, border: 'rgba(255, 122, 134, 0.38)', bg: 'rgba(255, 122, 134, 0.08)', dot: 'var(--fs-bad, #FF7A86)' },
  blue: { color: 'rgb(var(--fs-pale))', border: 'rgb(var(--fs-accent-deep))', bg: C.raised, dot: 'rgb(var(--fs-pale))' },
}

/** A status pill. White means on or healthy; amber needs attention; red is off or blocked. */
export function Pill({ tone = 'on', dot = true, children, sx }) {
  const t = PILL_TONES[tone]
  return (
    <Box
      component="span"
      sx={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '6px',
        height: 22,
        px: '9px',
        borderRadius: '11px',
        fontSize: 11.5,
        fontWeight: 600,
        letterSpacing: '0.01em',
        whiteSpace: 'nowrap',
        color: t.color,
        border: `1px solid ${t.border}`,
        bgcolor: t.bg,
        flexShrink: 0,
        ...sx,
      }}
    >
      {dot && (
        <Box
          component="i"
          sx={{
            width: 6,
            height: 6,
            borderRadius: '50%',
            bgcolor: t.dot || 'transparent',
            boxShadow: t.dot ? 'none' : `inset 0 0 0 1.5px ${C.faint}`,
          }}
        />
      )}
      {children}
    </Box>
  )
}

const TILE_TONES = {
  blue: { bg: C.raised, color: C.link },
  warn: { bg: 'rgba(255, 220, 72, 0.14)', color: C.warn },
  muted: { bg: 'rgb(var(--fs-raised-hover))', color: C.muted },
}

export function IconTile({ children, size = 38, tone = 'blue', sx }) {
  const t = TILE_TONES[tone]
  return (
    <Box
      sx={{
        width: size,
        height: size,
        borderRadius: size >= 44 ? '12px' : size <= 32 ? '8px' : '10px',
        display: 'grid',
        placeItems: 'center',
        bgcolor: t.bg,
        color: t.color,
        flexShrink: 0,
        ...sx,
      }}
    >
      {children}
    </Box>
  )
}

/** A callout across the page: amber for something that needs doing, blue for a pointer elsewhere. */
export function Note({ tone = 'warn', icon, children, action, sx }) {
  const warn = tone === 'warn'
  return (
    <Box
      sx={{
        display: 'flex',
        gap: '14px',
        alignItems: 'flex-start',
        flexWrap: 'wrap',
        p: '16px 18px',
        borderRadius: '14px',
        border: `1px solid ${warn ? 'rgba(255, 220, 72, 0.3)' : 'rgb(var(--fs-link) / 0.3)'}`,
        bgcolor: warn ? 'rgba(255, 220, 72, 0.06)' : 'rgb(var(--fs-accent) / 0.06)',
        ...sx,
      }}
    >
      {icon}
      <Box sx={{ flex: '1 1 220px', minWidth: 0 }}>{children}</Box>
      {action}
    </Box>
  )
}

const barSx = (floating) => ({
  position: 'sticky',
  bottom: floating ? 16 : 20,
  zIndex: 5,
  display: 'flex',
  alignItems: 'center',
  bgcolor: C.raised,
  border: `1px solid ${C.raisedBorder}`,
  boxShadow: floating ? '0 18px 40px rgba(0, 0, 0, 0.55)' : '0 18px 40px rgba(0, 0, 0, 0.5)',
})

/**
 * The bar for changes that didn't save by themselves: they need a yes, or the save failed.
 * It sticks to the bottom of the page; `floating`, in the phone layout, has bigger touch
 * targets.
 */
export function SaveBar({ title, hint, action, onDiscard, onSave, busy, floating }) {
  const buttonHeight = floating ? 44 : 36
  return (
    <Box
      role="region"
      aria-label="Unsaved changes"
      className="fs-box"
      sx={{
        ...barSx(floating),
        gap: floating ? '8px' : '10px',
        p: floating ? '10px 10px 10px 16px' : '10px 10px 10px 18px',
        borderRadius: floating ? '16px' : '14px',
      }}
    >
      <Box sx={{ flex: '1 1 auto', minWidth: 0, fontSize: 14, fontWeight: 600, lineHeight: 1.4 }}>
        {title}
        <Box
          component="span"
          sx={{ fontWeight: 400, color: C.warn, display: floating ? 'block' : 'inline', fontSize: floating ? 12.5 : 14 }}
        >
          {floating ? `${hint.charAt(0).toUpperCase()}${hint.slice(1)}` : ` · ${hint}`}
        </Box>
      </Box>
      <SButton variant="ghost" onClick={onDiscard} disabled={busy} sx={{ height: buttonHeight }}>
        Undo
      </SButton>
      <SButton variant="primary" onClick={onSave} disabled={busy} sx={{ height: buttonHeight }}>
        {busy ? 'Saving…' : action}
      </SButton>
    </Box>
  )
}

/** Says that a change is being saved, then that it was. Always there, so it is read out. */
export function SaveStatus({ saving, saved, floating }) {
  const shown = saving || saved
  return (
    <Box
      role="status"
      sx={{
        ...barSx(floating),
        ...(floating ? { width: 'fit-content', mx: 'auto' } : { alignSelf: 'flex-end' }),
        gap: '6px',
        height: 34,
        px: '14px',
        borderRadius: '17px',
        fontSize: 13,
        fontWeight: 600,
        pointerEvents: 'none',
        opacity: shown ? 1 : 0,
        transition: 'opacity 0.15s',
        '& svg': { fontSize: 16, width: 16, height: 16 },
      }}
    >
      {saving ? 'Saving…' : saved ? <><CheckIcon /> Saved</> : null}
    </Box>
  )
}

export const monoSx = { fontFamily: MONO, fontSize: 12.5 }

/** MUI Menu paper styled as the Settings pop-up menus. Pass to Menu's `slotProps.paper.sx`. */
export const menuPaperSx = {
  mt: '4px',
  minWidth: 228,
  p: '6px',
  borderRadius: '12px',
  bgcolor: C.raised,
  backgroundImage: 'none',
  border: `1px solid ${C.raisedBorder}`,
  boxShadow: '0 18px 44px rgba(0, 0, 0, 0.55)',
  '& .MuiList-root': { p: 0 },
  '& .MuiDivider-root': { my: '5px', mx: '4px', borderColor: 'rgb(var(--fs-line) / 0.14)' },
  // The theme's menu hover (darkTheme MuiMenu) is navy on navy against this raised
  // paper, and outranks an item's own sx. Restated here, at the same rank and later,
  // it wins. A mouse-opened menu's focus isn't shown, only keyboard focus.
  '& .MuiMenuItem-root:focus': { bgcolor: 'transparent' },
  '& .MuiMenuItem-root:hover, & .MuiMenuItem-root.Mui-focusVisible': { bgcolor: 'rgb(var(--fs-line) / 0.12)' },
}

/** One item in a Settings menu: an icon, a label, and red when it destroys something. */
export const menuItemSx = (danger) => ({
  gap: '10px',
  minHeight: 36,
  height: 36,
  px: '10px',
  borderRadius: '8px',
  fontSize: 13.5,
  fontWeight: 500,
  color: danger ? C.danger : C.soft,
  '& svg': { width: 16, height: 16, color: danger ? C.danger : 'rgb(var(--fs-pale))' },
})

/** A search field with its magnifier inside, as on the Users and Folder rules pages. */
export function SearchInput({ sx, inputSx, ...rest }) {
  return (
    <Box sx={{ position: 'relative', ...sx }}>
      <Box
        component="svg"
        viewBox="0 0 24 24"
        aria-hidden="true"
        sx={{
          position: 'absolute',
          left: 11,
          top: 11,
          width: 16,
          height: 16,
          color: C.faint,
          fill: 'none',
          stroke: 'currentColor',
          strokeWidth: 1.8,
          strokeLinecap: 'round',
          pointerEvents: 'none',
        }}
      >
        <circle cx="11" cy="11" r="6.5" />
        <path d="m20 20-4-4" />
      </Box>
      <TextInput type="search" sx={{ pl: '34px', ...inputSx }} {...rest} />
    </Box>
  )
}
