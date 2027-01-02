import React from 'react'
import Box from '@mui/material/Box'
import Dialog from '@mui/material/Dialog'
import useMediaQuery from '@mui/material/useMediaQuery'

import logo from '../../assets/logo.png'
import flame from '../../assets/hearth.svg'
import { AuthService, ConfigService, HearthService, ImageService, UserService, VideoService } from '../../services'
import Api from '../../services/Api'
import { getSetting, setSetting } from '../../common/utils'
import { HEARTH_COMPOSE, HEARTH_DOCS, HEARTH_RESTART, hearthDownloads } from '../../common/hearth'
import { ACCOUNTS, ADMINS, EVERYONE, websiteOf, withWebsite } from '../../common/website'
import { loadUiConfig } from '../../common/uiConfig'
import { ADMIN_CONFIG_SAVED, saveSetupState, wizardSteps } from '../../common/setupWizard'
import { lockNote } from '../../common/settingLocks'
import { addressBehind, tooManyProxies } from '../../common/visitorAddress'
import PipeWizard, { PIPE_WIZARD_HEADROOM } from './PipeWizard'
import { PASSWORD_MIN_LENGTH } from '../../common/constants'

/*
 * The first-time setup wizard. Its look follows the "First-time setup wizard" design
 * canvas one to one: sizes, colours and copy come from there, so change them there
 * first. Every step saves through the endpoints the Settings page uses, so the
 * wizard adds no settings of its own.
 */

const FONT = "Inter, 'IBM Plex Sans', system-ui, sans-serif"
const MONO = 'Consolas, Menlo, monospace'
// The same check Settings makes before it saves a Discord link.
const DISCORD_WEBHOOK = /^https:\/\/discord\.com\/api\/webhooks\/\d{17,20}\/[\w-]{60,}$/
const DISCORD_LINK_HINT = "That doesn't look like a webhook link. It starts with https://discord.com/api/webhooks/"
const NUMBER_WORDS = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven']

// ── Shared styles ──────────────────────────────────────────────────────────────

const eyebrowStyle = {
  margin: '0 0 8px',
  fontSize: 12,
  fontWeight: 600,
  letterSpacing: '0.08em',
  textTransform: 'uppercase',
  color: 'rgb(var(--fs-link))',
}
// Tall enough for the Sharing step, the longest, to show without scrolling.
const DIALOG_HEIGHT = 620
const headingStyle = { margin: '0 0 8px', fontSize: 24, fontWeight: 800, lineHeight: 1.25 }
const leadStyle = (marginBottom) => ({
  margin: `0 0 ${marginBottom}px`,
  fontSize: 14,
  lineHeight: 1.55,
  color: 'rgb(var(--fs-muted))',
  maxWidth: 440,
})
const labelStyle = {
  fontSize: 12,
  fontWeight: 600,
  letterSpacing: '0.08em',
  textTransform: 'uppercase',
  color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))',
}
const fieldStyle = { display: 'flex', flexDirection: 'column', gap: '6px' }
const inputSx = {
  height: 42,
  boxSizing: 'border-box',
  padding: '0 12px',
  background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.149)',
  borderRadius: '8px',
  color: 'rgb(var(--fs-text))',
  font: 'inherit',
  fontSize: 14,
  outlineColor: 'rgb(var(--fs-accent))',
  '&::placeholder': { color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))', opacity: 1 },
  '&:disabled': { opacity: 0.6 },
}
const rowCardStyle = {
  display: 'flex',
  alignItems: 'center',
  gap: '12px',
  padding: '14px',
  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)',
  borderRadius: '10px',
  background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.02)',
}
const iconTileStyle = (size, radius, background) => ({
  width: size,
  height: size,
  flexShrink: 0,
  borderRadius: radius,
  background,
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
})
const bulletStyle = { display: 'flex', alignItems: 'center', gap: '12px', fontSize: 14, color: 'rgb(var(--fs-bright))' }
const errorStyle = { margin: '8px 0 0', fontSize: 13, lineHeight: 1.45, color: 'var(--fs-bad, #FF8A8A)' }

// ── Small parts ────────────────────────────────────────────────────────────────

const BUTTON_VARIANTS = {
  primary: {
    padding: '0 18px',
    border: 0,
    background: 'rgb(var(--fs-button))',
    color: '#FFFFFF',
    fontWeight: 700,
    '&:hover:not(:disabled)': { background: 'rgb(var(--fs-accent-deep))' },
  },
  outline: {
    padding: '0 16px',
    border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.149)',
    background: 'transparent',
    color: 'rgb(var(--fs-text))',
    fontWeight: 600,
    '&:hover:not(:disabled)': { background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)', borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.251)' },
  },
  ghost: {
    padding: '0 12px',
    border: 0,
    background: 'transparent',
    color: 'rgb(var(--fs-muted))',
    fontWeight: 600,
    '&:hover:not(:disabled)': { background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)', color: 'rgb(var(--fs-text))' },
  },
  link: {
    padding: '0 10px',
    border: 0,
    background: 'transparent',
    color: 'rgb(var(--fs-link))',
    fontWeight: 600,
    '&:hover:not(:disabled)': { color: 'rgb(var(--fs-pale))', background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)' },
  },
}

const Btn = ({ variant = 'outline', height = 40, fontSize = 14, sx, children, ...props }) => (
  <Box
    component={props.href ? 'a' : 'button'}
    type={props.href ? undefined : 'button'}
    sx={{
      height,
      boxSizing: 'border-box',
      borderRadius: '8px',
      font: 'inherit',
      fontSize,
      whiteSpace: 'nowrap',
      cursor: 'pointer',
      display: 'inline-flex',
      alignItems: 'center',
      justifyContent: 'center',
      gap: '6px',
      textDecoration: 'none',
      transition: 'background-color 0.15s, color 0.15s, border-color 0.15s',
      '&:focus-visible': { outline: '2px solid rgb(var(--fs-accent))', outlineOffset: '2px' },
      '&:disabled': { cursor: 'default', opacity: 0.6 },
      ...BUTTON_VARIANTS[variant],
      ...sx,
    }}
    {...props}
  >
    {children}
  </Box>
)

const Icon = ({ size = 18, stroke = 'rgb(var(--fs-muted))', width = 1.8, children }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 24 24"
    fill="none"
    stroke={stroke}
    strokeWidth={width}
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    {children}
  </svg>
)

const Check = ({ size, stroke = 'rgb(var(--fs-panel))', width = 3 }) => (
  <Icon size={size} stroke={stroke} width={width}>
    <path d="M5 12.5l4.5 4.5L19 7.5" />
  </Icon>
)

const ExternalIcon = () => (
  <Icon size={13} stroke="currentColor" width={2}>
    <path d="M14 5h5v5M19 5l-8 8M18 14v4a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h4" />
  </Icon>
)

const OnBadge = ({ children, height = 28 }) => (
  <span
    style={{
      display: 'inline-flex',
      alignItems: 'center',
      gap: '6px',
      height,
      padding: '0 10px',
      borderRadius: '999px',
      background: 'rgb(var(--fs-text))',
      color: 'rgb(var(--fs-panel))',
      fontSize: 12,
      fontWeight: 700,
      whiteSpace: 'nowrap',
    }}
  >
    <Check size={12} stroke="currentColor" width={3.2} />
    {children}
  </span>
)

const Bullet = ({ icon, children }) => (
  <li style={bulletStyle}>
    <span aria-hidden="true" style={iconTileStyle(32, '8px', 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)')}>
      <Icon>{icon}</Icon>
    </span>
    {children}
  </li>
)

const FieldError = ({ children }) =>
  children ? (
    <p role="alert" style={errorStyle}>
      {children}
    </p>
  ) : null

// An error whose message is written for the person using the wizard.
const friendlyError = (message) => Object.assign(new Error(message), { friendly: true })

// The server's own words only when they are a short, plain answer to a bad request.
// A crash comes back as an HTML page or a Python error, which nobody should read.
const errorMessage = (err, fallback) => {
  const status = err?.response?.status
  if (!status || status >= 500) return fallback
  const data = err.response.data
  const text = (typeof data === 'string' ? data : data?.error || '').trim()
  return text && text.length <= 200 && !text.includes('<') ? text : fallback
}

// ── The wizard ─────────────────────────────────────────────────────────────────

const resumePosition = (state, steps) => {
  const keys = steps.map((s) => s.key)
  if (!state) return 'welcome'
  if (state.status === 'pending') return keys.includes(state.step) || state.step === 'finish' ? state.step : 'welcome'
  if (state.step === 'finish') return 'finish'
  return keys.includes(state.step) ? state.step : keys[0]
}

export default function SetupWizardDialog({ open, initialState, onClose, onUploadFiles, onFinish }) {
  const fullSize = useMediaQuery('(min-width:808px)')
  // The pipe-smoking wizard on the top edge needs the dialog's full width below him
  // and his own height free above it.
  const showWizard = useMediaQuery(`(min-width:808px) and (min-height:${DIALOG_HEIGHT + 48 + PIPE_WIZARD_HEADROOM}px)`)
  const [steps] = React.useState(() => wizardSteps(initialState))
  const keys = steps.map((s) => s.key)
  const [pos, setPos] = React.useState(() => resumePosition(initialState, steps))
  const [done, setDone] = React.useState(() => initialState?.done || [])
  const [skipped, setSkipped] = React.useState(() => initialState?.skipped || [])

  // Your account
  const [defaultPassword, setDefaultPassword] = React.useState(Boolean(initialState?.default_password))
  const [mfaOn, setMfaOn] = React.useState(Boolean(initialState?.mfa_enabled))
  const [mfaView, setMfaView] = React.useState(false)
  const [mfaSetup, setMfaSetup] = React.useState(null)
  const [password, setPassword] = React.useState('')
  const [passwordAgain, setPasswordAgain] = React.useState('')
  const [otp, setOtp] = React.useState('')

  // Visitor addresses: what the server sees of this browser, and the number as typed
  const [seen, setSeen] = React.useState(null)
  const [proxies, setProxies] = React.useState('')

  // Sharing, game artwork, Discord
  const [privacy, setPrivacy] = React.useState('link')
  const [publicUpload, setPublicUpload] = React.useState(false)
  const [uploadsPublic, setUploadsPublic] = React.useState(false)
  const [commentsOn, setCommentsOn] = React.useState(false)
  const [guestComments, setGuestComments] = React.useState(false)
  const [domain, setDomain] = React.useState('')
  const [steamGridKey, setSteamGridKey] = React.useState('')
  const [discordUrl, setDiscordUrl] = React.useState('')
  const [helpOpen, setHelpOpen] = React.useState(true)
  const [discordTest, setDiscordTest] = React.useState(null)

  // Who can use the website as saved, and what the others see ({ access, front })
  const [website, setWebsite] = React.useState({ access: EVERYONE, front: 'login' })

  // Hearth: whether it is on, as chosen here and as saved, whether the website is for
  // administrators only, as chosen here, and whether voice and Quick Share are on
  const [hearthOn, setHearthOn] = React.useState(false)
  const [hearthSaved, setHearthSaved] = React.useState(false)
  const [hearthOnly, setHearthOnly] = React.useState(false)
  const [hearthVoice, setHearthVoice] = React.useState(true)
  const [quickShare, setQuickShare] = React.useState(false)
  // Whether voice goes directly between people's PCs, which takes no ports
  const [hearthDirect, setHearthDirect] = React.useState(false)
  const checkHearth = open && initialState?.hearth === 'on'
  React.useEffect(() => {
    if (!checkHearth) return
    HearthService.checkVoice()
      .then((r) => setHearthDirect(r.data.routes?.voice === 'direct'))
      .catch(() => {})
  }, [checkHearth])

  // Add your media (the step's key is still 'clips', as saved progress names it)
  const [scan, setScan] = React.useState('idle')
  const fileInputRef = React.useRef(null)

  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState(null)
  const [configLoaded, setConfigLoaded] = React.useState(false)
  // Settings the server locks (see common/settingLocks.js): shown, but not editable.
  const [locks, setLocks] = React.useState({})

  // Fill the fields with what is saved now, so the wizard never quietly undoes a
  // choice made in Settings.
  React.useEffect(() => {
    ConfigService.getAdminConfig()
      .then((res) => {
        const config = res.data || {}
        const saved = websiteOf(config, initialState?.hearth)
        setWebsite(saved)
        setPrivacy(saved.access === EVERYONE ? 'link' : 'login')
        setHearthOnly(saved.access === ADMINS)
        setQuickShare(config.quick_share?.enabled === true)
        setPublicUpload(Boolean(config.app_config?.allow_public_upload))
        setUploadsPublic(config.app_config?.video_defaults?.private === false)
        setCommentsOn(config.community?.comments !== false)
        setGuestComments(config.community?.guests_can_comment === true)
        setDomain(config.ui_config?.shareable_link_domain || '')
        setSteamGridKey(config.integrations?.steamgriddb_api_key || '')
        setDiscordUrl(config.integrations?.discord_webhook_url || '')
        setHearthOn(config.hearth?.enabled === true)
        setHearthSaved(config.hearth?.enabled === true)
        setHearthVoice(config.hearth?.voice !== false)
        setLocks(config.locked || {})
        setConfigLoaded(true)
      })
      .catch((err) => console.error(err))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  React.useEffect(() => {
    if (pos !== 'proxies' || seen) return
    ConfigService.getClientAddress()
      .then((res) => {
        setProxies(String(res.data.trusted_proxies))
        setSeen(res.data)
      })
      .catch((err) => {
        console.error(err)
        setError("Couldn't check your address. Skip this for now and set it later in Settings.")
      })
  }, [pos, seen])
  const proxyCount = /^\d+$/.test(proxies) ? Number(proxies) : null

  const index = keys.indexOf(pos)
  const doneCount = keys.filter((k) => done.includes(k)).length
  const total = keys.length

  const persist = (nextPos, nextDone = done, nextSkipped = skipped) => {
    saveSetupState({
      status: nextPos === 'finish' ? 'complete' : 'in_progress',
      step: nextPos === 'welcome' ? keys[0] : nextPos,
      done: nextDone,
      skipped: nextSkipped,
    })
  }

  const go = (nextPos, nextDone = done, nextSkipped = skipped) => {
    setError(null)
    setMfaView(false)
    setPos(nextPos)
    setDone(nextDone)
    setSkipped(nextSkipped)
    persist(nextPos, nextDone, nextSkipped)
  }

  const following = () => (index + 1 < keys.length ? keys[index + 1] : 'finish')

  const completeStep = () => {
    const nextDone = done.includes(pos) ? done : [...done, pos]
    go(
      following(),
      nextDone,
      skipped.filter((k) => k !== pos),
    )
  }

  const skipStep = () => {
    go(
      following(),
      done.filter((k) => k !== pos),
      skipped.includes(pos) ? skipped : [...skipped, pos],
    )
  }

  const back = () => {
    if (pos === 'account' && mfaView) {
      setError(null)
      setMfaView(false)
      return
    }
    go(index > 0 ? keys[index - 1] : 'welcome')
  }

  const close = () => {
    persist(pos)
    onClose()
  }

  const run = async (action) => {
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (err) {
      setError(err?.friendly ? err.message : errorMessage(err, 'Something went wrong. Please try again.'))
    } finally {
      setBusy(false)
    }
  }

  // Load the saved config, change it and save it whole, the way Settings does, then
  // refresh the copy of the public config the rest of the app reads.
  const saveConfig = async (change) => {
    const res = await ConfigService.getAdminConfig()
    const config = res.data
    delete config.transcoding_status
    change(config)
    await ConfigService.updateConfig(config)
    window.dispatchEvent(new Event(ADMIN_CONFIG_SAVED))
    setSetting('ui_config', { ...getSetting('ui_config'), ...config.ui_config })
    window.dispatchEvent(new Event('ui_config_updated'))
    loadUiConfig({ refresh: true })
      .then(() => window.dispatchEvent(new Event('ui_config_updated')))
      .catch((err) => console.error(err))
  }

  const openMfa = () =>
    run(async () => {
      try {
        const res = await AuthService.setupMfa()
        setMfaSetup(res.data)
        setOtp('')
        setMfaView(true)
      } catch (err) {
        if (err?.response?.status === 400 && /already enabled/i.test(errorMessage(err, ''))) {
          setMfaOn(true)
          return
        }
        throw err
      }
    })

  const accountView = mfaView ? 'mfa' : defaultPassword ? 'password' : 'intro'

  const primary = () => {
    if (pos === 'account') {
      if (accountView === 'password') {
        if (password.length < PASSWORD_MIN_LENGTH) return setError(`Use at least ${PASSWORD_MIN_LENGTH} characters.`)
        if (password !== passwordAgain) return setError("The two passwords don't match.")
        if (password === 'admin') return setError('Pick something other than the default password.')
        return run(async () => {
          await UserService.changePassword('admin', password)
          setDefaultPassword(false)
          setPassword('')
          setPasswordAgain('')
          completeStep()
        })
      }
      if (accountView === 'mfa') {
        const code = otp.replace(/\s+/g, '')
        if (!/^\d{6}$/.test(code)) return setError('Type the 6-digit code from your authenticator app.')
        return run(async () => {
          try {
            await AuthService.confirmMfa(code)
          } catch (err) {
            if (err?.response?.status === 400) {
              throw friendlyError("That code didn't match. Type the newest code from your app; they change every 30 seconds.")
            }
            throw err
          }
          setMfaOn(true)
          setMfaView(false)
          // Still on the default password: back to the fields for it, with two-factor shown as on.
          if (!defaultPassword) completeStep()
        })
      }
      return mfaOn ? completeStep() : openMfa()
    }
    if (pos === 'sharing') {
      return run(async () => {
        await saveConfig((config) => {
          // With the website for administrators only, neither was asked.
          const now = websiteOf(config, initialState?.hearth)
          if (now.access !== ADMINS) {
            const chosen = { access: privacy === 'login' ? ACCOUNTS : EVERYONE, front: now.front }
            Object.assign(config, withWebsite(config, chosen))
            config.app_config.allow_public_upload = publicUpload
            setWebsite(chosen)
          }
          config.app_config = {
            ...config.app_config,
            // One choice for videos and images, as in Settings → General.
            video_defaults: { ...config.app_config?.video_defaults, private: !uploadsPublic },
            image_defaults: { ...config.app_config?.image_defaults, private: !uploadsPublic },
          }
          // Not offered while comments are off, so not changed either.
          if (commentsOn) config.community = { ...config.community, guests_can_comment: guestComments }
          config.ui_config = { ...config.ui_config, shareable_link_domain: domain.trim().replace(/\/+$/, '') }
        })
        completeStep()
      })
    }
    if (pos === 'proxies') {
      if (proxyCount === null) return setError('Type a whole number, 0 or more.')
      return run(async () => {
        await saveConfig((config) => {
          config.app_config = { ...config.app_config, trusted_proxies: proxyCount }
        })
        completeStep()
      })
    }
    if (pos === 'artwork') {
      if (locks['integrations.steamgriddb_api_key']) return completeStep()
      const key = steamGridKey.trim()
      if (!key && !getSetting('ui_config')?.steamgriddb_configured) {
        return setError('Paste your SteamGridDB key, or skip this step for now.')
      }
      return run(async () => {
        if (key) {
          await saveConfig((config) => {
            config.integrations = { ...config.integrations, steamgriddb_api_key: key }
          })
        }
        completeStep()
      })
    }
    if (pos === 'discord') {
      const url = discordUrl.trim()
      if (!url) return setError('Paste your Discord webhook link, or skip this step for now.')
      if (!DISCORD_WEBHOOK.test(url)) return setError(DISCORD_LINK_HINT)
      return run(async () => {
        await saveConfig((config) => {
          config.integrations = { ...config.integrations, discord_webhook_url: url }
        })
        completeStep()
      })
    }
    if (pos === 'hearth') {
      const samePeople = hearthOnly === (website.access === ADMINS)
      if (samePeople && hearthOn === hearthSaved) return completeStep()
      return run(async () => {
        const chosen = hearthOnly
          ? { access: ADMINS, front: 'hearth' }
          : // Back to what the Sharing step says.
            { access: privacy === 'login' ? ACCOUNTS : EVERYONE, front: 'login' }
        await saveConfig((config) => {
          config.hearth = { ...config.hearth, enabled: hearthOn }
          if (!samePeople) Object.assign(config, withWebsite(config, chosen))
        })
        setHearthSaved(hearthOn)
        if (!samePeople) setWebsite(chosen)
        completeStep()
      })
    }
    if (pos === 'clips') return completeStep()
    return undefined
  }

  const sendDiscordTest = async () => {
    const url = discordUrl.trim()
    if (!url) {
      setDiscordTest({ ok: false, message: 'Paste your webhook link first.' })
      return
    }
    if (!DISCORD_WEBHOOK.test(url)) {
      setDiscordTest({ ok: false, message: DISCORD_LINK_HINT })
      return
    }
    setDiscordTest({ ok: true, message: 'Sending…' })
    try {
      await Api().post('/api/test-discord-webhook', { webhook_url: url, video_url: 'https://fireshare.test.worked' })
      setDiscordTest({ ok: true, message: 'Sent. Check your Discord channel for the test message.' })
    } catch (err) {
      // The server's answer here is a raw Python error, so it stays out of sight.
      console.error(err)
      setDiscordTest({ ok: false, message: "Couldn't send the test. Check the link and try again." })
    }
  }

  const startScan = async () => {
    setScan('starting')
    try {
      await Promise.all([VideoService.scan(), ImageService.scan()])
      setScan('started')
    } catch (err) {
      setScan('idle')
      setError(errorMessage(err, "Couldn't start the scan. Please try again."))
    }
  }

  const primaryLabel =
    pos === 'clips'
      ? 'Finish'
      : pos === 'account' && accountView === 'mfa'
        ? 'Turn on and continue'
        : pos === 'account' && accountView === 'intro'
          ? mfaOn
            ? 'Continue'
            : 'Set up two-factor'
          : pos === 'hearth'
            ? 'Continue'
            : 'Save and continue'

  const stepNumber = index + 1
  const eyebrow = (suffix) => (
    <p style={eyebrowStyle}>
      Step {stepNumber} of {total}
      {suffix}
    </p>
  )

  // ── Steps ──

  const welcome = (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px', paddingTop: 8 }}>
      <img src={logo} alt="" style={{ width: 56, height: 56, objectFit: 'contain' }} />
      <div>
        <h2 style={{ margin: '0 0 8px', fontSize: 28, fontWeight: 800, lineHeight: 1.2 }}>Welcome to Fireshare</h2>
        <p style={{ margin: 0, fontSize: 15, lineHeight: 1.55, color: 'rgb(var(--fs-muted))', maxWidth: 430 }}>
          Let's get your media library ready to share. {NUMBER_WORDS[total] || total} quick steps, and you can skip
          any of them.
        </p>
      </div>
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: '14px' }}>
        <Bullet
          icon={
            <>
              <circle cx="12" cy="12" r="8.5" />
              <path d="M12 7.5V12l3 2" />
            </>
          }
        >
          Takes about 3 minutes
        </Bullet>
        <Bullet icon={<path d="M5 6l7 6-7 6zM13 6l7 6-7 6z" />}>Skip anything you don't need yet</Bullet>
        <Bullet
          icon={
            <>
              <rect x="3.5" y="4.5" width="17" height="15" rx="2" />
              <path d="M9 4.5v15" />
            </>
          }
        >
          Close it any time and pick up from the sidebar
        </Bullet>
      </ul>
    </div>
  )

  const twoFactorRow = (
    <div style={{ ...rowCardStyle, marginTop: 20 }}>
      <span aria-hidden="true" style={iconTileStyle(40, '10px', 'rgb(var(--fs-accent) / 0.122)')}>
        <Icon size={20} stroke="rgb(var(--fs-link))">
          <path d="M12 3.5l7 3v5c0 4.3-2.9 7.9-7 9-4.1-1.1-7-4.7-7-9v-5z" />
          <path d="M9 12l2 2 4-4" />
        </Icon>
      </span>
      <span style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: '2px' }}>
        <span style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <span style={{ fontSize: 14, fontWeight: 700 }}>Two-factor sign-in</span>
          <span
            style={{
              padding: '2px 8px',
              borderRadius: '999px',
              background: 'rgb(var(--fs-accent) / 0.149)',
              color: 'rgb(var(--fs-pale))',
              fontSize: 11,
              fontWeight: 700,
            }}
          >
            Recommended
          </span>
        </span>
        <span style={{ fontSize: 13, lineHeight: 1.4, color: 'rgb(var(--fs-muted))' }}>
          Also ask for a 6-digit code from an app like Google Authenticator or Authy.
        </span>
      </span>
      {mfaOn ? (
        <OnBadge>On</OnBadge>
      ) : (
        <Btn height={36} fontSize={13} sx={{ padding: '0 14px' }} onClick={openMfa} disabled={busy}>
          Set up
        </Btn>
      )}
    </div>
  )

  const accountPassword = (
    <div>
      {eyebrow()}
      <h2 style={headingStyle}>Secure your account</h2>
      <p style={leadStyle(24)}>
        You're still using the default admin password. Pick a new one so only you can change Fireshare's settings.
      </p>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px', maxWidth: 380 }}>
        <div style={fieldStyle}>
          <label htmlFor="wiz-pw" style={labelStyle}>
            New password
          </label>
          <Box
            component="input"
            id="wiz-pw"
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            sx={inputSx}
          />
        </div>
        <div style={fieldStyle}>
          <label htmlFor="wiz-pw2" style={labelStyle}>
            Type it again
          </label>
          <Box
            component="input"
            id="wiz-pw2"
            type="password"
            autoComplete="new-password"
            value={passwordAgain}
            onChange={(e) => setPasswordAgain(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && primary()}
            sx={inputSx}
          />
        </div>
      </div>
      <FieldError>{error}</FieldError>
      {twoFactorRow}
    </div>
  )

  const accountIntro = (
    <div>
      {eyebrow()}
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap', margin: '0 0 8px' }}>
        <h2 style={{ ...headingStyle, margin: 0 }}>Protect your account</h2>
        {mfaOn && <OnBadge height={26}>Two-factor on</OnBadge>}
      </div>
      <p style={leadStyle(24)}>
        Your password is set. Add a 6-digit code from your phone so a stolen password alone can't get in.
      </p>
      <p style={{ ...labelStyle, margin: '0 0 12px' }}>How two-factor works</p>
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: '14px' }}>
        <Bullet
          icon={
            <>
              <rect x="7" y="3" width="10" height="18" rx="2" />
              <path d="M11 17.5h2" />
            </>
          }
        >
          Install an app like Google Authenticator or Authy
        </Bullet>
        <Bullet
          icon={
            <>
              <path d="M4 9V5a1 1 0 0 1 1-1h4M15 4h4a1 1 0 0 1 1 1v4M20 15v4a1 1 0 0 1-1 1h-4M9 20H5a1 1 0 0 1-1-1v-4" />
              <path d="M9 9h2v2H9zM13 13h2v2h-2z" />
            </>
          }
        >
          Scan the code Fireshare shows you
        </Bullet>
        <Bullet
          icon={
            <>
              <rect x="5" y="10.5" width="14" height="10" rx="2" />
              <path d="M8 10.5V7.5a4 4 0 0 1 8 0v3" />
            </>
          }
        >
          Each sign-in, type the 6-digit code from the app
        </Bullet>
      </ul>
      <FieldError>{error}</FieldError>
    </div>
  )

  const accountMfa = (
    <div>
      {eyebrow()}
      <h2 style={headingStyle}>Set up multi-factor sign-in</h2>
      <p style={leadStyle(20)}>
        In an authenticator app like Google Authenticator or Authy, add an account and scan this code.
      </p>
      <div style={{ display: 'flex', gap: '24px', alignItems: 'flex-start' }}>
        <div
          style={{
            width: 144,
            height: 144,
            flexShrink: 0,
            boxSizing: 'border-box',
            padding: 10,
            borderRadius: '8px',
            background: '#FFFFFF',
          }}
        >
          {mfaSetup?.qr && (
            <img
              src={mfaSetup.qr}
              alt="QR code for your authenticator app"
              width={124}
              height={124}
              style={{ display: 'block', imageRendering: 'pixelated' }}
            />
          )}
        </div>
        <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: '6px' }}>
          <label htmlFor="wiz-otp" style={labelStyle}>
            Then type the 6-digit code
          </label>
          <Box
            component="input"
            id="wiz-otp"
            type="text"
            inputMode="numeric"
            autoComplete="one-time-code"
            placeholder="123 456"
            value={otp}
            onChange={(e) => setOtp(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && primary()}
            sx={{ ...inputSx, fontFamily: MONO, fontSize: 18, letterSpacing: '0.2em' }}
          />
          <span style={{ marginTop: 10, fontSize: 12, lineHeight: 1.45, color: 'rgb(var(--fs-muted))' }}>
            Can't scan it? Type this key into the app instead:
          </span>
          <span style={{ fontFamily: MONO, fontSize: 13, color: 'rgb(var(--fs-text))', overflowWrap: 'anywhere' }}>
            {(mfaSetup?.secret || '').match(/.{1,4}/g)?.join(' ')}
          </span>
        </div>
      </div>
      <FieldError>{error}</FieldError>
    </div>
  )

  // Under a field the server locks: why it can't be changed here.
  const lockLine = (key) =>
    locks[key] ? (
      <span style={{ display: 'block', fontSize: 12, lineHeight: 1.45, color: 'rgb(var(--fs-faint))' }}>
        {lockNote(locks[key])}
      </span>
    ) : null

  // One of two cards to pick from.
  const choice = ({ name, selected, disabled, onChoose, title, description }) => (
    <label
      style={{
        display: 'flex',
        flexDirection: 'column',
        gap: '6px',
        padding: 14,
        border: `1px solid ${selected ? 'rgb(var(--fs-accent))' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.149)'}`,
        borderRadius: '10px',
        background: selected ? 'rgb(var(--fs-accent) / 0.078)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.02)',
        cursor: disabled ? 'default' : 'pointer',
        opacity: disabled && !selected ? 0.6 : 1,
      }}
    >
      <span style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: 14, fontWeight: 700 }}>
        <input
          type="radio"
          name={name}
          checked={selected}
          disabled={disabled}
          onChange={onChoose}
          // Light, as in the mock: the app's dark color-scheme would grey the circle.
          style={{ margin: 0, width: 16, height: 16, accentColor: 'rgb(var(--fs-accent))', colorScheme: 'light' }}
        />
        {title}
      </span>
      <span style={{ fontSize: 13, lineHeight: 1.45, color: 'rgb(var(--fs-muted))' }}>{description}</span>
    </label>
  )
  const legendStyle = { position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)' }
  const choicesStyle = { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '12px' }

  const privacyOption = (value, title, description) =>
    choice({
      name: 'wiz-privacy',
      selected: privacy === value,
      disabled: Boolean(locks['app_config.website_access']),
      onChoose: () => setPrivacy(value),
      title,
      description,
    })

  const switchRow = ({ id, title, description, lock, checked, onChange, first }) => (
    <div
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: '16px',
        padding: '2px 6px 2px 14px',
        borderTop: first ? 0 : '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
      }}
    >
      <span style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
        <span id={`${id}-label`} style={{ fontSize: 14, fontWeight: 600 }}>
          {title}
        </span>
        <span style={{ fontSize: 13, color: 'rgb(var(--fs-muted))' }}>{description}</span>
        {lockLine(lock)}
      </span>
      <Box
        component="button"
        type="button"
        role="switch"
        aria-checked={checked ? 'true' : 'false'}
        aria-labelledby={`${id}-label`}
        disabled={Boolean(locks[lock])}
        onClick={() => onChange(!checked)}
        sx={{
          width: 52,
          height: 44,
          flexShrink: 0,
          padding: 0,
          border: 0,
          background: 'transparent',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          cursor: 'pointer',
          borderRadius: '8px',
          '&:focus-visible': { outline: '2px solid rgb(var(--fs-accent))' },
          '&:disabled': { cursor: 'default', opacity: 0.6 },
        }}
      >
        <span
          style={{
            width: 40,
            height: 22,
            boxSizing: 'border-box',
            padding: 2,
            borderRadius: 11,
            background: checked ? 'rgb(var(--fs-accent))' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
            display: 'flex',
            transition: 'background-color 0.15s',
          }}
        >
          <span
            style={{
              width: 18,
              height: 18,
              borderRadius: '50%',
              background: '#FFFFFF',
              transform: checked ? 'translateX(18px)' : 'translateX(0)',
              transition: 'transform 0.15s',
            }}
          />
        </span>
      </Box>
    </div>
  )

  const sharing = (
    <div>
      {eyebrow()}
      <h2 style={headingStyle}>Who can see your media?</h2>
      <p style={leadStyle(20)}>Pick what people see when they open your Fireshare.</p>
      {website.access === ADMINS ? (
        <p style={{ ...leadStyle(16), color: 'rgb(var(--fs-bright))' }}>
          Only administrators can use the website.{' '}
          {keys.includes('hearth') ? 'Change that in the Hearth step.' : 'Change that in Settings → Access.'}
        </p>
      ) : (
        <fieldset style={{ border: 0, margin: '0 0 16px', padding: 0, minWidth: 0 }}>
          <legend style={legendStyle}>Who can browse your library</legend>
          <div style={choicesStyle}>
            {privacyOption(
              'link',
              'Anyone with the link',
              'Visitors can browse your public videos and images without an account.',
            )}
            {privacyOption(
              'login',
              'Members only',
              'Shared links still open, but browsing your library needs an account.',
            )}
          </div>
          <div style={{ marginTop: 8 }}>{lockLine('app_config.website_access')}</div>
        </fieldset>
      )}
      <div style={{ border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)', borderRadius: '10px', marginBottom: 16 }}>
        {switchRow({
          id: 'wiz-public',
          title: 'Make new uploads public',
          description: 'Off, each upload stays private until you make it public.',
          lock: 'app_config.video_defaults.private',
          checked: uploadsPublic,
          onChange: setUploadsPublic,
          first: true,
        })}
        {website.access !== ADMINS &&
          switchRow({
            id: 'wiz-up',
            title: 'Let visitors upload media',
            description: 'Friends can add videos and images without an account.',
            lock: 'app_config.allow_public_upload',
            checked: publicUpload,
            onChange: setPublicUpload,
          })}
        {commentsOn &&
          switchRow({
            id: 'wiz-guest-comments',
            title: 'Let visitors comment',
            description: 'Signed-out visitors comment under a nickname.',
            lock: 'community.guests_can_comment',
            checked: guestComments,
            onChange: setGuestComments,
          })}
      </div>
      <div style={fieldStyle}>
        <label htmlFor="wiz-domain" style={labelStyle}>
          Your Fireshare address{' '}
          <span style={{ textTransform: 'none', letterSpacing: 0, fontWeight: 500, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))' }}>
            (optional)
          </span>
        </label>
        <Box
          component="input"
          id="wiz-domain"
          type="url"
          placeholder="https://clips.example.com"
          value={domain}
          disabled={Boolean(locks['ui_config.shareable_link_domain'])}
          onChange={(e) => setDomain(e.target.value)}
          sx={inputSx}
        />
        <span style={{ fontSize: 12, color: 'rgb(var(--fs-muted))' }}>Used in the links you copy and share.</span>
        {lockLine('ui_config.shareable_link_domain')}
      </div>
      <FieldError>{error}</FieldError>
    </div>
  )

  const numberBadge = (n) => (
    <span
      aria-hidden="true"
      style={{
        width: 24,
        height: 24,
        flexShrink: 0,
        boxSizing: 'border-box',
        borderRadius: '50%',
        border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        fontSize: 12,
        fontWeight: 600,
        color: 'rgb(var(--fs-muted))',
      }}
    >
      {n}
    </span>
  )

  const proxySetups = [
    ['1', 'Nothing else in front, just Fireshare’s built-in proxy'],
    ['2', 'Your own proxy, like Traefik, Caddy or Nginx Proxy Manager'],
    ['3', 'Cloudflare, then your own proxy'],
  ]
  const tooMany = seen && proxyCount !== null ? tooManyProxies(seen, proxyCount) : null

  const visitorAddresses = (
    <div>
      {eyebrow()}
      <h2 style={headingStyle}>Is this your address?</h2>
      <p style={leadStyle(20)}>
        Sign-in, comments, view counts and upload limits tell visitors apart by IP address. Behind a proxy, everyone
        can look like the same person.
      </p>
      {seen && (
        <>
          <div style={{ ...rowCardStyle, marginBottom: 20 }}>
            <span aria-hidden="true" style={iconTileStyle(40, '10px', 'rgb(var(--fs-accent) / 0.122)')}>
              <Icon size={20} stroke="rgb(var(--fs-link))">
                <circle cx="12" cy="12" r="8.5" />
                <path d="M3.5 12h17M12 3.5c2.5 2.4 3.7 5.2 3.7 8.5s-1.2 6.1-3.7 8.5c-2.5-2.4-3.7-5.2-3.7-8.5s1.2-6.1 3.7-8.5z" />
              </Icon>
            </span>
            <span
              role="status"
              style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: '2px' }}
            >
              <span style={{ fontSize: 13, color: 'rgb(var(--fs-muted))' }}>Fireshare sees your address as</span>
              <span style={{ fontFamily: MONO, fontSize: 16, fontWeight: 700, overflowWrap: 'anywhere' }}>
                {proxyCount === null ? '–' : addressBehind(seen, proxyCount)}
              </span>
            </span>
          </div>
          <div style={fieldStyle}>
            <label htmlFor="wiz-proxies" style={labelStyle}>
              Proxies in front of Fireshare
            </label>
            <Box
              component="input"
              id="wiz-proxies"
              type="number"
              min={0}
              step={1}
              inputMode="numeric"
              aria-describedby="wiz-proxies-help"
              value={proxies}
              onChange={(e) => {
                setProxies(e.target.value)
                setError(null)
              }}
              onKeyDown={(e) => e.key === 'Enter' && !busy && configLoaded && primary()}
              sx={{ ...inputSx, width: 96 }}
            />
            <span id="wiz-proxies-help" style={{ fontSize: 13, lineHeight: 1.45, color: 'rgb(var(--fs-muted))' }}>
              If the address above is your proxy or server instead of you, raise this by one.
            </span>
          </div>
          {tooMany && (
            <p role="status" style={{ margin: '8px 0 0', fontSize: 13, lineHeight: 1.45, color: 'var(--fs-warn, #FFD08A)' }}>
              {tooMany}
            </p>
          )}
        </>
      )}
      <FieldError>{error}</FieldError>
      <p style={{ ...labelStyle, margin: '20px 0 12px' }}>Common setups</p>
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: '10px' }}>
        {proxySetups.map(([n, text]) => (
          <li key={n} style={bulletStyle}>
            <strong style={{ width: 24, flexShrink: 0, textAlign: 'center' }}>{n}</strong>
            <span style={{ color: 'rgb(var(--fs-muted))' }}>{text}</span>
          </li>
        ))}
      </ul>
    </div>
  )

  const artwork = (
    <div>
      {eyebrow(' · Optional')}
      <h2 style={headingStyle}>Add game artwork</h2>
      <p style={leadStyle(18)}>
        With a free SteamGridDB key, Fireshare can search for your games by name and grab their cover art for you.
      </p>
      <ol
        style={{
          listStyle: 'none',
          margin: '0 0 18px',
          padding: 0,
          display: 'flex',
          flexDirection: 'column',
          gap: '12px',
        }}
      >
        <li style={bulletStyle}>
          {numberBadge(1)}
          <span style={{ flex: 1, minWidth: 0 }}>Sign in to SteamGridDB with Steam</span>
          <Btn
            href="https://www.steamgriddb.com/profile/preferences/api"
            target="_blank"
            rel="noopener noreferrer"
            height={32}
            fontSize={13}
            sx={{ padding: '0 12px', color: 'rgb(var(--fs-text))', '&:hover': { color: 'rgb(var(--fs-text))' } }}
          >
            Open SteamGridDB
            <ExternalIcon />
          </Btn>
        </li>
        <li style={bulletStyle}>
          {numberBadge(2)}
          <span>
            Click <strong>Generate API Key</strong>, then copy it
          </span>
        </li>
        <li style={bulletStyle}>
          {numberBadge(3)}
          <span>Paste it here</span>
        </li>
      </ol>
      <div style={fieldStyle}>
        <label htmlFor="wiz-sgdb" style={labelStyle}>
          SteamGridDB key
        </label>
        <Box
          component="input"
          id="wiz-sgdb"
          type="text"
          placeholder="Paste your key"
          autoComplete="off"
          spellCheck={false}
          value={steamGridKey}
          disabled={Boolean(locks['integrations.steamgriddb_api_key'])}
          onChange={(e) => setSteamGridKey(e.target.value)}
          sx={inputSx}
        />
        {lockLine('integrations.steamgriddb_api_key')}
      </div>
      <FieldError>{error}</FieldError>
      <div
        style={{
          marginTop: 16,
          display: 'flex',
          alignItems: 'flex-start',
          gap: '12px',
          padding: '12px 14px',
          border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)',
          borderRadius: '10px',
          background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.02)',
        }}
      >
        <span aria-hidden="true" style={iconTileStyle(32, '8px', 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)')}>
          <Icon>
            <rect x="3.5" y="4.5" width="17" height="15" rx="2" />
            <circle cx="9" cy="10" r="1.6" />
            <path d="M5 18l5-5 3 3 2.5-2.5L20 18" />
          </Icon>
        </span>
        <span
          style={{
            display: 'flex',
            flexDirection: 'column',
            gap: '2px',
            fontSize: 13,
            lineHeight: 1.45,
            color: 'rgb(var(--fs-muted))',
          }}
        >
          <span style={{ fontSize: 14, fontWeight: 600, color: 'rgb(var(--fs-text))' }}>Not required</span>
          Skip this and you can still add games yourself and upload your own art from the Games page.
        </span>
      </div>
    </div>
  )

  const discord = (
    <div>
      {eyebrow()}
      <h2 style={headingStyle}>Post new videos to Discord</h2>
      <p style={leadStyle(20)}>Get a message in your Discord server whenever a video is added.</p>
      <div style={fieldStyle}>
        <label htmlFor="wiz-discord" style={labelStyle}>
          Discord webhook link
        </label>
        <div style={{ display: 'flex', gap: '8px' }}>
          <Box
            component="input"
            id="wiz-discord"
            type="url"
            placeholder="https://discord.com/api/webhooks/…"
            value={discordUrl}
            disabled={Boolean(locks['integrations.discord_webhook_url'])}
            onChange={(e) => {
              setDiscordUrl(e.target.value)
              setDiscordTest(null)
            }}
            sx={{ ...inputSx, flex: 1, minWidth: 0 }}
          />
          <Btn height={42} sx={{ padding: '0 14px' }} onClick={sendDiscordTest}>
            Send test
          </Btn>
        </div>
        {discordTest && (
          <span
            role="status"
            style={{ fontSize: 12, lineHeight: 1.45, color: discordTest.ok ? 'rgb(var(--fs-muted))' : 'var(--fs-bad, #FF8A8A)' }}
          >
            {discordTest.message}
          </span>
        )}
        {lockLine('integrations.discord_webhook_url')}
      </div>
      <FieldError>{error}</FieldError>
      <div style={{ marginTop: 16, border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)', borderRadius: '10px', overflow: 'hidden' }}>
        <Box
          component="button"
          type="button"
          aria-expanded={helpOpen ? 'true' : 'false'}
          onClick={() => setHelpOpen(!helpOpen)}
          sx={{
            width: '100%',
            minHeight: 44,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '12px',
            padding: '10px 14px',
            border: 0,
            background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.031)',
            color: 'rgb(var(--fs-text))',
            font: 'inherit',
            fontSize: 14,
            fontWeight: 600,
            textAlign: 'left',
            cursor: 'pointer',
            '&:hover': { background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)' },
            '&:focus-visible': { outline: '2px solid rgb(var(--fs-accent))', outlineOffset: '-2px' },
          }}
        >
          Where do I find this link?
          <span style={{ display: 'flex', transform: helpOpen ? 'rotate(180deg)' : 'none' }}>
            <Icon size={16} width={2}>
              <path d="M6 9l6 6 6-6" />
            </Icon>
          </span>
        </Box>
        {helpOpen && (
          <ol
            style={{
              margin: 0,
              padding: '12px 14px 14px 34px',
              display: 'flex',
              flexDirection: 'column',
              gap: '6px',
              fontSize: 13,
              lineHeight: 1.45,
              color: 'rgb(var(--fs-muted))',
            }}
          >
            <li>
              In Discord, open your server's <strong style={{ color: 'rgb(var(--fs-bright))' }}>Server Settings</strong>
            </li>
            <li>
              Go to <strong style={{ color: 'rgb(var(--fs-bright))' }}>Integrations</strong>, then{' '}
              <strong style={{ color: 'rgb(var(--fs-bright))' }}>Webhooks</strong>
            </li>
            <li>
              Click <strong style={{ color: 'rgb(var(--fs-bright))' }}>New Webhook</strong> and pick the channel to post in
            </li>
            <li>
              Click <strong style={{ color: 'rgb(var(--fs-bright))' }}>Copy Webhook URL</strong> and paste it above
            </li>
          </ol>
        )}
      </div>
    </div>
  )

  const clipRow = (icon, title, description, action) => (
    <div style={rowCardStyle}>
      <span aria-hidden="true" style={iconTileStyle(40, '10px', 'rgb(var(--fs-accent) / 0.122)')}>
        <Icon size={20} stroke="rgb(var(--fs-link))">
          {icon}
        </Icon>
      </span>
      <span style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: '2px' }}>
        <span style={{ fontSize: 14, fontWeight: 700 }}>{title}</span>
        <span style={{ fontSize: 13, lineHeight: 1.4, color: 'rgb(var(--fs-muted))' }}>{description}</span>
      </span>
      {action}
    </div>
  )

  const docsLink = (label) => (
    <a href={`${HEARTH_DOCS}#ports-to-forward`} target="_blank" rel="noopener noreferrer" style={{ color: 'rgb(var(--fs-link))', whiteSpace: 'nowrap' }}>
      {label}
    </a>
  )
  const peopleLock = locks['app_config.website_access'] ? 'app_config.website_access' : 'app_config.website_front_page'
  const peopleOption = (only, title, description) =>
    choice({
      name: 'wiz-people',
      selected: hearthOnly === only,
      disabled: Boolean(locks[peopleLock]),
      onChoose: () => setHearthOnly(only),
      title,
      description,
    })
  const noteStyle = { margin: '10px 0 0', fontSize: 13, lineHeight: 1.45, color: 'rgb(var(--fs-muted))' }

  const hearth = (
    <div>
      {eyebrow(' · Optional')}
      <h2 style={headingStyle}>Add Hearth</h2>
      <p style={leadStyle(14)}>
        Fireshare's app for Windows, Mac and Linux: text rooms, voice and screen sharing with the people on your server.
      </p>
      <div style={{ ...rowCardStyle, flexWrap: 'wrap' }}>
        <img src={flame} alt="" style={{ width: 40, height: 40, flexShrink: 0 }} />
        <span style={{ flex: '1 1 160px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: '2px' }}>
          <span style={{ fontSize: 14, fontWeight: 700 }}>Hearth</span>
          <span style={{ fontSize: 13, lineHeight: 1.4, color: 'rgb(var(--fs-muted))' }}>
            Sign in with this server's address and your account.
          </span>
        </span>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
          {hearthDownloads().map(({ system, name, url }) => (
            <Btn
              key={system}
              href={url}
              rel="noopener noreferrer"
              height={36}
              fontSize={13}
              sx={{ padding: '0 14px', color: 'rgb(var(--fs-text))', '&:hover': { color: 'rgb(var(--fs-text))' } }}
            >
              {name}
            </Btn>
          ))}
        </div>
      </div>
      <div style={{ border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)', borderRadius: '10px', marginTop: 12, padding: '8px 0' }}>
        {switchRow({
          id: 'wiz-hearth',
          title: 'Turn on rooms, voice and screen sharing',
          description: 'You can also do this later in Settings → Hearth.',
          lock: 'hearth.enabled',
          checked: hearthOn,
          onChange: setHearthOn,
          first: true,
        })}
      </div>
      {hearthOn && hearthVoice && !hearthDirect && (
        <>
          <p style={noteStyle}>
            <strong style={{ color: 'rgb(var(--fs-bright))' }}>Voice rooms and screen sharing won't work</strong> until you add these
            ports to docker-compose.yml, restart with{' '}
            <code style={{ fontFamily: MONO, color: 'rgb(var(--fs-bright))' }}>{HEARTH_RESTART}</code>, and forward them in your router.
            Text rooms don't need them. {docsLink('How to open the ports')}
          </p>
          <pre
            style={{
              margin: '8px 0 0',
              padding: '10px 14px',
              borderRadius: '10px',
              border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)',
              background: 'var(--fs-shade, #00000033)',
              fontFamily: MONO,
              fontSize: 13,
              lineHeight: 1.5,
              color: 'rgb(var(--fs-bright))',
              overflowX: 'auto',
            }}
          >
            {HEARTH_COMPOSE}
          </pre>
        </>
      )}
      {hearthOn && (!hearthVoice || hearthDirect) && (
        <p style={noteStyle}>
          {hearthVoice ? "Voice goes directly between people's PCs" : 'Voice is turned off on this server'}, so there are
          no ports to open. The rest is in Settings → Hearth.
        </p>
      )}
      <fieldset style={{ border: 0, margin: '16px 0 0', padding: 0, minWidth: 0 }}>
        <legend style={{ ...labelStyle, padding: 0, marginBottom: 8 }}>How will people use this server?</legend>
        <div style={choicesStyle}>
          {peopleOption(false, 'Website and Hearth', 'People can use either.')}
          {peopleOption(
            true,
            'Hearth only',
            'Only administrators can use the website. Everyone else sees how to get Hearth.',
          )}
        </div>
        {locks[peopleLock] && <div style={{ marginTop: 8 }}>{lockLine(peopleLock)}</div>}
        {hearthOnly && !locks[peopleLock] && (
          <p role="status" style={{ ...noteStyle, margin: '8px 0 0' }}>
            This replaces what you chose for who can browse and upload.
            {quickShare && ' Quick Share stays on for everyone.'}
          </p>
        )}
      </fieldset>
      <FieldError>{error}</FieldError>
    </div>
  )

  const clips = (
    <div>
      {eyebrow()}
      <h2 style={headingStyle}>Bring your media</h2>
      <p style={leadStyle(20)}>Pick whatever fits how you work. You can use more than one.</p>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
        {clipRow(
          <path d="M12 15V4M7.5 8.5L12 4l4.5 4.5M4.5 14.5v3a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-3" />,
          'Upload from this computer',
          'Drag videos or images onto any page, or use Upload in the sidebar.',
          <>
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept="video/*,image/*"
              hidden
              onChange={(e) => {
                const files = Array.from(e.target.files || [])
                e.target.value = ''
                if (files.length) onUploadFiles?.(files)
              }}
            />
            <Btn height={36} fontSize={13} sx={{ padding: '0 14px' }} onClick={() => fileInputRef.current?.click()}>
              Upload
            </Btn>
          </>,
        )}
        {clipRow(
          <path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2v7.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z" />,
          'Import a media folder',
          "Videos and images already in Fireshare's folders come in with a scan.",
          <Btn
            height={36}
            fontSize={13}
            sx={{ padding: '0 14px' }}
            onClick={startScan}
            disabled={scan !== 'idle'}
          >
            {scan === 'idle' ? 'Scan now' : scan === 'starting' ? 'Starting…' : 'Scan started'}
          </Btn>,
        )}
        {clipRow(
          <path d="M19.5 9A7.5 7.5 0 0 0 6 6.5L4.5 8M4.5 15A7.5 7.5 0 0 0 18 17.5l1.5-1.5M4.5 4v4h4M19.5 20v-4h-4" />,
          'Auto-upload with Firesync',
          'A small Windows and Linux app that uploads new clips as you record.',
          <Btn
            href="https://github.com/fireshare-app/firesync/releases"
            target="_blank"
            rel="noopener noreferrer"
            height={36}
            fontSize={13}
            sx={{ padding: '0 14px', color: 'rgb(var(--fs-text))', '&:hover': { color: 'rgb(var(--fs-text))' } }}
          >
            Get Firesync
            <ExternalIcon />
          </Btn>,
        )}
      </div>
      <FieldError>{error}</FieldError>
    </div>
  )

  // Off only when the server turned it off (ENABLE_LIVE_STREAMING=false), so nothing to offer then.
  const liveEnabled = getSetting('ui_config')?.live_streaming_enabled === true

  // Close the wizard as finished and open another page instead of the library.
  const leaveTo = (path) => {
    persist('finish')
    onFinish(path)
  }

  const finish = (
    <div>
      <span
        aria-hidden="true"
        style={{ ...iconTileStyle(44, '50%', 'rgb(var(--fs-text))'), marginBottom: 16 }}
      >
        <Check size={24} width={2.6} />
      </span>
      <h2 style={{ margin: '0 0 8px', fontSize: 26, fontWeight: 800, lineHeight: 1.25 }}>You're all set</h2>
      <p style={leadStyle(20)}>
        Fireshare is ready to share. Anything you skipped is waiting in Settings whenever you want it.
      </p>
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)', borderRadius: '10px' }}>
        {steps.map((step, i) => {
          const isDone = done.includes(step.key)
          return (
            <li
              key={step.key}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '12px',
                // Seven of these and the buttons under them fit without scrolling.
                minHeight: 34,
                boxSizing: 'border-box',
                padding: '0 8px 0 14px',
                borderTop: i === 0 ? 0 : '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
              }}
            >
              {isDone ? (
                <span aria-hidden="true" style={iconTileStyle(20, '50%', 'rgb(var(--fs-text))')}>
                  <Check size={12} width={3.2} />
                </span>
              ) : (
                <span
                  aria-hidden="true"
                  style={{
                    width: 20,
                    height: 20,
                    flexShrink: 0,
                    boxSizing: 'border-box',
                    borderRadius: '50%',
                    border: '1.5px dashed rgb(var(--fs-tint, var(--fs-text)) / 0.4)',
                  }}
                />
              )}
              <span style={{ flex: 1, fontSize: 14, color: isDone ? 'rgb(var(--fs-text))' : 'rgb(var(--fs-muted))' }}>{step.label}</span>
              {isDone ? (
                <span style={{ paddingRight: 6, fontSize: 13, color: 'rgb(var(--fs-muted))' }}>Done</span>
              ) : (
                <Btn variant="link" height={32} fontSize={13} onClick={() => go(step.key)}>
                  Set up
                </Btn>
              )}
            </li>
          )
        })}
      </ul>
      <p style={{ ...labelStyle, margin: '20px 0 8px' }}>More to explore</p>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
        <Btn height={36} fontSize={13} sx={{ padding: '0 14px' }} onClick={() => leaveTo('/settings?tab=users')}>
          Invite people
        </Btn>
        {liveEnabled && (
          <Btn height={36} fontSize={13} sx={{ padding: '0 14px' }} onClick={() => leaveTo('/settings?tab=live')}>
            Set up live streaming
          </Btn>
        )}
      </div>
    </div>
  )

  let body = welcome
  if (pos === 'account') body = { mfa: accountMfa, password: accountPassword, intro: accountIntro }[accountView]
  if (pos === 'sharing') body = sharing
  if (pos === 'proxies') body = visitorAddresses
  if (pos === 'artwork') body = artwork
  if (pos === 'discord') body = discord
  if (pos === 'hearth') body = hearth
  if (pos === 'clips') body = clips
  if (pos === 'finish') body = finish

  // ── Rail ──

  const rail = (
    <nav
      aria-label="Setup steps"
      style={{
        width: 216,
        flexShrink: 0,
        boxSizing: 'border-box',
        padding: '28px 14px 24px',
        background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.02)',
        borderRight: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
        borderRadius: '11px 0 0 11px',
        display: 'flex',
        flexDirection: 'column',
        gap: '20px',
      }}
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', padding: '0 8px' }}>
        <span style={labelStyle}>Set up Fireshare</span>
        <span style={{ fontSize: 13, color: 'rgb(var(--fs-muted))' }}>About 3 minutes</span>
      </div>
      <ol style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: '4px' }}>
        {steps.map((step, i) => {
          const n = i + 1
          const current = step.key === pos
          const isDone = !current && done.includes(step.key)
          const isSkipped = !current && !isDone && skipped.includes(step.key)
          let marker
          if (current) {
            marker = (
              <span
                aria-hidden="true"
                style={{
                  ...iconTileStyle(26, '50%', 'rgb(var(--fs-button))'),
                  fontSize: 13,
                  fontWeight: 700,
                  color: 'rgb(var(--fs-text))',
                }}
              >
                {n}
              </span>
            )
          } else if (isDone) {
            marker = (
              <span aria-hidden="true" style={iconTileStyle(26, '50%', 'rgb(var(--fs-text))')}>
                <Check size={15} />
              </span>
            )
          } else if (isSkipped) {
            marker = (
              <span
                aria-hidden="true"
                style={{
                  ...iconTileStyle(26, '50%', 'transparent'),
                  boxSizing: 'border-box',
                  border: '1.5px dashed rgb(var(--fs-tint, var(--fs-text)) / 0.4)',
                  fontSize: 13,
                  color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))',
                }}
              >
                –
              </span>
            )
          } else {
            marker = (
              <span
                aria-hidden="true"
                style={{
                  ...iconTileStyle(26, '50%', 'transparent'),
                  boxSizing: 'border-box',
                  border: '1.5px solid rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
                  fontSize: 13,
                  fontWeight: 600,
                  color: 'rgb(var(--fs-text) / max(0.651, var(--fs-least, 0)))',
                }}
              >
                {n}
              </span>
            )
          }
          return (
            <li key={step.key}>
              <Box
                component="button"
                type="button"
                onClick={() => go(step.key)}
                aria-current={current ? 'step' : undefined}
                sx={{
                  width: '100%',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '12px',
                  padding: '8px',
                  border: 0,
                  borderRadius: '8px',
                  background: current ? 'rgb(var(--fs-tint, var(--fs-text)) / 0.059)' : 'transparent',
                  color: 'inherit',
                  font: 'inherit',
                  textAlign: 'left',
                  cursor: 'pointer',
                  '&:hover': { background: current ? 'rgb(var(--fs-tint, var(--fs-text)) / 0.059)' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.031)' },
                  '&:focus-visible': { outline: '2px solid rgb(var(--fs-accent))' },
                }}
              >
                {marker}
                <span style={{ display: 'flex', flexDirection: 'column', gap: '1px', minWidth: 0 }}>
                  <span
                    style={{
                      fontSize: 14,
                      fontWeight: current ? 700 : 500,
                      color: current ? 'rgb(var(--fs-text))' : isDone ? 'rgb(var(--fs-bright))' : 'rgb(var(--fs-text) / max(0.651, var(--fs-least, 0)))',
                    }}
                  >
                    {step.label}
                  </span>
                  {isSkipped && <span style={{ fontSize: 11, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))' }}>Skipped</span>}
                </span>
              </Box>
            </li>
          )
        })}
      </ol>
      <div style={{ marginTop: 'auto', padding: '0 8px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
        <span style={{ fontSize: 13, color: 'rgb(var(--fs-muted))' }}>
          {doneCount} of {total} done
        </span>
        <div style={{ height: 4, borderRadius: 2, background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.102)', overflow: 'hidden' }}>
          <div
            style={{
              height: '100%',
              width: `${total ? (doneCount / total) * 100 : 0}%`,
              background: '#FFFFFF',
              borderRadius: 2,
              transition: 'width 0.2s',
            }}
          />
        </div>
      </div>
    </nav>
  )

  // ── Footer ──

  let footer
  if (pos === 'welcome') {
    footer = (
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px' }}>
        <Btn variant="ghost" onClick={close}>
          Not now
        </Btn>
        <Btn variant="primary" sx={{ gap: '8px' }} onClick={() => go(keys[0])}>
          Let's go
          <Icon size={16} stroke="currentColor" width={2.2}>
            <path d="M5 12h14M13 6l6 6-6 6" />
          </Icon>
        </Btn>
      </div>
    )
  } else if (pos === 'finish') {
    footer = (
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'flex-end' }}>
        <Btn
          variant="primary"
          onClick={() => {
            persist('finish')
            onFinish('/')
          }}
        >
          Go to my library
        </Btn>
      </div>
    )
  } else {
    footer = (
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px' }}>
        <Btn variant="ghost" onClick={skipStep} disabled={busy}>
          Skip for now
        </Btn>
        <span style={{ display: 'flex', gap: '8px' }}>
          <Btn onClick={back} disabled={busy}>
            Back
          </Btn>
          <Btn
            variant="primary"
            onClick={primary}
            disabled={
              busy ||
              (!configLoaded && ['sharing', 'proxies', 'artwork', 'discord'].includes(pos)) ||
              (pos === 'proxies' && !seen)
            }
          >
            {primaryLabel}
          </Btn>
        </span>
      </div>
    )
  }

  return (
    <Dialog
      open={open}
      onClose={(event, reason) => {
        // Escape parks it like the X does. A stray click outside does nothing.
        if (reason !== 'backdropClick') close()
      }}
      maxWidth={false}
      sx={{ '& .MuiBackdrop-root': { backgroundColor: '#000000A6' } }}
      PaperProps={{
        'aria-label': 'Set up Fireshare',
        sx: {
          width: 760,
          maxWidth: 'calc(100% - 48px)',
          height: DIALOG_HEIGHT,
          maxHeight: showWizard ? `calc(100% - ${48 + PIPE_WIZARD_HEADROOM}px)` : 'calc(100% - 48px)',
          m: 3,
          ...(showWizard && { mt: `${24 + PIPE_WIZARD_HEADROOM}px` }),
          boxSizing: 'border-box',
          display: 'flex',
          flexDirection: 'row',
          background: 'rgb(var(--fs-panel))',
          backgroundImage: 'none',
          border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)',
          borderRadius: '12px',
          boxShadow: '0 16px 48px #00000099',
          // Visible so the wizard can sit above the top edge; the rail and the main
          // column clip themselves to the rounded corners instead.
          overflow: 'visible',
          fontFamily: FONT,
          // The mock sits in a plain page, so its text uses the browser's normal line
          // height, not the 1.5 the app's body sets.
          lineHeight: 'normal',
          color: 'rgb(var(--fs-text))',
          textAlign: 'left',
          '& strong': { fontWeight: 700 },
        },
      }}
    >
      {fullSize && rail}
      <div
        style={{
          flex: 1,
          minWidth: 0,
          display: 'flex',
          flexDirection: 'column',
          position: 'relative',
          overflow: 'hidden',
          borderRadius: fullSize ? '0 11px 11px 0' : '11px',
        }}
      >
        <Box
          component="button"
          type="button"
          aria-label="Close and finish later"
          onClick={close}
          sx={{
            position: 'absolute',
            top: 10,
            right: 10,
            width: 40,
            height: 40,
            border: 0,
            borderRadius: '8px',
            background: 'transparent',
            color: 'rgb(var(--fs-muted))',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            cursor: 'pointer',
            '&:hover': { background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)', color: 'rgb(var(--fs-text))' },
            '&:focus-visible': { outline: '2px solid rgb(var(--fs-accent))' },
          }}
        >
          <Icon size={18} stroke="currentColor" width={2}>
            <path d="M6 6l12 12M18 6L6 18" />
          </Icon>
        </Box>
        <div
          style={{
            flex: 1,
            minHeight: 0,
            boxSizing: 'border-box',
            padding: fullSize ? '40px 40px 24px' : '40px 24px 24px',
            overflow: 'auto',
          }}
        >
          {body}
        </div>
        <footer
          style={{
            minHeight: 68,
            boxSizing: 'border-box',
            display: 'flex',
            alignItems: 'center',
            padding: '14px 20px 14px 28px',
            borderTop: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
          }}
        >
          {footer}
        </footer>
      </div>
      {showWizard && (
        <PipeWizard style={{ position: 'absolute', top: -1 - PIPE_WIZARD_HEADROOM, right: 24 }} />
      )}
    </Dialog>
  )
}
