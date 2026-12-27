import React from 'react'
import { useNavigate } from 'react-router-dom'
import { Box } from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import {
  IconBtn,
  SButton,
  Segmented,
  SETTINGS_COLORS as C,
  SettingRow,
  SettingsCard,
  SettingsPage,
  SettingsSection,
  SwitchRow,
  TextInput,
} from '../SettingsUI'
import { CopyButton } from '../../quick/quickUi'
import { QUICK_SHARE_ADMIN_PATH, embedCode } from '../../../common/quickShare'
import { useSettingLock } from '../../../common/settingLocks'
import { clean, EMBED_CSS_MAX, pageUrlOf, siteOf } from '../../../common/quickShareSettings'
import { plural, sizeLabel } from '../../../common/trash'
import { QuickShareService } from '../../../services'

// A limit and its unit. 0 turns most of them off, so a field left empty goes back to the
// number it had rather than counting as 0.
function LimitRow({ name, title, description, unit, min = 0, whole = true, value, onChange }) {
  const [text, setText] = React.useState(String(value))
  // Changed from outside the field: a discard, or a reload.
  React.useEffect(() => setText((current) => (current !== '' && Number(current) === value ? current : String(value))), [value])
  const id = `quick-share-${name}`
  return (
    <SettingRow title={title} description={description} htmlFor={id} setting={`quick_share.${name}`}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexShrink: 0 }}>
        <TextInput
          id={id}
          type="number"
          min={min}
          step={whole ? 1 : 'any'}
          inputMode={whole ? 'numeric' : 'decimal'}
          value={text}
          onChange={(e) => {
            setText(e.target.value)
            const number = Number(e.target.value)
            if (e.target.value !== '' && Number.isFinite(number) && number >= min) onChange(whole ? Math.floor(number) : number)
          }}
          onBlur={() => setText(String(value))}
          sx={{ width: 84 }}
        />
        <Box component="span" sx={{ width: { xs: 72, sm: 82 }, fontSize: 13, color: C.muted }}>
          {unit}
        </Box>
      </Box>
    </SettingRow>
  )
}

// A page to link by the upload box. What isn't an address isn't saved.
function PageRow({ name, title, placeholder, value, onChange }) {
  const id = `quick-share-${name}`
  const [text, setText] = React.useState(value)
  // Undo changes it from outside.
  React.useEffect(() => setText((typed) => ((pageUrlOf(typed) || '') === value ? typed : value)), [value])
  const wrong = Boolean(text.trim()) && !pageUrlOf(text)
  return (
    <SettingRow title={title} setting={`quick_share.${name}`} htmlFor={id} stack>
      <Box sx={{ width: { xs: '100%', sm: 340 } }}>
        <TextInput
          id={id}
          type="url"
          value={text}
          error={wrong}
          aria-describedby={wrong ? `${id}-error` : undefined}
          placeholder={placeholder}
          autoCapitalize="none"
          spellCheck={false}
          onChange={(e) => {
            setText(e.target.value)
            const url = pageUrlOf(e.target.value)
            if (url || !e.target.value.trim()) onChange(url || '')
          }}
          onBlur={() => !wrong && setText(pageUrlOf(text) || '')}
          sx={{ width: '100%', boxSizing: 'border-box' }}
        />
        {wrong && (
          <Box id={`${id}-error`} role="alert" sx={{ mt: 1, fontSize: 12.5, color: C.danger }}>
            Enter a page’s full address, such as {placeholder}.
          </Box>
        )}
      </Box>
    </SettingRow>
  )
}

// The sites that may show the upload box, and what to paste into them.
function EmbedSection({ sites, onChange, css, onCss }) {
  const [text, setText] = React.useState('')
  const [error, setError] = React.useState(null)
  const locked = Boolean(useSettingLock('quick_share.embed_sites'))
  const cssLocked = Boolean(useSettingLock('quick_share.embed_css'))
  const add = (e) => {
    e.preventDefault()
    if (!text.trim()) return
    const site = siteOf(text)
    if (!site) {
      setError('Enter a site’s address, such as https://blog.example.com.')
      return
    }
    if (!sites.includes(site)) onChange([...sites, site])
    setText('')
  }
  return (
    <SettingsSection title="On your own sites" description="Put the upload box in a page of your blog or website. The same limits apply there.">
      <SettingsCard>
        <SettingRow
          title="Approved sites"
          description="Only these can show it. Use https://*.example.com for every subdomain."
          setting="quick_share.embed_sites"
          htmlFor="quick-share-site"
          top
          stack
        >
          <Box sx={{ width: { xs: '100%', sm: 340 }, display: 'flex', flexDirection: 'column', gap: 1 }}>
            {sites.map((site) => (
              <Box key={site} sx={{ display: 'flex', alignItems: 'center', gap: 1, pl: '12px', minHeight: 38, borderRadius: '9px', border: `1px solid ${C.rowBorder}`, bgcolor: C.nested }}>
                <Box sx={{ flex: 1, minWidth: 0, fontSize: 13.5, overflowWrap: 'anywhere' }}>{site}</Box>
                {!locked && (
                  <IconBtn aria-label={`Remove ${site}`} title="Remove" onClick={() => onChange(sites.filter((s) => s !== site))}>
                    <CloseIcon />
                  </IconBtn>
                )}
              </Box>
            ))}
            {!locked && (
              <Box component="form" onSubmit={add} sx={{ display: 'flex', gap: 1 }}>
                <TextInput
                  id="quick-share-site"
                  value={text}
                  error={Boolean(error)}
                  placeholder="https://blog.example.com"
                  autoCapitalize="none"
                  spellCheck={false}
                  onChange={(e) => {
                    setText(e.target.value)
                    setError(null)
                  }}
                  sx={{ flex: 1, minWidth: 0 }}
                />
                <SButton type="submit">Add</SButton>
              </Box>
            )}
            {error && (
              <Box role="alert" sx={{ fontSize: 12.5, color: C.danger }}>
                {error}
              </Box>
            )}
          </Box>
        </SettingRow>
        {sites.length > 0 && (
          <SettingRow title="Embed code" description="Paste it into the page’s HTML." top stack>
            <Box sx={{ width: { xs: '100%', sm: 340 }, display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 1 }}>
              <TextInput
                multiline
                mono
                readOnly
                rows={4}
                aria-label="Embed code"
                value={embedCode()}
                onFocus={(e) => e.target.select()}
                sx={{ width: '100%', boxSizing: 'border-box' }}
              />
              <CopyButton url={embedCode()} label="Copy code" what="code" />
            </Box>
          </SettingRow>
        )}
        {(sites.length > 0 || css) && (
          <SettingRow
            title="Custom CSS"
            description="Changes how the box looks on your sites. The Quick Share guide lists the class names."
            setting="quick_share.embed_css"
            htmlFor="quick-share-css"
            top
            stack
          >
            <Box sx={{ width: { xs: '100%', sm: 340 }, display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 1 }}>
              <TextInput
                id="quick-share-css"
                multiline
                mono
                rows={6}
                maxLength={EMBED_CSS_MAX}
                value={css}
                placeholder=".qs-panel { background: #111; }"
                autoCapitalize="none"
                spellCheck={false}
                onChange={(e) => onCss(e.target.value)}
                sx={{ width: '100%', boxSizing: 'border-box' }}
              />
              {css && !cssLocked && <SButton onClick={() => onCss('')}>Reset</SButton>}
            </Box>
          </SettingRow>
        )}
      </SettingsCard>
    </SettingsSection>
  )
}

export default function QuickSharePane({ draft, patch }) {
  const navigate = useNavigate()
  const quick = clean(draft.quick_share)
  const set = (key) => (value) => patch('quick_share', key, value)
  const limit = (name) => ({ name, value: quick[name], onChange: set(name) })
  const [summary, setSummary] = React.useState(null)
  React.useEffect(() => {
    QuickShareService.summary()
      .then((res) => setSummary(res.data))
      .catch(() => {})
  }, [])
  const fromBucket = quick.storage === 's3' && Boolean(summary?.s3_available)

  return (
    <SettingsPage title="Quick Share" description="Quick uploads for people without an account. They stay out of your library and delete themselves.">
      <SettingsCard>
        <SwitchRow
          id="quick-share-enabled"
          setting="quick_share.enabled"
          title="Quick Share"
          description="Anyone who can open this server can upload a video or image and get a link to share, without an account."
          checked={quick.enabled}
          onChange={set('enabled')}
        />
        {quick.enabled && (
          <SwitchRow
            id="quick-share-only"
            setting="quick_share.only"
            nested
            title="Visitors only see Quick Share"
            description="Signed-out visitors get just the upload page. Browsing your library needs an account; links you’ve shared still open."
            checked={quick.only}
            onChange={set('only')}
          />
        )}
        {quick.enabled && quick.only && (
          <SwitchRow
            id="quick-share-show-login"
            setting="quick_share.show_login"
            nested
            title="Show the login button"
            description="On the upload page. Without it, sign in by adding /login to this server’s address."
            checked={quick.show_login}
            onChange={set('show_login')}
          />
        )}
      </SettingsCard>
      {quick.enabled && (
        <>
          <SettingsSection title="Each upload">
            <SettingsCard>
              <SettingRow title="Accept" description="What people can upload." setting="quick_share.accept" stack>
                <Segmented
                  label="Accept"
                  fullWidth="xs"
                  value={quick.accept}
                  onChange={set('accept')}
                  options={[
                    { value: 'both', label: 'Videos and images' },
                    { value: 'videos', label: 'Videos' },
                    { value: 'images', label: 'Images' },
                  ]}
                />
              </SettingRow>
              <LimitRow {...limit('max_size_mb')} title="Largest file" min={1} unit="MB" />
              {quick.accept !== 'images' && <LimitRow {...limit('max_minutes')} title="Longest video" description={quick.max_minutes === 0 ? 'No limit: a video can be any length.' : 'Set it to 0 for no limit.'} unit="minutes" />}
              <LimitRow {...limit('expire_days')} title="Delete after" description="Counted from the upload. 0 keeps them until someone deletes them." unit="days" />
              {summary?.s3_available && (
                <SettingRow
                  title="Keep files in"
                  description={
                    fromBucket
                      ? 'Each upload moves to the S3 bucket about a minute after it’s ready, and viewers get it from there.'
                      : 'On this server, which also sends them to viewers.'
                  }
                  setting="quick_share.storage"
                  stack
                >
                  <Segmented
                    label="Keep files in"
                    fullWidth="xs"
                    value={quick.storage}
                    onChange={set('storage')}
                    options={[
                      { value: 'local', label: 'This server' },
                      { value: 's3', label: 'S3 bucket' },
                    ]}
                  />
                </SettingRow>
              )}
            </SettingsCard>
          </SettingsSection>
          <SettingsSection title="Terms" description="With either of these, the upload box says that uploading means agreeing to it.">
            <SettingsCard>
              <PageRow name="terms_url" title="Terms" placeholder="https://example.com/terms" value={quick.terms_url} onChange={set('terms_url')} />
              <PageRow name="privacy_url" title="Privacy Policy" placeholder="https://example.com/privacy" value={quick.privacy_url} onChange={set('privacy_url')} />
            </SettingsCard>
          </SettingsSection>
          <SettingsSection
            title="Limits"
            description={`0 turns a limit off.${fromBucket ? ' From the S3 bucket, bandwidth is an estimate: each time a file is opened counts as all of it.' : ''}`}
          >
            <SettingsCard>
              <LimitRow
                {...limit('uploads_per_hour')}
                title="Uploads per person"
                description={`Counted by IP address.${summary?.address ? ` This server sees yours as ${summary.address}.` : ''}`}
                unit="an hour"
              />
              <LimitRow {...limit('storage_gb')} title="Storage for quick shares" description="New uploads stop when it’s full." unit="GB" whole={false} />
              <LimitRow
                {...limit('daily_gb')}
                title="Bandwidth for one upload"
                description="A video that goes viral pauses at about this much, and plays again the next day."
                unit="GB a day"
                whole={false}
              />
              <LimitRow
                {...limit('monthly_gb')}
                title="Bandwidth in total"
                description="All quick shares pause at about this much until the next month."
                unit="GB a month"
                whole={false}
              />
            </SettingsCard>
          </SettingsSection>
        </>
      )}
      {quick.enabled && (
        <EmbedSection sites={quick.embed_sites} onChange={set('embed_sites')} css={quick.embed_css} onCss={set('embed_css')} />
      )}
      {(quick.enabled || summary?.count > 0) && (
        <SettingsSection title="Uploads">
          <SettingsCard>
            <SettingRow
              title={!summary ? 'Uploads' : summary.count ? `${plural(summary.count, 'upload')}, ${sizeLabel(summary.used_bytes)}` : 'No uploads yet'}
              description={quick.enabled ? 'See, delete and block. Only administrators can.' : 'Turning Quick Share off stops new uploads. These links work until they’re deleted.'}
              stack
            >
              <SButton onClick={() => navigate(QUICK_SHARE_ADMIN_PATH)}>Manage uploads</SButton>
            </SettingRow>
          </SettingsCard>
        </SettingsSection>
      )}
    </SettingsPage>
  )
}
