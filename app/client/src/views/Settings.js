import React from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import _ from 'lodash'
import SnackbarAlert from '../components/alert/SnackbarAlert'
import {
  ConfigService,
  GameService,
  LibraryService,
  UserService,
  VideoService,
  WarningService,
  adminSSE,
} from '../services'
import { setSetting, getSetting } from '../common/utils'
import { loadUiConfig } from '../common/uiConfig'
import { ADMIN_CONFIG_SAVED, restartSetup } from '../common/setupWizard'
import { SIDEBAR_PAGES } from '../common/sidebarPages'
import { SettingLocksContext } from '../common/settingLocks'
import { websiteOf } from '../common/website'
import { changedPaths, rebase, sortChanges, withPaths } from '../common/settingsAutosave'
import { SaveBar, SaveStatus, SETTINGS_COLORS as C } from '../components/settings/SettingsUI'
import { SettingsNav, SettingsMenuList } from '../components/settings/SettingsNav'
import {
  BoltIcon,
  ChevronLeftIcon,
  DiskIcon,
  FlameIcon,
  FolderIcon,
  GlobeIcon,
  KeyIcon,
  LayersIcon,
  MessageIcon,
  PanelLeftIcon,
  BroadcastIcon,
  PlayCircleIcon,
  PlugIcon,
  ShieldIcon,
  SlidersIcon,
  UsersIcon,
  WrenchIcon,
} from '../components/settings/settingsIcons'
import GeneralPane from '../components/settings/panes/GeneralPane'
import AccessPane from '../components/settings/panes/AccessPane'
import QuickSharePane from '../components/settings/panes/QuickSharePane'
import SidebarPane from '../components/settings/panes/SidebarPane'
import IntegrationsPane from '../components/settings/panes/IntegrationsPane'
import PlaybackPane from '../components/settings/panes/PlaybackPane'
import TranscodingPane from '../components/settings/panes/TranscodingPane'
import FolderRulesPane from '../components/settings/panes/FolderRulesPane'
import LibraryToolsPane from '../components/settings/panes/LibraryToolsPane'
import SecurityPane from '../components/settings/panes/SecurityPane'
import StoragePane from '../components/settings/panes/StoragePane'
import CommentsPane from '../components/settings/panes/CommentsPane'
import LiveStreamingPane from '../components/settings/panes/LiveStreamingPane'
import HearthPane from '../components/settings/panes/HearthPane'
import UserManagement from '../components/settings/UserManagement'
import UploadTokens from '../components/settings/UploadTokens'

// Server configuration pages are administrator-only. Folder rules and Library
// tools follow the permission that governs the routes they drive, so a curator
// holding manage_games / manage_library can reach them. Sign-in & security is
// open to everyone; Upload tokens to anyone who may upload.
//
// The keys are the ?tab= values links already use (folders, actions), so they
// stay as they were even where the page has been renamed.
const GROUPS = [
  {
    label: 'Server',
    items: [
      { key: 'general', label: 'General', icon: SlidersIcon, admin: true },
      { key: 'access', label: 'Access', icon: GlobeIcon, admin: true },
      { key: 'users', label: 'Users', icon: UsersIcon, admin: true },
      { key: 'storage', label: 'Storage', icon: DiskIcon, admin: true },
      { key: 'sidebar', label: 'Sidebar', icon: PanelLeftIcon, admin: true },
      { key: 'quick', label: 'Quick Share', icon: BoltIcon, admin: true },
      { key: 'integrations', label: 'Integrations', icon: PlugIcon, admin: true },
      // Not with ENABLE_LIVE_STREAMING=false.
      { key: 'live', label: 'Live streaming', icon: BroadcastIcon, admin: true, live: true },
      { key: 'comments', label: 'Comments & chat', icon: MessageIcon, admin: true },
      // Not with ENABLE_HEARTH=false.
      { key: 'hearth', label: 'Hearth', icon: FlameIcon, admin: true, hearth: true },
    ],
  },
  {
    label: 'Media',
    items: [
      { key: 'playback', label: 'Playback', icon: PlayCircleIcon, admin: true },
      { key: 'transcoding', label: 'Transcoding', icon: LayersIcon, admin: true },
      { key: 'folders', label: 'Folder rules', icon: FolderIcon, perm: 'manage_games' },
      // Scan games answers to manage_games while the rest of the page is
      // manage_library, so either reveals the page; its rows are gated singly.
      { key: 'actions', label: 'Library tools', icon: WrenchIcon, perm: ['manage_library', 'manage_games'] },
    ],
  },
  {
    label: 'Your account',
    items: [
      { key: 'security', label: 'Sign-in & security', icon: ShieldIcon },
      { key: 'tokens', label: 'Upload tokens', icon: KeyIcon, perm: 'upload' },
    ],
  },
]

// Which page each saved setting lives on, for the unsaved-change dots.
const UI_TAB = {
  autoplay: 'playback',
  default_quality: 'playback',
  hardware_decode_fallback: 'playback',
  sidebar_pages: 'sidebar',
  show_folder_dropdown: 'sidebar',
  live_only_while_streaming: 'sidebar',
  ...Object.fromEntries(SIDEBAR_PAGES.map((p) => [p.legacyFlag, 'sidebar'])),
}
const SECTION_TAB = {
  integrations: 'integrations',
  rss_config: 'integrations',
  transcoding: 'transcoding',
  live_streaming: 'live',
  community: 'comments',
  quick_share: 'quick',
  hearth: 'hearth',
}
const APP_TAB = {
  game_suggestions: 'integrations',
  ignored_suggestion_games: 'integrations',
  website: 'access',
  hearth_page_invite: 'access',
  allow_account_requests: 'access',
  account_signup: 'access',
  signup_permissions: 'access',
  signup_per_address: 'access',
  signup_days: 'access',
  signup_per_hour: 'access',
  trusted_proxies: 'access',
}
const LEGACY_SIDEBAR_FLAGS = new Set(SIDEBAR_PAGES.map((p) => p.legacyFlag))
const NO_LOCKS = {}
const ACCESS_SHORT = { everyone: 'Everyone', accounts: 'Accounts', admins: 'Administrators' }

// One choice can write several keys: the sidebar order writes the list and each
// legacy flag, the default visibility writes videos and images, and who can use the website
// is always saved with what the others see. Count it once.
const logicalChange = ([section, key, ...rest]) => {
  if (section === 'ui_config' && (key === 'sidebar_pages' || LEGACY_SIDEBAR_FLAGS.has(key))) return 'ui_config.sidebar'
  if (section === 'app_config' && (key === 'video_defaults' || key === 'image_defaults')) return 'app_config.privacy'
  if (section === 'app_config' && (key === 'website_access' || key === 'website_front_page')) return 'app_config.website'
  return [section, key, ...rest].join('.')
}

const tabForChange = (change) => {
  const [section, key] = change.split('.')
  if (section === 'ui_config') return UI_TAB[key] || (key === 'sidebar' ? 'sidebar' : 'general')
  if (section === 'app_config' && APP_TAB[key]) return APP_TAB[key]
  if (section === 'quick_share' && key === 'show_login') return 'access'
  return SECTION_TAB[section] || 'general'
}

/** Whether a control is typed into, rather than switched or picked from. */
const isTextField = (el) =>
  el.tagName === 'TEXTAREA' || (el.tagName === 'INPUT' && !['checkbox', 'radio', 'range', 'button'].includes(el.type))

const payloadText = (config) => {
  const payload = config?.integrations?.generic_webhook_payload
  return payload ? JSON.stringify(payload, null, 2) : ''
}

/**
 * The width of the page area (<main>) an element is in, kept current as it resizes. It counts
 * the padding and the scrollbar, which differ between the two layouts chosen by this width:
 * without them, each layout would measure a width that calls for the other, back and forth.
 */
function usePageWidth(ref) {
  const [width, setWidth] = React.useState(null)
  React.useLayoutEffect(() => {
    const page = ref.current?.closest('main')
    if (!page) return undefined
    const measure = () => setWidth(page.offsetWidth)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(page, { box: 'border-box' })
    return () => observer.disconnect()
  }, [ref])
  return width
}

// In a page area narrower than this the menu and a page don't fit side by side, so
// Settings becomes a list you tap into, as on a phone.
const SIDE_BY_SIDE_MIN = 940

const Settings = ({ isAdmin, currentUser, can = () => false }) => {
  const [alert, setAlert] = React.useState({ open: false })
  const [config, setConfig] = React.useState()
  const [updatedConfig, setUpdatedConfig] = React.useState({})
  const [webhookJson, setWebhookJson] = React.useState('')
  const [saving, setSaving] = React.useState(false)
  const [justSaved, setJustSaved] = React.useState(false)
  // The draft that couldn't be saved.
  const [saveFailed, setSaveFailed] = React.useState(null)
  // Whether a text field is being typed in.
  const [typing, setTyping] = React.useState(false)
  const [tonemapCaps, setTonemapCaps] = React.useState(null)
  const [transcodingStatus, setTranscodingStatus] = React.useState({
    enabled: false,
    gpu_enabled: false,
    is_running: false,
  })
  const [folderRules, setFolderRules] = React.useState([])
  const [imageFolderRules, setImageFolderRules] = React.useState([])
  const [missingMedia, setMissingMedia] = React.useState(null)
  const [menuCounts, setMenuCounts] = React.useState({})
  // People waiting for an administrator to approve their account.
  const [requestsWaiting, setRequestsWaiting] = React.useState(0)

  const shellRef = React.useRef(null)
  const pageWidth = usePageWidth(shellRef)
  const listMode = pageWidth !== null && pageWidth < SIDE_BY_SIDE_MIN

  // Plain booleans rather than `can` itself: `can` is rebuilt on every
  // AuthWrapper render, so depending on it would refetch constantly and
  // overwrite whatever the operator was editing.
  const canSeeConfig = Boolean(isAdmin)
  const canSeeFolderRules = Boolean(isAdmin) || can('manage_games')
  const canScanLibrary = Boolean(isAdmin) || can('manage_library')
  const canScanGames = canSeeFolderRules
  const canUpload = Boolean(isAdmin) || can('upload')
  const canManageLibrary = can('manage_library')

  // Whether the server streams live, and what it does with Hearth, from /api/config. A browser's first visit has
  // nothing cached yet, so the menu is filtered again once the request answers.
  const [liveEnabled, setLiveEnabled] = React.useState(() => getSetting('ui_config')?.live_streaming_enabled === true)
  const [publicHearth, setPublicHearth] = React.useState(() => getSetting('ui_config')?.hearth || 'off')
  React.useEffect(() => {
    let current = true
    loadUiConfig()
      .then((c) => {
        if (!current) return
        setLiveEnabled(c?.live_streaming_enabled === true)
        setPublicHearth(c?.hearth || 'off')
      })
      .catch(() => {})
    return () => {
      current = false
    }
  }, [])

  // Turned on or off here, it is what was saved last.
  const hearth = publicHearth === 'off' || !config ? publicHearth : config.hearth?.enabled === true ? 'on' : 'unset'

  const groups = React.useMemo(() => {
    const allowed = (item) => {
      if (item.live && !liveEnabled) return false
      if (item.hearth && hearth === 'off') return false
      if (item.admin) return canSeeConfig
      if (item.perm === 'upload') return canUpload
      if (item.perm === 'manage_games') return canSeeFolderRules
      if (item.perm) return canSeeConfig || canSeeFolderRules || canManageLibrary
      return true
    }
    return GROUPS.map((g) => ({ ...g, items: g.items.filter(allowed) })).filter((g) => g.items.length)
  }, [canSeeConfig, canUpload, canSeeFolderRules, canManageLibrary, liveEnabled, hearth])
  const visibleKeys = React.useMemo(() => groups.flatMap((g) => g.items.map((i) => i.key)), [groups])

  // The page is in the address (?tab=), so a link can open one, a refresh keeps
  // it, and on a phone the back button returns to the list.
  const [searchParams, setSearchParams] = useSearchParams()
  const location = useLocation()
  const navigate = useNavigate()
  const requested = searchParams.get('tab')
  const activeTab = visibleKeys.includes(requested)
    ? requested
    : listMode
      ? null
      : isAdmin
        ? 'general'
        : visibleKeys[0] || 'security'

  // From the phone list a page is a step forward, so the system back gesture
  // returns to the list; beside the desktop menu it replaces the page shown.
  const goTo = React.useCallback(
    (key) => {
      const fromList = listMode && !activeTab && Boolean(key)
      setSearchParams(key ? { tab: key } : {}, { replace: !fromList, state: fromList ? { fromList: true } : undefined })
    },
    [setSearchParams, listMode, activeTab],
  )
  const backToList = () => (location.state?.fromList ? navigate(-1) : goTo(null))

  // The Games page sends an admin with no SteamGridDB key to
  // /settings?tab=integrations&focus=steamgriddb.
  const focusSteamGridKeyField = React.useCallback(() => {
    setSearchParams({ tab: 'integrations' }, { replace: true })
    // The field mounts with its page, so give it a moment to render.
    setTimeout(() => {
      const field = document.getElementById('steamgrid-api-key-field')
      field?.scrollIntoView({ behavior: 'smooth', block: 'center' })
      field?.focus()
    }, 100)
  }, [setSearchParams])

  React.useEffect(() => {
    if (searchParams.get('focus') === 'steamgriddb') focusSteamGridKeyField()
  }, [searchParams, focusSteamGridKeyField])

  // Opening another page starts it at the top.
  React.useEffect(() => {
    shellRef.current?.closest('main')?.scrollTo({ top: 0 })
  }, [activeTab])

  const refreshMissingMedia = React.useCallback(() => {
    LibraryService.relinkStatus()
      .then((res) => setMissingMedia(res.data.missing || null))
      .catch(() => setMissingMedia(null))
  }, [])

  const reloadFolderRules = React.useCallback(async () => {
    const [videos, images] = await Promise.all([GameService.getFolderRules(), GameService.getImageFolderRules()])
    setFolderRules(videos.data)
    setImageFolderRules(images.data)
  }, [])

  const takeConfig = (data) => {
    setConfig(data)
    setUpdatedConfig(data)
    setWebhookJson(payloadText(data))
  }

  const checkForWarnings = async () => {
    const warnings = await WarningService.getAdminWarnings()
    if (Object.keys(warnings.data).length === 0) return
    for (const warning of warnings.data) {
      if (warning.includes('SteamGridDB API key not configured')) {
        setAlert({
          open: true,
          type: 'warning',
          message: (
            <span>
              {warning.replace('Click here to set it up.', '')}
              <a
                href="#steamgrid-settings"
                onClick={(e) => {
                  e.preventDefault()
                  focusSteamGridKeyField()
                }}
                style={{ color: '#66B2FF', textDecoration: 'underline', cursor: 'pointer', marginLeft: '4px' }}
              >
                Click here to set it up.
              </a>
            </span>
          ),
        })
      } else {
        setAlert({ open: true, type: 'warning', message: warning })
      }
      // Without the pause a second warning would replace the first at once.
      await new Promise((r) => setTimeout(r, 2000))
    }
  }

  // Only request what this account is allowed to have: the full config and the
  // startup warnings are administrator-only, folder rules follow manage_games.
  React.useEffect(() => {
    async function load() {
      try {
        const [conf, rulesRes, imageRulesRes] = await Promise.all([
          canSeeConfig ? ConfigService.getAdminConfig() : Promise.resolve(null),
          canSeeFolderRules ? GameService.getFolderRules() : Promise.resolve(null),
          canSeeFolderRules ? GameService.getImageFolderRules() : Promise.resolve(null),
        ])
        // Folder rules first: a curator can open that page without being an
        // administrator, so they must survive the config early-return below.
        if (rulesRes) setFolderRules(rulesRes.data)
        if (imageRulesRes) setImageFolderRules(imageRulesRes.data)
        if (!conf) return
        takeConfig(conf.data)
        if (conf.data.transcoding_status) {
          // Enabled and GPU only change on a container restart; the admin
          // stream reports whether a run is in progress.
          setTranscodingStatus((prev) => ({
            ...prev,
            enabled: conf.data.transcoding_status.enabled,
            gpu_enabled: conf.data.transcoding_status.gpu_enabled,
            // The qualities the server's TRANSCODE_QUALITIES allows.
            qualities: conf.data.transcoding_status.qualities,
            // Live transcoding: its mode, streams and cache, as of loading the page.
            live: conf.data.transcoding_status.live,
          }))
        }
        await checkForWarnings()
      } catch (err) {
        console.error(err)
      }
    }
    load()
    if (canScanLibrary) refreshMissingMedia()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canSeeConfig, canSeeFolderRules, canScanLibrary])

  // The setup wizard saves settings too, and can be opened over this page. Take
  // up what it saved, so a later Save here doesn't write the old values back,
  // unless there are edits here still waiting for Save.
  const configCopies = React.useRef({ config, updatedConfig })
  configCopies.current = { config, updatedConfig }
  React.useEffect(() => {
    if (!canSeeConfig) return undefined
    const takeUpSaved = () => {
      ConfigService.getAdminConfig()
        .then((res) => {
          const { config: shown, updatedConfig: edited } = configCopies.current
          if (!_.isEqual(shown, edited)) return
          takeConfig(res.data)
        })
        .catch((err) => console.error(err))
    }
    window.addEventListener(ADMIN_CONFIG_SAVED, takeUpSaved)
    return () => window.removeEventListener(ADMIN_CONFIG_SAVED, takeUpSaved)
  }, [canSeeConfig])

  React.useEffect(() => {
    if (activeTab === 'folders' && canSeeFolderRules) reloadFolderRules().catch((err) => console.error(err))
  }, [activeTab, canSeeFolderRules, reloadFolderRules])

  React.useEffect(() => {
    if (!transcodingStatus.enabled) return undefined
    return adminSSE.subscribeTranscoding((data) => {
      setTranscodingStatus((prev) => ({ ...prev, is_running: data.is_running }))
    })
  }, [transcodingStatus.enabled])

  React.useEffect(() => {
    if (!transcodingStatus.enabled) return
    VideoService.getTonemapCapabilities()
      .then((res) => setTonemapCaps(res.data))
      .catch(() => setTonemapCaps({ operators: [], auto_default: null }))
  }, [transcodingStatus.enabled])

  React.useEffect(() => {
    if (!canSeeConfig) return
    UserService.listAccountRequests()
      .then(({ data }) => setRequestsWaiting((data.requests || []).length))
      .catch(() => {})
  }, [canSeeConfig])

  // The phone menu shows how many users and tokens there are; fetch the counts
  // only when that menu is on screen.
  React.useEffect(() => {
    if (!listMode || activeTab) return
    if (canSeeConfig) {
      UserService.listUsers()
        .then(({ data }) => setMenuCounts((c) => ({ ...c, users: (data.users || []).length })))
        .catch(() => {})
    }
    if (canUpload) {
      UserService.listUploadTokens()
        .then(({ data }) => setMenuCounts((c) => ({ ...c, tokens: (data.tokens || []).length })))
        .catch(() => {})
    }
  }, [listMode, activeTab, canSeeConfig, canUpload])

  // ---- Editing and saving ----

  const changes = React.useMemo(() => {
    if (!config) return []
    return _.uniq(changedPaths(config, updatedConfig).map(logicalChange))
  }, [config, updatedConfig])
  const pending = React.useMemo(
    () => (config ? sortChanges(config, updatedConfig) : { ready: [], confirm: [], invalid: [] }),
    [config, updatedConfig],
  )
  const dirtyTabs = React.useMemo(() => new Set(changes.map(tabForChange)), [changes])

  const patch = React.useCallback(
    (section, key, value) => setUpdatedConfig((prev) => ({ ...prev, [section]: { ...prev[section], [key]: value } })),
    [],
  )

  const handleDiscard = () => {
    setSaveFailed(null)
    setUpdatedConfig(config)
    setWebhookJson(payloadText(config))
  }

  // The save under way, and the config it set out from with its changes in it.
  const savingRef = React.useRef(null)
  const sentRef = React.useRef(null)
  const save = (paths) => {
    savingRef.current = sendChanges(paths)
    return savingRef.current
  }
  // Saves the changes at `paths`, laid over what the server holds now: another tab, or
  // another page, may have saved something since this one loaded.
  const sendChanges = async (paths) => {
    const sent = withPaths(config, updatedConfig, paths)
    sentRef.current = sent
    setSaving(true)
    try {
      const latest = (await ConfigService.getAdminConfig()).data
      const next = withPaths(latest, updatedConfig, paths)
      await ConfigService.updateConfig(next)
      setConfig(next)
      // Keeps what was typed or switched while this was on its way.
      setUpdatedConfig((draft) => rebase(sent, draft, next))
      setSaveFailed(null)
      setJustSaved(true)
      // Live transcoding can be turned on or off here: show what it does now.
      if (paths.some(([section]) => section === 'transcoding')) {
        ConfigService.getAdminConfig()
          .then((res) => {
            const live = res.data?.transcoding_status?.live
            if (live) setTranscodingStatus((prev) => ({ ...prev, live }))
          })
          .catch((err) => console.error(err))
      }
      // The cached ui_config is the public config, which carries keys the admin
      // config's ui_config does not (transcoding_enabled, allow_public_upload and
      // others), so the saved values are laid over it rather than replacing it.
      // The public config is then fetched again for the keys this save changed
      // outside ui_config.
      setSetting('ui_config', { ...getSetting('ui_config'), ...next.ui_config })
      window.dispatchEvent(new Event('ui_config_updated'))
      loadUiConfig({ refresh: true })
        .then(() => window.dispatchEvent(new Event('ui_config_updated')))
        .catch((err) => console.error(err))
    } catch (err) {
      console.error(err)
      // Not tried again by itself until something else changes.
      setSaveFailed(updatedConfig)
      const reason = err.response?.data
      setAlert({
        open: true,
        type: 'error',
        message: typeof reason === 'string' && reason.length < 200 && !reason.includes('<') ? reason : 'Could not save your changes.',
      })
    }
    setSaving(false)
  }

  // A switch or a list saves at once. A text field saves when it is left, or on Enter: half
  // a number or an address is not a setting.
  const ready = !typing && !saving && pending.ready.length > 0 && saveFailed !== updatedConfig
  const saveRef = React.useRef(null)
  saveRef.current = () => save(pending.ready)
  React.useEffect(() => {
    if (!ready) return undefined
    // Long enough for a click that changes two things, or a quick change of mind.
    const timer = setTimeout(() => saveRef.current(), 250)
    return () => clearTimeout(timer)
  }, [ready, updatedConfig])

  // Leaving Settings saves what was still waiting; closing the tab can't, so it asks.
  const leaving = React.useRef(null)
  leaving.current = () => {
    if (saving) {
      // What was changed since that save began goes after it.
      const { ready: late } = sortChanges(sentRef.current, updatedConfig)
      if (late.length > 0) savingRef.current.then(() => save(late))
    } else if (pending.ready.length > 0 && saveFailed !== updatedConfig) save(pending.ready)
  }
  React.useEffect(() => () => leaving.current?.(), [])
  const unsaved = changes.length > 0
  React.useEffect(() => {
    if (!unsaved) return undefined
    const ask = (e) => e.preventDefault()
    window.addEventListener('beforeunload', ask)
    return () => window.removeEventListener('beforeunload', ask)
  }, [unsaved])

  // Another page takes the field with it, without it being left.
  React.useEffect(() => setTyping(false), [activeTab])

  React.useEffect(() => {
    if (!justSaved || saving) return undefined
    const timer = setTimeout(() => setJustSaved(false), 2000)
    return () => clearTimeout(timer)
  }, [justSaved, saving])

  const typingProps = {
    onInput: (e) => setTyping(isTextField(e.target)),
    onBlur: () => setTyping(false),
    onSubmit: () => setTyping(false),
    onKeyDown: (e) => {
      if (e.key === 'Enter' && !e.nativeEvent.isComposing && e.target.tagName !== 'TEXTAREA') setTyping(false)
    },
    // A tap on a phone doesn't take the focus from a field.
    onClick: (e) => {
      if (!isTextField(e.target)) setTyping(false)
    },
  }

  const onRestartSetup = isAdmin
    ? () =>
        restartSetup().catch(() =>
          setAlert({ open: true, type: 'error', message: "Couldn't restart the setup guide." }),
        )
    : null

  // ---- What the phone menu says beside each page ----

  const menuGroups = React.useMemo(() => {
    const saved = config?.integrations || {}
    const connected = [saved.discord_webhook_url, saved.generic_webhook_url, saved.steamgriddb_api_key].filter(
      Boolean,
    ).length
    const toReview = [...folderRules, ...imageFolderRules].filter((r) => !r.rule && r.suggested_game).length
    const missing = missingMedia ? (missingMedia.videos || 0) + (missingMedia.images || 0) : 0
    const values = {
      users: requestsWaiting
        ? { value: `${requestsWaiting} waiting`, valueTone: 'warn' }
        : menuCounts.users !== undefined
          ? { value: String(menuCounts.users) }
          : null,
      access: config ? { value: ACCESS_SHORT[websiteOf(config).access] } : null,
      quick: config ? { value: config.quick_share?.enabled ? 'On' : 'Off' } : null,
      integrations: config && connected ? { value: `${connected} on` } : null,
      hearth: { value: hearth === 'on' ? 'On' : 'Off' },
      transcoding: config ? { value: transcodingStatus.enabled ? 'On' : 'Off' } : null,
      folders: toReview ? { value: `${toReview} to review`, valueTone: 'warn' } : null,
      actions: missing ? { value: `${missing} missing`, valueTone: 'warn' } : null,
      tokens: menuCounts.tokens !== undefined ? { value: String(menuCounts.tokens) } : null,
    }
    return groups.map((g) => ({ ...g, items: g.items.map((i) => ({ ...i, ...values[i.key] })) }))
  }, [groups, config, folderRules, imageFolderRules, missingMedia, menuCounts, requestsWaiting, transcodingStatus.enabled, hearth])

  // ---- The page ----

  const configLoaded = Boolean(config)
  const paneProps = { draft: updatedConfig, patch, setDraft: setUpdatedConfig }
  const renderPane = () => {
    switch (activeTab) {
      case 'general':
        return configLoaded && <GeneralPane {...paneProps} saved={config} />
      case 'access':
        return configLoaded && <AccessPane {...paneProps} hearth={hearth} />
      case 'sidebar':
        return configLoaded && <SidebarPane {...paneProps} />
      case 'quick':
        return configLoaded && <QuickSharePane {...paneProps} onOpenAccess={() => goTo('access')} />
      case 'integrations':
        return (
          configLoaded && (
            <IntegrationsPane
              {...paneProps}
              saved={config}
              webhookJson={webhookJson}
              setWebhookJson={setWebhookJson}
              transcoding={transcodingStatus}
              onAlert={setAlert}
            />
          )
        )
      case 'playback':
        return (
          configLoaded && (
            <PlaybackPane
              {...paneProps}
              transcodingEnabled={transcodingStatus.enabled}
              qualities={transcodingStatus.qualities}
              onOpenTranscoding={() => goTo('transcoding')}
            />
          )
        )
      case 'transcoding':
        return (
          configLoaded && (
            <TranscodingPane {...paneProps} status={transcodingStatus} tonemapCaps={tonemapCaps} onAlert={setAlert} />
          )
        )
      case 'folders':
        return (
          <FolderRulesPane
            videoRules={folderRules}
            imageRules={imageFolderRules}
            reload={reloadFolderRules}
            onAlert={setAlert}
          />
        )
      case 'actions':
        return (
          <LibraryToolsPane
            canScanLibrary={canScanLibrary}
            canScanGames={canScanGames}
            missing={missingMedia}
            refreshMissing={refreshMissingMedia}
            onAlert={setAlert}
          />
        )
      case 'storage':
        return <StoragePane />
      case 'users':
        return <UserManagement onRequestsLoaded={setRequestsWaiting} />
      case 'live':
        return (
          configLoaded && (
            <LiveStreamingPane
              {...paneProps}
              saved={config}
              onAlert={setAlert}
              onOpenUsers={() => goTo('users')}
              onOpenIntegrations={() => goTo('integrations')}
            />
          )
        )
      case 'comments':
        return configLoaded && <CommentsPane {...paneProps} onOpenUsers={() => goTo('users')} />
      case 'hearth':
        return (
          configLoaded && (
            <HearthPane {...paneProps} on={hearth === 'on'} saved={config} onOpenUsers={() => goTo('users')} />
          )
        )
      case 'security':
        return <SecurityPane currentUser={currentUser} isAdmin={isAdmin} />
      case 'tokens':
        return <UploadTokens />
      default:
        return null
    }
  }

  // Only for what doesn't save by itself: a save that failed, and changes that delete things.
  // The second goes first, as its button saves both.
  const failed = saveFailed !== null && saveFailed === updatedConfig && pending.confirm.length === 0
  const saveBar =
    !typing && (failed || pending.confirm.length > 0) ? (
      <SaveBar
        title={failed ? 'Your changes aren’t saved' : 'A shorter time can delete items'}
        hint={failed ? 'the server didn’t take them' : 'whatever is past it goes at the next cleanup'}
        action={failed ? 'Try again' : 'Save anyway'}
        busy={saving}
        onDiscard={handleDiscard}
        onSave={() => save([...pending.ready, ...pending.confirm])}
        floating={listMode}
      />
    ) : (
      <SaveStatus saving={saving} saved={justSaved} floating={listMode} />
    )

  // Settings the server locks (config.locked) are disabled one by one, with a note
  // saying why.
  const pane = (
    <SettingLocksContext.Provider value={config?.locked || NO_LOCKS}>
      <Box sx={{ minWidth: 0, display: 'flex', flexDirection: 'column', gap: 4 }}>
        {renderPane()}
      </Box>
    </SettingLocksContext.Provider>
  )

  return (
    <>
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert({ ...alert, open })}>
        {alert.message}
      </SnackbarAlert>
      <Box
        ref={shellRef}
        {...typingProps}
        sx={{
          maxWidth: 1160,
          mx: 'auto',
          px: listMode ? '16px' : '40px',
          pt: listMode ? '16px' : '40px',
          pb: listMode ? '24px' : '56px',
          color: '#fff',
        }}
      >
        {pageWidth === null ? null : listMode ? (
          activeTab ? (
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2.5 }}>
              <ButtonBase
                onClick={backToList}
                sx={{
                  alignSelf: 'flex-start',
                  height: 44,
                  px: '10px',
                  ml: '-10px',
                  gap: '2px',
                  borderRadius: '8px',
                  color: C.link,
                  fontFamily: 'inherit',
                  fontSize: 15,
                  fontWeight: 500,
                }}
              >
                <ChevronLeftIcon size={20} />
                Settings
              </ButtonBase>
              {pane}
            </Box>
          ) : (
            <SettingsMenuList
              groups={menuGroups}
              dirtyKeys={dirtyTabs}
              onSelect={(key) => goTo(key)}
              onRestartSetup={onRestartSetup}
            />
          )
        ) : (
          <Box sx={{ display: 'flex', gap: 5, alignItems: 'flex-start' }}>
            <Box sx={{ flex: '0 0 236px', position: 'sticky', top: 40 }}>
              <SettingsNav
                groups={groups}
                active={activeTab}
                dirtyKeys={dirtyTabs}
                waiting={{ users: requestsWaiting }}
                onSelect={(key) => goTo(key)}
                onRestartSetup={onRestartSetup}
              />
            </Box>
            <Box
              sx={{
                flex: '1 1 0',
                minWidth: 0,
                // Its tables need every bit there is.
                maxWidth: activeTab === 'users' ? 'none' : 760,
                display: 'flex',
                flexDirection: 'column',
                gap: 4,
              }}
            >
              {pane}
              {saveBar}
            </Box>
          </Box>
        )}
        {listMode && <Box sx={{ mt: 2.5, position: 'sticky', bottom: 16, zIndex: 5 }}>{saveBar}</Box>}
      </Box>
    </>
  )
}

export default Settings
