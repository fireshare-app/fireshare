import * as React from 'react'

import { CARD_WIDTH } from '../cards/Waterfall'
import Box from '@mui/material/Box'
import Divider from '@mui/material/Divider'
import Drawer from '@mui/material/Drawer'
import IconButton from '@mui/material/IconButton'
import List from '@mui/material/List'
import ListItem from '@mui/material/ListItem'
import ListItemButton from '@mui/material/ListItemButton'
import ListItemIcon from '@mui/material/ListItemIcon'
import ListItemText from '@mui/material/ListItemText'
import Toolbar from '@mui/material/Toolbar'
import Typography from '@mui/material/Typography'
import MuiDrawer from '@mui/material/Drawer'
import MuiAppBar from '@mui/material/AppBar'
import { styled } from '@mui/material/styles'

import MenuIcon from '@mui/icons-material/Menu'
import SearchIcon from '@mui/icons-material/Search'
import CloseIcon from '@mui/icons-material/Close'
import SettingsIcon from '@mui/icons-material/Settings'
import LogoutIcon from '@mui/icons-material/Logout'
import LoginIcon from '@mui/icons-material/Login'
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft'
import ChevronRightIcon from '@mui/icons-material/ChevronRight'
import ForumOutlinedIcon from '@mui/icons-material/ForumOutlined'
import FolderOpenIcon from '@mui/icons-material/FolderOpen'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'

import { useMediaQuery, useTheme } from '@mui/material'
import { useNavigate, useLocation } from 'react-router-dom'
import { AuthService } from '../../services'

import logo from '../../assets/logo.png'
import Search from './Search'
import LightTooltip from '../ui/LightTooltip'
import SnackbarAlert from '../alert/SnackbarAlert'
import { getSetting, setSetting, uploadsAllowed } from '../../common/utils'
import { SIDEBAR_PAGES, resolveSidebarPages } from '../../common/sidebarPages'
import { useLiveStatus } from '../../common/liveStatus'
import { quickShareOn } from '../../common/quickShare'
import { visitorsHaveOwnPage } from '../../common/website'
import { loadUiConfig } from '../../common/uiConfig'
import GameScanStatus from './GameScanStatus'
import TranscodingStatus from './TranscodingStatus'
import FolderSuggestionInline from './FolderSuggestionInline'
import DiskSpaceIndicator from './DiskSpaceIndicator'
import { GameService } from '../../services'
import UploadCard from '../cards/UploadCard'
import ImageUploadCard from '../cards/ImageUploadCard'
import {
  RegisterUploadCardContext,
  RegisterImageUploadCardContext,
  openUploadDialogs,
} from '../utils/GlobalDragDropOverlay'
import Select from 'react-select'
import PersonIcon from '@mui/icons-material/Person'
import VersionBox from './VersionBox'
import ReleaseNotesDialog from '../modal/ReleaseNotesDialog'
import SetupWizardDialog from '../setup/SetupWizardDialog'
import SetupProgressCard from '../setup/SetupProgressCard'
import { getSetupState, saveSetupState, useSetupState, wizardSteps } from '../../common/setupWizard'

const drawerWidth = 240

// The Upload group's label, as the Settings menu labels its groups.
const UPLOAD_LABEL_SX = {
  px: '4px',
  fontSize: 11,
  fontWeight: 700,
  letterSpacing: '0.09em',
  textTransform: 'uppercase',
  color: 'rgb(var(--fs-faint))',
  lineHeight: 1.4,
}
const minimizedDrawerWidth = 57

// Pages that have no controls of their own in the top bar. On desktop the app
// bar and the spacer that reserves room for it are both dropped, so the content
// starts at the very top. On mobile they stay, because the bar carries the
// drawer toggle that navigation depends on there.
const PAGES_WITHOUT_TOP_BAR = ['/files', '/settings', '/image', '/profile']

// Content pages carry the key that Settings → Sidebar orders and hides them by
// (see common/sidebarPages.js). Entries without a key form the fixed account
// group that always follows them.
const allPages = [
  ...SIDEBAR_PAGES.map(({ key, title, Icon, href }) => ({ key, title, icon: <Icon />, href, private: false })),
  // What was sent to Hearth's rooms and no other page lists. Only where there are rooms.
  { title: 'Hearth Shares', icon: <ForumOutlinedIcon />, href: '/hearth-shares', private: true, adminOnly: true, hearth: true },
  // Every /api/admin/files* endpoint checks current_user.admin, so gating this on
  // manage_library would advertise a page whose every request answers 403.
  { title: 'File Manager', icon: <FolderOpenIcon />, href: '/files', private: true, adminOnly: true },
  { title: 'Settings', icon: <SettingsIcon />, href: '/settings', private: true },
  // Only where there is a trash (Settings → General), for whoever can put something in it.
  { title: 'Trash', icon: <DeleteOutlineIcon />, href: '/trash', private: true, trash: true },
]

// How the sidebar opens and closes. The drawer, the top bar and the page beside them
// all move with this, or they come apart on the way.
const drawerTiming = (theme, open) => ({
  easing: theme.transitions.easing.sharp,
  duration: open ? theme.transitions.duration.enteringScreen : theme.transitions.duration.leavingScreen,
})

const openedMixin = (theme) => ({
  width: drawerWidth,
  transition: theme.transitions.create('width', drawerTiming(theme, true)),
  overflowX: 'hidden',
  overflowY: 'hidden',
})

const closedMixin = (theme) => ({
  transition: theme.transitions.create('width', drawerTiming(theme, false)),
  overflowX: 'hidden',
  overflowY: 'hidden',
  width: minimizedDrawerWidth,
  [theme.breakpoints.up('sm')]: {
    width: minimizedDrawerWidth,
  },
})

const IconDrawer = styled(MuiDrawer, { shouldForwardProp: (prop) => prop !== 'open' })(({ theme, open }) => ({
  width: open ? drawerWidth : minimizedDrawerWidth,
  flexShrink: 0,
  whiteSpace: 'nowrap',
  boxSizing: 'border-box',
  ...(open && {
    ...openedMixin(theme),
    '& .MuiDrawer-paper': openedMixin(theme),
  }),
  ...(!open && {
    ...closedMixin(theme),
    '& .MuiDrawer-paper': closedMixin(theme),
  }),
}))

const AppBar = styled(MuiAppBar, {
  shouldForwardProp: (prop) => prop !== 'open',
})(({ theme, open }) => ({
  zIndex: theme.zIndex.drawer,
  [theme.breakpoints.up('sm')]: {
    zIndex: theme.zIndex.drawer + 1,
  },
  transition: theme.transitions.create(['width', 'margin'], drawerTiming(theme, open)),
  ...(open && {
    marginLeft: 0,
    width: '100%',
    [theme.breakpoints.up('sm')]: {
      width: `calc(100% - ${drawerWidth}px)`,
      marginLeft: drawerWidth,
    },
  }),
  ...(!open && {
    marginLeft: 0,
    width: '100%',
    [theme.breakpoints.up('sm')]: {
      width: `calc(100% - ${minimizedDrawerWidth}px)`,
      marginLeft: minimizedDrawerWidth,
    },
  }),
}))

function MainNavbar({
  authenticated,
  isAdmin,
  currentUser,
  // Someone signed in to a website for administrators only, who is a visitor here.
  account = null,
  permissions = [],
  can = () => false,
  accountRequestsWaiting = 0,
  latestRelease,
  loginAllowed,
  page,
  collapsed = false,
  searchable = false,
  searchPlaceholder = 'Search videos...',
  toolbar = true,
  // A page with nothing for the desktop top bar (no search, no buttons) can drop
  // it to give its content the height. Phones keep it for the menu button.
  hideTopBar = false,
  mainPadding = 3,
  children,
}) {
  const [logoHovered, setLogoHovered] = React.useState(false)
  const [mobileOpen, setMobileOpen] = React.useState(false)
  const [mobileSearchOpen, setMobileSearchOpen] = React.useState(false)
  const [mobileSearchKey, setMobileSearchKey] = React.useState(0)
  const [searchText, setSearchText] = React.useState()
  const [open, setOpen] = React.useState(!collapsed)

  const [featureAlertOpen, setFeatureAlertOpen] = React.useState(false)

  // Auto-open release notes on first visit when a new version is available
  React.useEffect(() => {
    if (!latestRelease?.version) return
    const cookieName = 'release_notes_seen_version'
    const seenVersion = document.cookie
      .split('; ')
      .find((c) => c.startsWith(cookieName + '='))
      ?.split('=')[1]
    if (seenVersion !== latestRelease.version) {
      setFeatureAlertOpen(true)
    }
  }, [latestRelease])

  const handleReleaseNotesClose = React.useCallback(() => {
    if (latestRelease?.version) {
      const expires = new Date()
      expires.setFullYear(expires.getFullYear() + 1)
      document.cookie = `release_notes_seen_version=${latestRelease.version}; expires=${expires.toUTCString()}; path=/; SameSite=Lax`
    }
    setFeatureAlertOpen(false)
  }, [latestRelease])

  const [alert, setAlert] = React.useState({ open: false })
  const [uploadTick, setUploadTick] = React.useState(0)

  // The first-time setup wizard. It opens by itself while its status is "pending"
  // (a new instance, or a restart from Settings), and otherwise from the card that
  // stands in for it in the sidebar.
  const setupState = useSetupState(Boolean(authenticated && isAdmin))
  const [setupOpen, setSetupOpen] = React.useState(false)
  const [setupInitial, setSetupInitial] = React.useState(null)
  const openSetup = React.useCallback(() => {
    setSetupInitial(getSetupState())
    setSetupOpen(true)
  }, [])
  React.useEffect(() => {
    if (setupState?.status === 'pending' && !setupOpen) openSetup()
  }, [setupState?.status, setupOpen, openSetup])
  const setupSteps = wizardSteps(setupState)
  const setupDone = setupSteps.filter((step) => (setupState?.done || []).includes(step.key)).length
  const showSetupCard = setupState?.status === 'in_progress' && !setupOpen
  const registerUploadCard = React.useContext(RegisterUploadCardContext)
  const registerImageUploadCard = React.useContext(RegisterImageUploadCardContext)
  const [folderSuggestions, setFolderSuggestions] = React.useState({})
  const [currentSuggestionFolder, setCurrentSuggestionFolder] = React.useState(null)
  const navigate = useNavigate()
  const location = useLocation()
  const theme = useTheme()
  const isMobile = useMediaQuery(theme.breakpoints.down('sm'))

  // The sidebar's contents keep their open layout until it has finished closing, so the
  // labels are covered as it narrows instead of the icons jumping to the middle first.
  const [contentsOpen, setContentsOpen] = React.useState(open)
  if (open && !contentsOpen) setContentsOpen(true)
  React.useEffect(() => {
    if (open) return undefined
    const timer = setTimeout(() => setContentsOpen(false), drawerTiming(theme, false).duration)
    return () => clearTimeout(timer)
  }, [open, theme])
  const effectiveOpen = isMobile ? true : contentsOpen

  // The page takes its new width at once and slides into place beside the sidebar.
  // Changing its width along the way would lay out every card again on each frame.
  const drawerRef = React.useRef(null)
  const mainRef = React.useRef(null)
  const slidOpen = React.useRef(open)
  React.useLayoutEffect(() => {
    if (slidOpen.current === open) return undefined
    slidOpen.current = open
    const paper = drawerRef.current?.querySelector('.MuiDrawer-paper')
    // No width: the phone layout, whose drawer lies over the page.
    const from = paper?.getBoundingClientRect().width
    if (!from || !mainRef.current?.animate) return undefined
    const offset = from - (open ? drawerWidth : minimizedDrawerWidth)
    // The drawer's own timing: one turned back halfway takes less time than usual.
    const drawerSlide = paper.getAnimations().find((animation) => animation.transitionProperty === 'width')
    const slide = mainRef.current.animate(
      [{ transform: `translateX(${offset}px)` }, { transform: 'translateX(0)' }],
      drawerSlide ? drawerSlide.effect.getTiming() : drawerTiming(theme, open),
    )
    return () => slide.cancel()
  }, [open, theme])

  // --- Folder selection state (shared with Dashboard) ---
  const [folders, setFolders] = React.useState(['All Videos'])

  // Initialise selectedFolder from URL ?category= or localStorage
  const initFolder = React.useMemo(() => {
    const params = new URLSearchParams(location.search)
    const cat = params.get('category')
    if (cat) return { value: cat, label: cat }
    return getSetting('folder') || { value: 'All Videos', label: 'All Videos' }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []) // run once on mount

  const [selectedFolder, setSelectedFolder] = React.useState(initFolder)

  const effectiveFolder = selectedFolder

  const handleFolderChange = React.useCallback((folder) => {
    setSetting('folder', folder)
    setSelectedFolder(folder)
  }, [])

  const handleFoldersLoaded = React.useCallback((folderList) => {
    setFolders(folderList)
  }, [])

  // --- Image folder selection state ---
  const [imageFolders, setImageFolders] = React.useState(['All Images'])
  const [selectedImageFolder, setSelectedImageFolder] = React.useState({ value: 'All Images', label: 'All Images' })
  const effectiveImageFolder = selectedImageFolder

  const handleImageFolderChange = React.useCallback((folder) => {
    setSelectedImageFolder(folder)
  }, [])

  const handleImageFoldersLoaded = React.useCallback((folderList) => {
    setImageFolders(folderList)
  }, [])

  const [uiConfig, setUiConfig] = React.useState(() => getSetting('ui_config') || {})

  React.useEffect(() => {
    const handleUiConfigUpdate = () => setUiConfig(getSetting('ui_config') || {})
    window.addEventListener('ui_config_updated', handleUiConfigUpdate)
    // On a browser's first visit the cache is empty until /api/config returns, and
    // pages the server must switch on (Live) would stay hidden until a reload.
    let active = true
    loadUiConfig()
      .then((config) => active && setUiConfig(config || {}))
      .catch(() => {})
    return () => {
      active = false
      window.removeEventListener('ui_config_updated', handleUiConfigUpdate)
    }
  }, [])

  const withProfile = React.useMemo(() => {
    if (!currentUser?.username) return allPages
    const insertAt = allPages.findIndex((p) => !p.key)
    const entry = {
      title: 'My Profile',
      icon: <PersonIcon />,
      href: `/profile/${currentUser.username}`,
      matchPage: '/profile',
      private: true,
    }
    return [...allPages.slice(0, insertAt), entry, ...allPages.slice(insertAt)]
  }, [currentUser?.username])

  const showTopBar = isMobile || !(hideTopBar || PAGES_WITHOUT_TOP_BAR.includes(page))

  // The account/admin group at the bottom of the list. The divider goes above
  // whichever of these renders first: My Profile only exists for a signed-in
  // account and File Manager only for an administrator, so pinning the divider
  // to a single entry would drop it for everyone else.
  const ACCOUNT_GROUP = ['/profile', '/hearth-shares', '/files', '/settings', '/trash']

  // Content pages appear in the order the administrator arranged them under
  // Settings → Sidebar, minus any dragged into its inactive zone. The account
  // group keeps its fixed place after them.
  const sidebarPages = React.useMemo(() => resolveSidebarPages(uiConfig), [uiConfig])
  // Live isn't listed to a visitor a private room keeps out. Without live streaming on
  // the server it stays for signed-in accounts, and says so, until it is hidden under
  // Settings → Sidebar; a signed-out visitor has no use for it, so it isn't listed to
  // them. With "only while someone is streaming" it comes and goes with the stream;
  // while it's on, it carries a LIVE badge.
  const liveOffered = uiConfig.live_streaming_enabled === true
  const liveStatus = useLiveStatus(liveOffered)
  const liveShown =
    (liveOffered || (uiConfig.live_streaming_enabled === false && authenticated)) &&
    liveStatus?.access !== false &&
    (uiConfig.live_only_while_streaming !== true || liveStatus?.live === true || page === '/live')
  const orderedPages = React.useMemo(() => {
    const content = sidebarPages
      .filter((entry) => entry.enabled)
      .filter((entry) => entry.key !== 'live' || liveShown)
      .filter((entry) => entry.key !== 'quick' || quickShareOn(uiConfig))
      // A signed-out visitor who followed a link here can't open the others.
      .filter((entry) => entry.key === 'quick' || authenticated || !visitorsHaveOwnPage(uiConfig))
      .map((entry) => withProfile.find((p) => p.key === entry.key))
      .filter(Boolean)
    return [...content, ...withProfile.filter((p) => !p.key)]
  }, [withProfile, sidebarPages, uiConfig, liveShown, authenticated])
  const liveNow = liveStatus?.live === true
  const loginLabel = account ? 'Your account' : 'Login'

  const allowedPages = orderedPages.filter((p) => {
    if (p.adminOnly && !isAdmin) return false
    if (p.perm && !can(p.perm)) return false
    if (p.hearth && uiConfig.hearth !== 'on') return false
    if (p.trash && (uiConfig.trash_days === 0 || !(isAdmin || can('delete_own') || can('delete_any')))) return false
    return true
  })

  const pages = allowedPages.filter((p) => (p.private && authenticated) || !p.private)
  const accountGroupStart = pages.findIndex((p) => ACCOUNT_GROUP.includes(p.matchPage || p.href))

  const handleDrawerToggle = () => {
    setMobileOpen(!mobileOpen)
  }

  const handleDrawerCollapse = () => {
    setOpen(!open)
    setSetting('drawerOpen', !open)
  }

  const handleLogout = async () => {
    try {
      await AuthService.logout()
      navigate('/login')
    } catch (err) {
      console.error(err)
    }
  }

  const memoizedHandleAlert = React.useCallback((alert) => {
    setAlert(alert)
  }, [])

  // Files picked in the wizard's "Upload from this computer" go through the same
  // upload cards a drop onto the page does.
  const handleSetupUpload = React.useCallback(
    (files) => openUploadDialogs(files, registerUploadCard?.current, registerImageUploadCard?.current),
    [registerUploadCard, registerImageUploadCard],
  )

  // Load pending folder suggestions on mount, for those who can act on them
  const canManageGames = can('manage_games')
  React.useEffect(() => {
    if (!canManageGames) return

    const loadPendingSuggestions = async () => {
      try {
        const res = await GameService.getFolderSuggestions()
        const suggestions = res.data
        if (Object.keys(suggestions).length > 0) {
          setFolderSuggestions(suggestions)
          setCurrentSuggestionFolder(Object.keys(suggestions)[0])
        }
      } catch (err) {
        // Ignore errors
      }
    }

    loadPendingSuggestions()
  }, [canManageGames])

  // Game scan complete handler
  const handleGameScanComplete = React.useCallback(async (data) => {
    setAlert({
      open: true,
      type: 'success',
      message: data.total > 0 ? `Game scan complete! Check remaining suggestions in My Videos.` : 'Game scan complete!',
    })

    if (!canManageGames) return
    await new Promise((resolve) => setTimeout(resolve, 500))

    try {
      const res = await GameService.getFolderSuggestions()
      const suggestions = res.data
      if (Object.keys(suggestions).length > 0) {
        setFolderSuggestions(suggestions)
        setCurrentSuggestionFolder(Object.keys(suggestions)[0])
      }
    } catch (err) {
      console.error('Error fetching folder suggestions:', err)
    }
  }, [canManageGames])

  const handleFolderSuggestionApplied = (folderName, gameName, videoCount) => {
    setAlert({
      open: true,
      type: 'success',
      message: `Linked ${videoCount} clips to ${gameName}`,
    })
    // Show next suggestion or close
    const remaining = { ...folderSuggestions }
    delete remaining[folderName]
    setFolderSuggestions(remaining)
    const nextFolder = Object.keys(remaining)[0]
    setCurrentSuggestionFolder(nextFolder || null)
  }

  const handleFolderSuggestionClose = () => {
    // Show next suggestion or close
    const remaining = { ...folderSuggestions }
    delete remaining[currentSuggestionFolder]
    setFolderSuggestions(remaining)
    const nextFolder = Object.keys(remaining)[0]
    setCurrentSuggestionFolder(nextFolder || null)
  }

  const drawer = (
    <Box
      sx={{
        display: 'flex',
        flexDirection: 'column',
        height: '100%',
        overflow: 'hidden',
        // At full width while the sidebar opens and closes over it. Less its border.
        width: !isMobile && effectiveOpen ? drawerWidth - 1 : '100%',
      }}
    >
      {/* ── Fixed header: logo ───────────────────────────────────────────────── */}
      <Box sx={{ flexShrink: 0 }}>
        <Toolbar
          sx={{
            '&.MuiToolbar-root': {
              pl: '13px',
              pr: '8px',
            },
          }}
          onMouseEnter={() => setLogoHovered(true)}
          onMouseLeave={() => setLogoHovered(false)}
        >
          <Box
            alt="fireshare logo"
            component="img"
            src={logo}
            height={42}
            onClick={() => navigate('/')}
            sx={{
              pr: effectiveOpen ? 2 : 0,
              cursor: 'pointer',
              flexShrink: 0,
              opacity: !effectiveOpen && logoHovered ? 0 : 1,
              transition: 'opacity 0.15s',
            }}
          />
          {effectiveOpen && (
            <>
              <Typography
                variant="div"
                noWrap
                onClick={() => navigate('/')}
                sx={{
                  cursor: 'pointer',
                  fontWeight: 700,
                  fontSize: 26,
                  color: 'inherit',
                  textDecoration: 'none',
                  flex: 1,
                }}
              >
                Fireshare
              </Typography>
              <IconButton
                onClick={handleDrawerCollapse}
                sx={{
                  flexShrink: 0,
                  opacity: logoHovered ? 1 : 0,
                  transition: 'opacity 0.15s',
                  display: { xs: 'none', sm: 'inline-flex' },
                }}
              >
                <ChevronLeftIcon />
              </IconButton>
            </>
          )}
          {!effectiveOpen && logoHovered && (
            <IconButton
              onClick={handleDrawerCollapse}
              sx={{
                position: 'absolute',
                left: 0,
                right: 0,
                top: 0,
                bottom: 0,
                width: '100%',
                borderRadius: 0,
                display: { xs: 'none', sm: 'flex' },
                alignItems: 'center',
                justifyContent: 'center',
                bgcolor: 'rgba(0,0,0,0.45)',
              }}
            >
              <ChevronRightIcon />
            </IconButton>
          )}
        </Toolbar>
        <Divider />
      </Box>

      {/* Outside the scrolling part, so it keeps the sidebar's full width and stays in view. */}
      {showSetupCard && (
        <SetupProgressCard
          open={effectiveOpen}
          doneCount={setupDone}
          total={setupSteps.length}
          onContinue={openSetup}
          onHide={() => saveSetupState({ status: 'dismissed' })}
        />
      )}

      {/* ── Scrollable middle: nav + folder + slider + uploads ───────────────── */}
      <Box
        sx={{
          flex: 1,
          minHeight: 0,
          overflowY: 'auto',
          overflowX: 'hidden',
        }}
      >
        <List sx={{ pt: 1 }}>
          {pages.map((p, index) => (
            <React.Fragment key={p.title}>
              {index > 0 && index === accountGroupStart && <Divider sx={{ mb: 1, width: '100%' }} />}
              <ListItem disablePadding sx={{ px: 1 }}>
                <ListItemButton
                  selected={page === (p.matchPage || p.href)}
                  onClick={() => navigate(p.href)}
                  sx={{
                    height: 42,
                    mb: index === pages.length - 1 ? 0 : 0.5,
                    // In the minimized rail there is no label to align to. The
                    // text node still flexes to fill even when clipped to zero
                    // width, which pushes the icon off to the left, so it is
                    // taken out of the flow and the icon is centred instead.
                    ...(!effectiveOpen && {
                      justifyContent: 'center',
                      px: 0,
                      '& .MuiListItemText-root': { display: 'none' },
                    }),
                  }}
                >
                  <ListItemIcon
                    sx={{ minWidth: effectiveOpen ? 34 : 0, position: 'relative', '& svg': { fontSize: 21 } }}
                  >
                    {p.icon}
                    {p.href === '/settings' && accountRequestsWaiting > 0 && (
                      <Box
                        component="span"
                        role="img"
                        aria-label="Someone is asking for an account"
                        title="Someone is asking for an account"
                        sx={{
                          position: 'absolute',
                          top: -3,
                          // On the icon's corner; the icon's column is wider while the sidebar is open.
                          ...(effectiveOpen ? { left: 16 } : { right: -5 }),
                          width: 8,
                          height: 8,
                          borderRadius: '50%',
                          bgcolor: '#FFB020',
                          boxShadow: '0 0 0 2px rgb(var(--fs-card))',
                        }}
                      />
                    )}
                    {p.key === 'live' && liveNow && !effectiveOpen && (
                      <Box
                        component="span"
                        aria-label="Live now"
                        sx={{
                          position: 'absolute',
                          top: -3,
                          right: -5,
                          width: 8,
                          height: 8,
                          borderRadius: '50%',
                          bgcolor: '#FF3B4E',
                          boxShadow: '0 0 0 2px rgb(var(--fs-card))',
                        }}
                      />
                    )}
                  </ListItemIcon>
                  <ListItemText
                    primary={p.title}
                    primaryTypographyProps={{
                      fontSize: 15,
                      fontWeight: 600,
                    }}
                  />
                  {p.key === 'live' && liveNow && effectiveOpen && (
                    <Box
                      component="span"
                      sx={{
                        ml: 1,
                        px: '7px',
                        py: '2px',
                        borderRadius: '5px',
                        bgcolor: '#E5243B',
                        color: '#fff',
                        fontSize: 11,
                        fontWeight: 800,
                        letterSpacing: '0.06em',
                        lineHeight: 1.4,
                      }}
                    >
                      LIVE
                    </Box>
                  )}
                </ListItemButton>
              </ListItem>
            </React.Fragment>
          ))}
        </List>
        <Divider />
        {/* A signed-in account without the upload permission has no more upload
            rights than a visitor, so it is handed the public upload path — which
            still appears only when public uploads are enabled. */}
        {uploadsAllowed(authenticated && can('upload')) && (
          <Box sx={{ px: 1, pt: effectiveOpen ? '14px' : 1, pb: 1, display: 'flex', flexDirection: 'column', gap: 1 }}>
            {effectiveOpen && <Box sx={UPLOAD_LABEL_SX}>Upload</Box>}
            {/* Videos and Images side by side (stacked when collapsed); a video's
                progress card spans the row below them. */}
            <Box
              sx={{
                display: 'grid',
                gridTemplateColumns: effectiveOpen ? 'repeat(2, minmax(0, 1fr))' : '40px',
                justifyContent: 'center',
                gap: 1,
              }}
            >
              <UploadCard
                ref={registerUploadCard}
                authenticated={authenticated && can('upload')}
                handleAlert={memoizedHandleAlert}
                mini={!effectiveOpen}
                onUploadComplete={() => setUploadTick((t) => t + 1)}
              />
              <ImageUploadCard
                ref={registerImageUploadCard}
                authenticated={authenticated && can('upload')}
                handleAlert={memoizedHandleAlert}
                mini={!effectiveOpen}
                onUploadComplete={() => setUploadTick((t) => t + 1)}
              />
            </Box>
            {effectiveOpen && (
              <Box sx={{ px: '4px', fontSize: 11, lineHeight: 1.4, color: 'rgb(var(--fs-faint))' }}>or drop files anywhere</Box>
            )}
          </Box>
        )}
      </Box>

      {/* ── Fixed footer: status indicators + logout + info boxes ────────────── */}
      <Box sx={{ flexShrink: 0 }}>
        <GameScanStatus open={effectiveOpen} onComplete={handleGameScanComplete} authenticated={authenticated} />
        <TranscodingStatus open={effectiveOpen} authenticated={authenticated} />
        <FolderSuggestionInline
          open={effectiveOpen}
          suggestion={currentSuggestionFolder ? folderSuggestions[currentSuggestionFolder] : null}
          folderName={currentSuggestionFolder}
          onApplied={handleFolderSuggestionApplied}
          onDismiss={handleFolderSuggestionClose}
        />
        <Divider />
        {authenticated ? (
          <LightTooltip arrow title={effectiveOpen ? '' : 'Logout'} placement="right">
            <Box
              onClick={handleLogout}
              sx={{
                display: 'flex',
                alignItems: 'center',
                gap: 1,
                mx: 1,
                my: 1,
                px: effectiveOpen ? 1.5 : 0,
                height: 40,
                border: '1px solid rgb(var(--fs-line) / 0.18)',
                borderRadius: '8px',
                cursor: 'pointer',
                justifyContent: effectiveOpen ? 'flex-start' : 'center',
                color: 'var(--fs-bad, rgba(255, 100, 100, 0.6))',
                '&:hover': {
                  backgroundColor: 'rgba(255, 80, 80, 0.08)',
                  borderColor: 'rgba(255, 100, 100, 0.35)',
                  color: 'var(--fs-bad, #FF6B6B)',
                },
                transition: 'color 0.15s, border-color 0.15s, background-color 0.15s',
              }}
            >
              <LogoutIcon sx={{ fontSize: 18, flexShrink: 0 }} />
              {effectiveOpen && (
                <Typography sx={{ fontSize: 13, fontWeight: 600, letterSpacing: '0.02em', userSelect: 'none' }}>
                  Logout
                </Typography>
              )}
            </Box>
          </LightTooltip>
        ) : loginAllowed === false && !account ? null : (
          <LightTooltip arrow title={effectiveOpen ? '' : loginLabel} placement="right">
            <Box
              onClick={() => navigate(account ? '/account' : '/login')}
              sx={{
                display: 'flex',
                alignItems: 'center',
                gap: 1,
                mx: 1,
                my: 1,
                px: effectiveOpen ? 1.5 : 0,
                height: 40,
                border: '1px solid rgb(var(--fs-line) / 0.18)',
                borderRadius: '8px',
                cursor: 'pointer',
                justifyContent: effectiveOpen ? 'flex-start' : 'center',
                color: 'rgb(var(--fs-accent-strong) / 0.7)',
                '&:hover': {
                  backgroundColor: 'rgb(var(--fs-accent-strong) / 0.08)',
                  borderColor: 'rgb(var(--fs-accent-strong) / 0.4)',
                  color: 'rgb(var(--fs-accent-strong))',
                },
                transition: 'color 0.15s, border-color 0.15s, background-color 0.15s',
              }}
            >
              {account ? (
                <PersonIcon sx={{ fontSize: 18, flexShrink: 0 }} />
              ) : (
                <LoginIcon sx={{ fontSize: 18, flexShrink: 0 }} />
              )}
              {effectiveOpen && (
                <Typography sx={{ fontSize: 13, fontWeight: 600, letterSpacing: '0.02em', userSelect: 'none' }}>
                  {loginLabel}
                </Typography>
              )}
            </Box>
          </LightTooltip>
        )}
        <DiskSpaceIndicator open={effectiveOpen} visible={authenticated} />
        <VersionBox open={effectiveOpen} releaseNotes={latestRelease} onUpdateClick={() => setFeatureAlertOpen(true)} />
      </Box>
    </Box>
  )
  return (
    <Box sx={{ display: 'flex', height: '100%', overflow: 'hidden' }}>
      {page !== '/login' && page !== '/request-account' && page !== '/watch' && showTopBar && (
        <AppBar
          position="fixed"
          className="dims"
          open={open}
          sx={{ backgroundColor: 'rgb(var(--fs-card) / 0.816)' }}
        >
          <Toolbar sx={{ backgroundColor: 'rgba(0,0,0,0)', gap: 1 }}>
            <IconButton
              color="inherit"
              aria-label="open drawer"
              edge="start"
              onClick={handleDrawerToggle}
              sx={{ mr: 2, display: { sm: 'none' } }}
            >
              <MenuIcon />
            </IconButton>
            <Box sx={{ display: 'flex', width: '100%', alignItems: 'center' }}>
              {/* Mobile: expanded search */}
              {isMobile && mobileSearchOpen && searchable && (
                <Box sx={{ flex: 1, minWidth: 0, mr: 1 }}>
                  <Search
                    key={mobileSearchKey}
                    placeholder={searchPlaceholder}
                    searchHandler={(value) => setSearchText(value)}
                    autoFocus
                  />
                </Box>
              )}
              {isMobile && mobileSearchOpen && (
                <IconButton
                  color="inherit"
                  size="small"
                  onClick={() => {
                    setMobileSearchOpen(false)
                    setSearchText('')
                    setMobileSearchKey((k) => k + 1)
                  }}
                  sx={{ flexShrink: 0 }}
                >
                  <CloseIcon />
                </IconButton>
              )}

              {/* Desktop: left spacer + centered search */}
              {!isMobile && <Box sx={{ flex: 1 }} />}
              {searchable && !isMobile && (
                <Box id="navbar-search-container" sx={{ width: 520, flexShrink: 1, minWidth: 0, mr: 1, ml: 2 }}>
                  <Search placeholder={searchPlaceholder} searchHandler={(value) => setSearchText(value)} />
                </Box>
              )}

              {/* Right controls — always in DOM so portal target stays valid */}
              <Box
                sx={{
                  flex: 1,
                  display: isMobile && mobileSearchOpen ? 'none' : 'flex',
                  justifyContent: 'flex-end',
                  alignItems: 'center',
                  gap: 1,
                }}
              >
                <Box id="navbar-toolbar-extra" />
                {searchable && isMobile && (
                  <IconButton
                    color="inherit"
                    size="small"
                    onClick={() => setMobileSearchOpen(true)}
                    sx={{
                      borderRadius: '8px',
                      height: '38px',
                      width: '38px',
                      border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.2)',
                      bgcolor: 'transparent',
                      color: 'rgb(var(--fs-text) / 0.8)',
                      '&:hover': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.4)', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)' },
                    }}
                  >
                    <SearchIcon fontSize="small" />
                  </IconButton>
                )}
              </Box>
            </Box>
          </Toolbar>
        </AppBar>
      )}
      {page !== '/login' && page !== '/request-account' && (
        <Box
          component="nav"
          sx={{ width: { sm: open ? drawerWidth : minimizedDrawerWidth }, flexShrink: { sm: 0 } }}
          aria-label="page navigation"
        >
          <Drawer
            variant="temporary"
            open={mobileOpen}
            onClose={handleDrawerToggle}
            ModalProps={{
              keepMounted: true, // Better open performance on mobile.
            }}
            sx={{
              display: { xs: 'block', sm: 'none' },
              '& .MuiDrawer-paper': {
                boxSizing: 'border-box',
                width: effectiveOpen ? drawerWidth : minimizedDrawerWidth,
                overflowY: 'hidden',
              },
            }}
          >
            {drawer}
          </Drawer>
          <IconDrawer
            ref={drawerRef}
            variant="permanent"
            PaperProps={{ className: 'dims' }}
            sx={{ display: { xs: 'none', sm: 'block' } }}
            open={open}
          >
            {drawer}
          </IconDrawer>
        </Box>
      )}
      <Box
        component="main"
        data-page={page}
        ref={mainRef}
        sx={{
          flexGrow: 1,
          minHeight: 0,
          // Horizontal padding is dropped on mobile for media/list pages so video cards
          // can sit edge-to-edge and fill the screen; forms keep their padding.
          px:
            page === '/watch' || page === '/image'
              ? 0
              : page === '/settings' || page === '/files'
                ? mainPadding
                : { xs: 0, sm: mainPadding },
          py: page !== '/watch' && page !== '/image' ? mainPadding : 0,
          width: { sm: `calc(100% - ${open ? drawerWidth : minimizedDrawerWidth}px)` },
          overflowX: 'hidden',
          overflowY: 'auto',
          ...(page === '/w' && {
            overflow: 'hidden',
          }),
        }}
      >
        {toolbar && page !== '/watch' && showTopBar && <Toolbar />}
        <SnackbarAlert
          severity={alert.type}
          open={alert.open}
          autoHideDuration={alert.autoHideDuration}
          setOpen={(open) => setAlert({ ...alert, open })}
        >
          {alert.message}
        </SnackbarAlert>
        {React.cloneElement(children, {
          authenticated,
          isAdmin,
          currentUser,
          permissions,
          can,
          searchText,
          cardSize: CARD_WIDTH,
          dateCards: uiConfig.home_date_cards,
          homeLayout: uiConfig.home_layout,
          selectedFolder: effectiveFolder,
          onFolderChange: handleFolderChange,
          onFoldersLoaded: handleFoldersLoaded,
          selectedImageFolder: effectiveImageFolder,
          onImageFolderChange: handleImageFolderChange,
          onImageFoldersLoaded: handleImageFoldersLoaded,
          showFolderDropdown: uiConfig.show_folder_dropdown === true,
          uploadTick,
        })}
      </Box>
      {/* Held back while the setup wizard is up, so a new admin never gets two dialogs at once. */}
      <ReleaseNotesDialog
        open={featureAlertOpen && !setupOpen}
        onClose={handleReleaseNotesClose}
        authenticated={authenticated}
      />
      {setupOpen && (
        <SetupWizardDialog
          open
          initialState={setupInitial}
          onClose={() => setSetupOpen(false)}
          onUploadFiles={handleSetupUpload}
          onFinish={(path) => {
            setSetupOpen(false)
            navigate(path || '/')
          }}
        />
      )}
    </Box>
  )
}

export default MainNavbar
