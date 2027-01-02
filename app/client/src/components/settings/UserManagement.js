import React from 'react'
import {
  Alert,
  Box,
  Button,
  ButtonBase,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  Divider,
  FormControlLabel,
  Menu,
  MenuItem,
  Stack,
  Switch,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from '@mui/material'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import { CopyToClipboard } from 'react-copy-to-clipboard'

import { UserService } from '../../services'
import SnackbarAlert from '../alert/SnackbarAlert'
import AccountRequests from './AccountRequests'
import PermissionPicker from './PermissionPicker'
import UserAvatar from '../user/UserAvatar'
import { dialogPaperSx, dialogTitleSx, inputSx, helperTextSx, switchLabelSx } from '../../common/modalStyles'
import { useHover } from '../../common/movingPicture'
import { useMobileFullScreenDialog } from '../../common/utils'
import {
  SettingsPage,
  SButton,
  IconBtn,
  Pill,
  Segmented,
  SearchInput,
  menuPaperSx,
  menuItemSx,
  monoSx,
  parseUtc,
  shortDate,
  relativeTime,
  SETTINGS_COLORS as C,
} from './SettingsUI'
import {
  BanIcon,
  CheckCircleIcon,
  ClockIcon,
  EyeIcon,
  FolderIcon,
  KeyIcon,
  LinkIcon,
  LockIcon,
  MoreIcon,
  ShieldCheckIcon,
  ShieldIcon,
  ShieldOffIcon,
  SlidersIcon,
  TrashIcon,
  UploadIcon,
  UserPlusIcon,
} from './settingsIcons'
import {
  DISPLAY_NAME_MAX,
  PASSWORD_MIN_LENGTH,
  USERNAME_MAX,
  USERNAME_MIN,
  displayNameError,
} from '../../common/constants'

/**
 * Setup links come back relative when DOMAIN is not configured on the server.
 * An admin has to paste this to someone, so make it absolute using the origin
 * they are already browsing.
 */
const absoluteUrl = (url) => (url && url.startsWith('/') ? `${window.location.origin}${url}` : url)

const PAGE_DESCRIPTION = "The people on this server, and what they're allowed to do."

const PROFILES_DESCRIPTION =
  'Another app made these for the people whose posts it saves here. Nobody can sign in to them, and they have no permissions. A setup link turns one into an account.'

const visuallyHidden = {
  position: 'absolute',
  width: '1px',
  height: '1px',
  overflow: 'hidden',
  clip: 'rect(0 0 0 0)',
  whiteSpace: 'nowrap',
}

// Where there's no room for columns, each person is a card: the name and menu, and the
// rest beneath, each with the heading of its column (data-label).
const tableWrapSx = { containerType: 'inline-size' }
const tableSx = {
  width: '100%',
  tableLayout: 'fixed',
  borderCollapse: 'separate',
  borderSpacing: 0,
  overflow: 'clip',
  border: `1px solid ${C.cardBorder}`,
  borderRadius: '14px',
  bgcolor: C.card,
  '& tbody tr:last-child > *': { borderBottom: 0 },
  '& tbody tr:hover > *': { bgcolor: 'rgb(var(--fs-line) / 0.03)' },
  '@container (max-width: 640px)': {
    '&, & tbody': { display: 'block' },
    '& thead': { display: 'none' },
    '& tbody tr': {
      display: 'grid',
      gridTemplateColumns: 'repeat(2, minmax(0, 1fr))',
      gap: '16px',
      position: 'relative',
      p: '18px 16px',
      borderBottom: `1px solid ${C.rowBorder}`,
    },
    '& tbody tr:last-child': { borderBottom: 0 },
    '& tbody tr > *, & tbody tr:hover > *': { display: 'block', p: 0, border: 0, bgcolor: 'transparent' },
    '& tbody tr > th, & tbody tr > [colspan]': { gridColumn: '1 / -1', pr: '44px' },
    '& tbody tr > [colspan]': { pr: 0 },
    '& tbody tr > [data-label]::before': {
      content: 'attr(data-label)',
      display: 'block',
      mb: '6px',
      fontSize: 12,
      fontWeight: 600,
      color: C.muted,
    },
    '& tbody tr > [data-menu]': { position: 'absolute', top: 18, right: 12 },
  },
}
const thSx = {
  p: '12px 20px',
  borderBottom: `1px solid ${C.rowBorder}`,
  bgcolor: 'rgb(var(--fs-line) / 0.03)',
  textAlign: 'left',
  fontSize: 12,
  fontWeight: 600,
  color: C.muted,
}
const tdSx = {
  p: '18px 20px',
  borderBottom: `1px solid ${C.rowBorder}`,
  verticalAlign: 'middle',
  textAlign: 'left',
  fontWeight: 400,
}
const subSx = {
  display: 'flex',
  alignItems: 'center',
  gap: '5px',
  mt: '3px',
  fontSize: 12.5,
  color: C.muted,
  whiteSpace: 'nowrap',
  '& svg': { width: 14, height: 14 },
}
const smallPillSx = { height: 20, px: '7px' }

const LIBRARY_ROLES = {
  curator: { label: 'Curator', Icon: FolderIcon },
  contributor: { label: 'Contributor', Icon: UploadIcon },
  uploader: { label: 'Uploader', Icon: UploadIcon },
  viewer: { label: 'Viewer', Icon: EyeIcon },
  none: { label: 'Basic', Icon: EyeIcon },
}
// Under it, what the account has beside the library.
const HEARTH_ROLES = { member: 'Hearth member', moderator: 'Hearth moderator', manager: 'Hearth manager' }
const LIVE_ROLES = { live_stream: 'Goes live', moderate_live_chat: 'Moderates live chat' }

const roleSx = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: '6px',
  height: 24,
  px: '9px',
  borderRadius: '7px',
  fontSize: 12.5,
  fontWeight: 600,
  color: C.soft,
  bgcolor: 'rgb(var(--fs-line) / 0.07)',
  whiteSpace: 'nowrap',
  '& svg': { width: 14, height: 14 },
}

function AccessCell({ user }) {
  if (user.admin) {
    return (
      <>
        <Box component="span" sx={{ ...roleSx, color: C.warn, bgcolor: 'rgba(255, 220, 72, 0.1)' }}>
          <ShieldIcon />
          Administrator
        </Box>
        {user.env_managed && (
          <Tooltip title="ADMIN_USERNAME and ADMIN_PASSWORD manage this account" placement="bottom-start">
            <Box sx={{ ...subSx, width: 'fit-content' }}>
              <LockIcon />
              Set by environment
            </Box>
          </Tooltip>
        )}
      </>
    )
  }
  const { library, hearth } = user.levels || {}
  const role = LIBRARY_ROLES[library]
  const { Icon, label } = role || { Icon: SlidersIcon, label: 'Custom' }
  const also = [
    hearth !== 'none' && (HEARTH_ROLES[hearth] || 'Custom in Hearth'),
    ...Object.entries(LIVE_ROLES).map(([key, text]) => user.permissions.includes(key) && text),
  ].filter(Boolean)
  return (
    <>
      <Box
        component="span"
        title={user.permissions_label}
        sx={
          role
            ? roleSx
            : { ...roleSx, bgcolor: 'transparent', border: '1px dashed rgb(var(--fs-line) / 0.3)', color: C.muted }
        }
      >
        <Icon />
        {label}
      </Box>
      {also.length > 0 && <Box sx={{ ...subSx, whiteSpace: 'normal' }}>{also.join(' · ')}</Box>}
    </>
  )
}

// What the account's uploads take up, against its limit when it has one. The bar
// turns amber from 90% and red when full, as the sidebar's disk indicator does.
function StorageCell({ user }) {
  const storage = user.storage
  if (!storage) return null
  const percent = storage.used_percent
  const barColor = percent == null || percent < 90 ? 'rgb(var(--fs-accent-strong))' : percent < 100 ? C.warn : C.danger
  return (
    <>
      <Box sx={{ fontSize: 13.5, color: C.soft, whiteSpace: 'nowrap' }}>
        {storage.used_pretty}
        {storage.limit_pretty && (
          <Box component="span" sx={{ color: C.muted }}>
            {' '}
            / {storage.limit_pretty}
          </Box>
        )}
      </Box>
      {storage.limit_pretty ? (
        <Box
          role="progressbar"
          aria-label={`Storage used by ${user.name || user.username}`}
          aria-valuenow={Math.min(100, Math.round(percent))}
          aria-valuemin={0}
          aria-valuemax={100}
          sx={{
            mt: '7px',
            height: 4,
            maxWidth: 110,
            borderRadius: 2,
            bgcolor: 'rgb(var(--fs-line) / 0.12)',
            overflow: 'hidden',
          }}
        >
          <Box sx={{ height: '100%', width: `${Math.min(100, percent)}%`, bgcolor: barColor }} />
        </Box>
      ) : (
        <Box sx={{ ...subSx, color: C.faint }}>No limit</Box>
      )}
    </>
  )
}

function SignInCell({ user }) {
  if (user.status === 'invited') {
    const expires = parseUtc(user.invite_expires_at)
    const expired = expires && expires.getTime() < Date.now()
    return (
      <>
        <Box sx={{ fontSize: 13.5, color: C.muted }}>Not yet</Box>
        {expires && (
          <Box sx={{ ...subSx, color: expired ? C.danger : C.warn }}>
            <ClockIcon />
            {expired ? 'Setup link expired' : `Expires ${shortDate(expires)}`}
          </Box>
        )}
      </>
    )
  }
  const when = relativeTime(user.last_login_at)
  return (
    <>
      <Box sx={{ fontSize: 13.5, color: user.disabled || !when ? C.muted : C.soft }}>{when || 'Never'}</Box>
      {user.mfa_enabled ? (
        <Box sx={{ ...subSx, color: C.soft }}>
          <ShieldCheckIcon />
          Two-factor on
        </Box>
      ) : (
        <Box sx={{ ...subSx, color: C.faint }}>
          <ShieldIcon />
          No two-factor
        </Box>
      )}
    </>
  )
}

const cutSx = { minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }

function UserIdentity({ user }) {
  const invited = user.status === 'invited'
  const name = user.name || user.username
  const [overName, hover] = useHover()
  return (
    <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center' }}>
      {invited ? (
        <Box
          sx={{
            width: 36,
            height: 36,
            borderRadius: '50%',
            display: 'grid',
            placeItems: 'center',
            flexShrink: 0,
            border: '1.5px dashed rgb(var(--fs-dim))',
            boxSizing: 'border-box',
            color: C.muted,
            fontSize: 13,
            fontWeight: 700,
          }}
        >
          {name.trim().charAt(0).toUpperCase()}
        </Box>
      ) : (
        <UserAvatar
          user={user}
          size={36}
          radius="50%"
          play={overName}
          sx={user.disabled ? { filter: 'grayscale(1)', opacity: 0.5 } : undefined}
        />
      )}
      <Box sx={{ minWidth: 0 }}>
        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', '& > :not(:first-of-type)': { flexShrink: 0 } }}>
          {invited ? (
            <Box component="span" title={name} sx={{ ...cutSx, fontSize: 14, fontWeight: 600 }}>
              {name}
            </Box>
          ) : (
            // A real anchor, so cmd-click and middle-click behave. A hidden profile
            // stays reachable by an administrator, so this never opens a 404.
            <Box
              component="a"
              href={`/profile/${encodeURIComponent(user.username)}`}
              target="_blank"
              rel="noopener noreferrer"
              title={name}
              {...hover}
              sx={{
                ...cutSx,
                fontSize: 14,
                fontWeight: 600,
                color: user.disabled ? C.muted : 'rgb(var(--fs-text))',
                textDecoration: 'none',
                '&:hover': { textDecoration: 'underline' },
              }}
            >
              {name}
            </Box>
          )}
          {user.is_self && (
            <Pill tone="blue" dot={false} sx={smallPillSx}>
              You
            </Pill>
          )}
          {invited && (
            <Pill tone="warn" sx={smallPillSx}>
              Invited
            </Pill>
          )}
          {user.disabled && (
            <Pill tone="red" sx={smallPillSx}>
              {user.profile_only ? 'Hidden' : 'Disabled'}
            </Pill>
          )}
        </Box>
        <Box sx={{ display: 'flex', gap: '7px', mt: '3px', fontSize: 12.5, color: user.disabled ? C.faint : C.muted }}>
          <Box component="span" sx={{ ...monoSx, ...cutSx, color: 'inherit' }}>
            @{user.username}
          </Box>
          {user.created_by && !user.profile_only && (
            <Box
              component="span"
              title={`What they post on ${user.created_by} goes under this account`}
              sx={{ flexShrink: 0, whiteSpace: 'nowrap' }}
            >
              · Linked to {user.created_by}
            </Box>
          )}
        </Box>
      </Box>
    </Box>
  )
}

function UserRow({ user, menuOpen, onMenu }) {
  const rowBg = menuOpen ? { bgcolor: 'rgb(var(--fs-line) / 0.04)' } : {}
  const name = user.name || user.username
  return (
    <tr>
      <Box component="th" scope="row" sx={{ ...tdSx, ...rowBg }}>
        <UserIdentity user={user} />
      </Box>
      <Box component="td" data-label="Access" sx={{ ...tdSx, ...rowBg }}>
        <AccessCell user={user} />
      </Box>
      <Box component="td" data-label="Storage" sx={{ ...tdSx, ...rowBg }}>
        <StorageCell user={user} />
      </Box>
      <Box component="td" data-label="Last signed in" sx={{ ...tdSx, ...rowBg }}>
        <SignInCell user={user} />
      </Box>
      <Box component="td" data-menu sx={{ ...tdSx, ...rowBg, pl: 0, textAlign: 'right' }}>
        <IconBtn
          aria-label={`More for ${name}`}
          aria-haspopup="menu"
          aria-expanded={menuOpen}
          onClick={(e) => onMenu(e.currentTarget)}
          sx={menuOpen ? { bgcolor: 'rgb(var(--fs-line) / 0.1)', color: 'rgb(var(--fs-text))' } : undefined}
        >
          <MoreIcon />
        </IconBtn>
      </Box>
    </tr>
  )
}

/** Profiles nobody signs in to, made by a service that saves people's videos here. */
/** Which of the page's two lists is shown: people who sign in, or profiles other apps made. */
function ListTabs({ value, onChange, options }) {
  return (
    <Box
      role="group"
      aria-label="List"
      sx={{ display: 'flex', gap: { xs: 2.5, sm: 3.5 }, borderBottom: `1px solid ${C.cardBorder}` }}
    >
      {options.map((opt) => {
        const on = opt.value === value
        return (
          <ButtonBase
            key={opt.value}
            aria-pressed={on}
            onClick={() => onChange(opt.value)}
            sx={{
              gap: '8px',
              pb: '12px',
              pt: '4px',
              mb: '-1px',
              borderBottom: `2px solid ${on ? 'rgb(var(--fs-accent-strong))' : 'transparent'}`,
              fontFamily: 'inherit',
              fontSize: 14.5,
              fontWeight: 600,
              whiteSpace: 'nowrap',
              color: on ? 'rgb(var(--fs-text))' : C.muted,
              '&:hover': { color: 'rgb(var(--fs-text))' },
              '&.Mui-focusVisible': { outline: `2px solid ${C.link}`, outlineOffset: 2, borderRadius: '4px' },
            }}
          >
            {opt.label}
            <Box component="span" sx={{ fontWeight: 500, color: on ? 'rgb(var(--fs-pale))' : 'inherit' }}>
              {opt.count}
            </Box>
          </ButtonBase>
        )
      })}
    </Box>
  )
}

function ProfileTable({ profiles, empty, openId, onMenu }) {
  return (
    <Box sx={tableWrapSx}>
      <Box component="table" sx={tableSx}>
        <thead>
          <tr>
            <Box component="th" scope="col" sx={{ ...thSx, width: '40%' }}>
              Profile
            </Box>
            <Box component="th" scope="col" sx={{ ...thSx, width: '18%' }}>
              Created by
            </Box>
            <Box component="th" scope="col" sx={{ ...thSx, width: '18%' }}>
              Storage
            </Box>
            <Box component="th" scope="col" sx={{ ...thSx, width: '15%' }}>
              Added
            </Box>
            <Box component="th" scope="col" sx={{ ...thSx, width: '9%', position: 'relative' }}>
              <Box component="span" sx={visuallyHidden}>
                Actions
              </Box>
            </Box>
          </tr>
        </thead>
        <tbody>
          {profiles.map((u) => (
            <tr key={u.id}>
              <Box component="th" scope="row" sx={tdSx}>
                <UserIdentity user={u} />
              </Box>
              <Box component="td" data-label="Created by" sx={{ ...tdSx, fontSize: 13.5, color: C.soft }}>
                {u.created_by || 'Another app'}
              </Box>
              <Box component="td" data-label="Storage" sx={tdSx}>
                <StorageCell user={u} />
              </Box>
              <Box component="td" data-label="Added" sx={{ ...tdSx, fontSize: 13.5, color: C.soft }}>
                {u.created_at ? shortDate(parseUtc(u.created_at)) : ''}
              </Box>
              <Box component="td" data-menu sx={{ ...tdSx, pl: 0, textAlign: 'right' }}>
                <IconBtn
                  aria-label={`More for ${u.name || u.username}`}
                  aria-haspopup="menu"
                  aria-expanded={openId === u.id}
                  onClick={(e) => onMenu(e.currentTarget, u)}
                >
                  <MoreIcon />
                </IconBtn>
              </Box>
            </tr>
          ))}
          {profiles.length === 0 && (
            <tr>
              <Box
                component="td"
                colSpan={5}
                sx={{ ...tdSx, py: '28px', textAlign: 'center', color: C.muted, fontSize: 13.5 }}
              >
                {empty}
              </Box>
            </tr>
          )}
        </tbody>
      </Box>
    </Box>
  )
}

/** Copyable one-time setup link, shown after creating a user or reissuing an invite. */
const InviteLinkBlock = ({ url, onCopied }) => (
  <Box
    sx={{
      p: 1.5,
      border: '1px solid rgb(var(--fs-outline))',
      borderLeft: '3px solid #FFDC48',
      borderRadius: '8px',
      bgcolor: 'rgb(var(--fs-raised) / 0.5)',
    }}
  >
    <Typography sx={{ fontSize: 12.5, color: 'rgb(var(--fs-muted))', mb: 1 }}>
      Send this link to the new user. It works once and expires in 7 days. Fireshare cannot show it again — reissue a
      new link if it gets lost.
    </Typography>
    <Stack direction="row" spacing={1} alignItems="center">
      <TextField
        value={url}
        size="small"
        fullWidth
        InputProps={{ readOnly: true, sx: { fontFamily: 'monospace', fontSize: 12 } }}
        sx={inputSx}
        onFocus={(e) => e.target.select()}
      />
      <CopyToClipboard text={url}>
        <Button size="small" variant="contained" startIcon={<ContentCopyIcon />} onClick={onCopied}>
          Copy
        </Button>
      </CopyToClipboard>
    </Stack>
  </Box>
)

/** onRequestsLoaded: told how many people are waiting for an account. */
const UserManagement = ({ onRequestsLoaded }) => {
  const mobileFullScreen = useMobileFullScreenDialog()

  const [loading, setLoading] = React.useState(true)
  const [users, setUsers] = React.useState([])
  // What can be given to an account: the permissions, their groups, and levels of them.
  const [access, setAccess] = React.useState({ permissions: [], groups: [], levels: {} })
  const [alert, setAlert] = React.useState({ open: false })

  const [menuAnchor, setMenuAnchor] = React.useState(null)
  const [menuUser, setMenuUser] = React.useState(null)

  const [addOpen, setAddOpen] = React.useState(false)
  const [editUser, setEditUser] = React.useState(null)
  const [passwordUser, setPasswordUser] = React.useState(null)
  const [deleteUser, setDeleteUser] = React.useState(null)
  // The address whose accounts are all to be disabled.
  const [disableFrom, setDisableFrom] = React.useState(null)
  const [inviteUrl, setInviteUrl] = React.useState(null)
  const [busy, setBusy] = React.useState(false)

  // Add-user form
  const [form, setForm] = React.useState({
    username: '',
    displayName: '',
    admin: false,
    permissions: [],
    mode: 'invite',
    password: '',
    requireChange: true,
  })
  // The limit accounts get when none is set on them ("5.0 GB"), or null for none.
  const [defaultStorageLimit, setDefaultStorageLimit] = React.useState(null)
  const [newPassword, setNewPassword] = React.useState('')
  const [requireChange, setRequireChange] = React.useState(true)

  const [accountRequests, setAccountRequests] = React.useState([])
  // What an administrator starts from when approving one.
  const [defaultPermissions, setDefaultPermissions] = React.useState([])

  const load = React.useCallback(async () => {
    setLoading(true)
    try {
      const asked = (await UserService.listAccountRequests()).data
      const requests = asked.requests || []
      setAccountRequests(requests)
      setDefaultPermissions(asked.default_permissions || [])
      onRequestsLoaded?.(requests.length)
      const { data } = await UserService.listUsers()
      setUsers(data.users || [])
      setAccess({ permissions: data.permissions || [], groups: data.groups || [], levels: data.levels || {} })
      setDefaultStorageLimit(data.default_storage_limit_pretty || null)
    } catch (err) {
      setAlert({ open: true, type: 'error', message: 'Could not load the user list.' })
    }
    setLoading(false)
  }, [onRequestsLoaded])

  React.useEffect(() => {
    load()
  }, [load])

  const fail = (err, fallback) =>
    setAlert({ open: true, type: 'error', message: err.response?.data?.error || fallback })

  const enabledAdmins = users.filter((u) => u.admin && !u.disabled).length

  /** Why an action is unavailable, or null when it is allowed. */
  const blockedReason = (user, action) => {
    if (user.is_self && ['disable', 'delete', 'demote'].includes(action)) {
      return 'You cannot do this to your own account.'
    }
    if (user.env_managed && ['delete', 'demote'].includes(action)) {
      return 'This account is managed by ADMIN_USERNAME / ADMIN_PASSWORD and would be restored on the next restart.'
    }
    if (user.admin && enabledAdmins <= 1 && ['disable', 'delete', 'demote'].includes(action)) {
      return 'This is the only administrator. Promote someone else first.'
    }
    return null
  }

  const openAdd = () => {
    const contributor = access.levels.library?.find((l) => l.key === 'contributor')
    setForm({
      username: '',
      displayName: '',
      admin: false,
      permissions: contributor ? [...contributor.permissions] : [],
      mode: 'invite',
      password: '',
      requireChange: true,
    })
    setInviteUrl(null)
    setAddOpen(true)
  }

  const addNameTooShort = form.username.length > 0 && form.username.trim().length < USERNAME_MIN
  const addDisplayNameProblem = displayNameError(form.displayName)

  const createUser = async () => {
    setBusy(true)
    try {
      const payload = {
        username: form.username.trim(),
        display_name: form.displayName.trim() || null,
        admin: form.admin,
        permissions: form.admin ? [] : form.permissions,
      }
      if (form.mode === 'invite') payload.invite = true
      else {
        payload.password = form.password
        payload.require_password_change = form.requireChange
      }
      const { data } = await UserService.createUser(payload)
      await load()
      if (data.invite_url) {
        setInviteUrl(absoluteUrl(data.invite_url))
        setAlert({ open: true, type: 'success', message: `${payload.username} created. Copy their setup link.` })
      } else {
        setAddOpen(false)
        setAlert({ open: true, type: 'success', message: `${payload.username} created.` })
      }
    } catch (err) {
      fail(err, 'Could not create that user.')
    }
    setBusy(false)
  }

  // The storage limit the edit dialog holds, as the server takes it: null for the
  // default, 0 for no limit, else a number of GB. undefined when it isn't a size.
  const editedStorageLimit = (u) => {
    if (u.storageMode === 'default') return null
    if (u.storageMode === 'unlimited') return 0
    const gb = Number(u.storageGb)
    return u.storageGb !== '' && Number.isFinite(gb) && gb > 0 ? gb : undefined
  }

  const saveEdit = async () => {
    setBusy(true)
    try {
      await UserService.updateUser(editUser.id, {
        admin: editUser.admin,
        permissions: editUser.admin ? [] : editUser.permissions,
        display_name: editUser.display_name,
        storage_limit_gb: editedStorageLimit(editUser),
      })
      setEditUser(null)
      await load()
      setAlert({ open: true, type: 'success', message: 'Account updated.' })
    } catch (err) {
      fail(err, 'Could not update that user.')
    }
    setBusy(false)
  }

  const disabledMessage = (user, disabled) => {
    if (user.profile_only) return disabled ? `${user.name}'s profile is hidden.` : `${user.name}'s profile is shown again.`
    const still = user.created_by ? ` What they post on ${user.created_by} still goes under this account.` : ''
    return disabled
      ? `${user.username} is disabled and has been signed out.${still}`
      : `${user.username} can sign in again.`
  }

  const setDisabled = async (user, disabled) => {
    try {
      await UserService.updateUser(user.id, { disabled })
      await load()
      setAlert({
        open: true,
        type: disabled ? 'warning' : 'success',
        message: disabledMessage(user, disabled),
      })
    } catch (err) {
      fail(err, 'Could not change that account.')
    }
  }

  const submitPassword = async () => {
    setBusy(true)
    try {
      await UserService.setUserPassword(passwordUser.id, newPassword, requireChange)
      setPasswordUser(null)
      setNewPassword('')
      await load()
      setAlert({ open: true, type: 'success', message: 'Password set.' })
    } catch (err) {
      fail(err, 'Could not set that password.')
    }
    setBusy(false)
  }

  const reissueInvite = async (user) => {
    try {
      const { data } = await UserService.createInvite(user.id)
      await load()
      setInviteUrl(absoluteUrl(data.invite_url))
      setAddOpen(true) // reuse the dialog purely to surface the link
      setForm((f) => ({ ...f, username: user.username }))
    } catch (err) {
      fail(err, 'Could not create a setup link.')
    }
  }

  const clearMfa = async (user) => {
    try {
      await UserService.disableUserMfa(user.id)
      await load()
      setAlert({ open: true, type: 'success', message: `Two-factor cleared for ${user.username}.` })
    } catch (err) {
      fail(err, 'Could not clear two-factor.')
    }
  }

  const confirmDelete = async () => {
    setBusy(true)
    try {
      const { data } = await UserService.deleteUser(deleteUser.id)
      const n = data.unattributed_media || 0
      const what = deleteUser.profile_only ? 'Profile' : 'Account'
      setDeleteUser(null)
      await load()
      setAlert({
        open: true,
        type: 'success',
        message: n
          ? `${what} deleted. ${n} item${n === 1 ? '' : 's'} kept in the library without an uploader.`
          : `${what} deleted.`,
      })
    } catch (err) {
      fail(err, 'Could not delete that account.')
    }
    setBusy(false)
  }

  const sameAddress = (ip) => users.filter((u) => ip && u.signup_ip === ip && !u.admin && !u.disabled)

  const confirmDisableFrom = async () => {
    setBusy(true)
    try {
      const { data } = await UserService.disableSignupsFrom(disableFrom)
      const n = data.disabled.length
      setDisableFrom(null)
      await load()
      setAlert({ open: true, type: 'warning', message: `${n} account${n === 1 ? ' is' : 's are'} disabled and signed out.` })
    } catch (err) {
      fail(err, 'Could not disable those accounts.')
    }
    setBusy(false)
  }

  const closeMenu = () => {
    setMenuAnchor(null)
    setMenuUser(null)
  }

  const MenuAction = ({ action, icon, label, onClick, danger }) => {
    const reason = menuUser ? blockedReason(menuUser, action) : null
    const item = (
      <MenuItem
        disabled={Boolean(reason)}
        onClick={() => {
          closeMenu()
          onClick()
        }}
        sx={menuItemSx(danger)}
      >
        {icon}
        {label}
      </MenuItem>
    )
    // A disabled MenuItem swallows pointer events, so the tooltip needs a wrapper.
    return reason ? (
      <Tooltip title={reason} placement="left">
        <Box>{item}</Box>
      </Tooltip>
    ) : (
      item
    )
  }

  const [query, setQuery] = React.useState('')
  const [filter, setFilter] = React.useState('all')
  const [list, setList] = React.useState('accounts')

  // Profiles nobody signs in to have a list of their own.
  const accounts = users.filter((u) => !u.profile_only)
  const profiles = users.filter((u) => u.profile_only)
  const counts = {
    all: accounts.length,
    admins: accounts.filter((u) => u.admin).length,
    invited: accounts.filter((u) => u.status === 'invited').length,
    disabled: accounts.filter((u) => u.disabled).length,
  }
  const onProfiles = list === 'profiles' && profiles.length > 0
  const needle = query.trim().toLowerCase()
  const matches = (u) => [u.name, u.display_name, u.username].some((v) => v && v.toLowerCase().includes(needle))
  const shownProfiles = profiles.filter(matches)
  const shown = accounts.filter((u) => {
    if (filter === 'admins' && !u.admin) return false
    if (filter === 'invited' && u.status !== 'invited') return false
    if (filter === 'disabled' && !u.disabled) return false
    return matches(u)
  })

  const addButton = (
    <SButton variant="primary" startIcon={<UserPlusIcon />} onClick={openAdd}>
      Add user
    </SButton>
  )

  if (loading) {
    return (
      <SettingsPage title="Users" description={PAGE_DESCRIPTION} action={addButton}>
        <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}>
          <CircularProgress size={28} />
        </Box>
      </SettingsPage>
    )
  }

  return (
    <SettingsPage title="Users" description={PAGE_DESCRIPTION} action={addButton}>
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert({ ...alert, open })}>
        {alert.message}
      </SnackbarAlert>

      <AccountRequests
        requests={accountRequests}
        defaultPermissions={defaultPermissions}
        access={access}
        onAnswered={(message) => {
          setAlert({ open: true, type: 'success', message })
          load()
        }}
        onError={(err, fallback) => {
          fail(err, fallback)
          load()
        }}
      />

      {profiles.length > 0 && (
        <ListTabs
          value={onProfiles ? 'profiles' : 'accounts'}
          onChange={setList}
          options={[
            { value: 'accounts', label: 'Accounts', count: accounts.length },
            { value: 'profiles', label: 'Profiles from integrations', count: profiles.length },
          ]}
        />
      )}

      <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2.5 }}>
        <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
          <SearchInput
            aria-label={onProfiles ? 'Search profiles' : 'Search users'}
            placeholder="Search by name or username"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            sx={{ flex: '1 1 220px' }}
          />
          {!onProfiles && (
            <Box
              sx={{
                maxWidth: '100%',
                overflowX: 'auto',
                scrollbarWidth: 'none',
                '&::-webkit-scrollbar': { display: 'none' },
              }}
            >
              <Segmented
                label="Show"
                value={filter}
                onChange={setFilter}
                options={[
                  { value: 'all', label: 'All', count: counts.all },
                  { value: 'admins', label: 'Admins', count: counts.admins },
                  { value: 'invited', label: 'Invited', count: counts.invited },
                  { value: 'disabled', label: 'Disabled', count: counts.disabled },
                ]}
              />
            </Box>
          )}
        </Box>

        {onProfiles ? (
          <>
            <Typography sx={{ maxWidth: 620, fontSize: 13.5, lineHeight: 1.55, color: C.muted }}>
              {PROFILES_DESCRIPTION}
            </Typography>
            <ProfileTable
              profiles={shownProfiles}
              empty={`No profile matches “${query.trim()}”.`}
              openId={menuAnchor ? menuUser?.id : null}
              onMenu={(anchor, u) => {
                setMenuAnchor(anchor)
                setMenuUser(u)
              }}
            />
          </>
        ) : (
            <Box sx={tableWrapSx}>
              <Box component="table" sx={tableSx}>
                <thead>
                  <tr>
                    <Box component="th" scope="col" sx={{ ...thSx, width: '37%' }}>
                      User
                    </Box>
                    <Box component="th" scope="col" sx={{ ...thSx, width: '20%' }}>
                      Access
                    </Box>
                    <Box component="th" scope="col" sx={{ ...thSx, width: '15%' }}>
                      Storage
                    </Box>
                    <Box component="th" scope="col" sx={{ ...thSx, width: '19%' }}>
                      Last signed in
                    </Box>
                    <Box
                      component="th"
                      scope="col"
                      sx={{ ...thSx, width: '9%', textAlign: 'right', position: 'relative' }}
                    >
                      <Box component="span" sx={visuallyHidden}>
                        Actions
                      </Box>
                    </Box>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((u) => (
                    <UserRow
                      key={u.id}
                      user={u}
                      menuOpen={menuUser?.id === u.id && Boolean(menuAnchor)}
                      onMenu={(anchor) => {
                        setMenuAnchor(anchor)
                        setMenuUser(u)
                      }}
                    />
                  ))}
                  {shown.length === 0 && (
                    <tr>
                      <Box
                        component="td"
                        colSpan={5}
                        sx={{ ...tdSx, py: '28px', textAlign: 'center', color: C.muted, fontSize: 13.5 }}
                      >
                        {needle ? `No one matches “${query.trim()}”.` : 'No one here.'}
                      </Box>
                    </tr>
                  )}
                </tbody>
              </Box>
            </Box>
        )}
      </Box>

      {!onProfiles && (
        <Box component="details" sx={{ border: `1px solid ${C.cardBorder}`, borderRadius: '12px', p: '12px 16px' }}>
          <Box component="summary" sx={{ fontSize: 13.5, fontWeight: 600, color: 'rgb(var(--fs-soft))', cursor: 'pointer' }}>
            What can each access level do?
          </Box>
          <Box
            sx={{
              display: 'grid',
              gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, minmax(0, 1fr))' },
              gap: '12px 24px',
              mt: 1.5,
              fontSize: 13,
              lineHeight: 1.5,
              color: C.muted,
              '& strong': { color: 'rgb(var(--fs-text))', fontWeight: 600 },
            }}
          >
            <div>
              <strong>Basic</strong> · sees what is public, and can comment and react.
            </div>
            <div>
              <strong>Hearth member</strong> · reads and writes in rooms, talks, shares their screen and sends private messages.
            </div>
            <div>
              <strong>Viewer</strong> · also sees private media.
            </div>
            <div>
              <strong>Hearth moderator</strong> · also deletes and pins messages, times out, bans, and removes people from voice.
            </div>
            <div>
              <strong>Uploader</strong> · uploads, and edits and deletes their own. Doesn't see private media.
            </div>
            <div>
              <strong>Hearth manager</strong> · also manages rooms, Hearth's limits and invites.
            </div>
            <div>
              <strong>Contributor</strong> · sees private media, uploads, edits their own, and manages tags.
            </div>
            <div>
              <Box component="strong" sx={{ color: `${C.warn} !important` }}>
                Administrator
              </Box>{' '}
              · can change anything, including these settings.
            </div>
            <div>
              <strong>Curator</strong> · also edits anyone's media and looks after games and the library.
            </div>
          </Box>
        </Box>
      )}

      <Menu
        anchorEl={menuAnchor}
        open={Boolean(menuAnchor)}
        onClose={closeMenu}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        slotProps={{ paper: { sx: menuPaperSx } }}
      >
        {/* A profile has no access to change until its person can sign in. */}
        {!menuUser?.profile_only && [
            <MenuAction
              key="edit"
              action="edit"
              icon={<SlidersIcon />}
              label="Access and storage"
              onClick={() =>
                menuUser &&
                setEditUser({
                  ...menuUser,
                  storageMode: menuUser.storage?.limit_source || 'default',
                  storageGb: menuUser.storage?.limit_gb ? String(menuUser.storage.limit_gb) : '',
                })
              }
            />,
            <MenuAction
              key="password"
              action="password"
              icon={<KeyIcon />}
              label="Set a password"
              onClick={() => {
                setPasswordUser(menuUser)
                setNewPassword('')
                setRequireChange(true)
              }}
            />,
        ]}
        <MenuAction
          action="invite"
          icon={<LinkIcon />}
          label="Create setup link"
          onClick={() => reissueInvite(menuUser)}
        />
        {menuUser?.mfa_enabled && (
          <MenuAction
            action="mfa"
            icon={<ShieldOffIcon />}
            label="Turn off two-factor"
            onClick={() => clearMfa(menuUser)}
          />
        )}
        <Divider />
        {menuUser?.disabled ? (
          <MenuAction
            action="enable"
            icon={<CheckCircleIcon />}
            label={menuUser.profile_only ? 'Show profile' : 'Enable account'}
            onClick={() => setDisabled(menuUser, false)}
          />
        ) : (
          <MenuAction
            action="disable"
            icon={<BanIcon />}
            label={menuUser?.profile_only ? 'Hide profile' : 'Disable account'}
            onClick={() => setDisabled(menuUser, true)}
          />
        )}
        {sameAddress(menuUser?.signup_ip).length > 1 && (
          <MenuAction
            action="address"
            icon={<BanIcon />}
            label={`Disable all ${sameAddress(menuUser.signup_ip).length} from this address…`}
            onClick={() => setDisableFrom(menuUser.signup_ip)}
          />
        )}
        <MenuAction
          action="delete"
          icon={<TrashIcon />}
          label={menuUser?.profile_only ? 'Delete profile…' : 'Delete account…'}
          danger
          onClick={() => setDeleteUser(menuUser)}
        />
      </Menu>

      {/* ---------- Add user ---------- */}
      <Dialog open={addOpen} onClose={() => setAddOpen(false)} fullWidth maxWidth="sm" {...mobileFullScreen}>
        <DialogTitle sx={dialogTitleSx}>{inviteUrl ? 'Setup link' : 'Add user'}</DialogTitle>
        <DialogContent>
          {inviteUrl ? (
            <Stack spacing={2} sx={{ mt: 1 }}>
              <InviteLinkBlock
                url={inviteUrl}
                onCopied={() => setAlert({ open: true, type: 'info', message: 'Setup link copied' })}
              />
            </Stack>
          ) : (
            <Stack spacing={2.5} sx={{ mt: 1 }}>
              <TextField
                label="Username"
                value={form.username}
                onChange={(e) => setForm((f) => ({ ...f, username: e.target.value }))}
                autoFocus
                inputProps={{ maxLength: USERNAME_MAX }}
                error={addNameTooShort}
                fullWidth
                sx={inputSx}
                helperText="5 to 20 letters, numbers, dots, dashes, and underscores. This appears in their profile URL."
                FormHelperTextProps={{ sx: helperTextSx }}
              />
              <TextField
                label="Display name (optional)"
                value={form.displayName}
                onChange={(e) => setForm((f) => ({ ...f, displayName: e.target.value }))}
                inputProps={{ maxLength: DISPLAY_NAME_MAX }}
                error={Boolean(addDisplayNameProblem)}
                helperText={addDisplayNameProblem}
                FormHelperTextProps={{ sx: helperTextSx }}
                fullWidth
                sx={inputSx}
              />

              <Box>
                <Typography sx={{ fontSize: 12.5, fontWeight: 700, color: 'rgb(var(--fs-muted))', mb: 1 }}>ACCESS</Typography>
                <FormControlLabel
                  control={
                    <Switch
                      checked={form.admin}
                      onChange={(e) => setForm((f) => ({ ...f, admin: e.target.checked }))}
                    />
                  }
                  label={<Typography sx={{ fontSize: 13.5, ...switchLabelSx }}>Administrator</Typography>}
                  // The theme's switch has none of the padding MUI's margin makes up for.
                  sx={{ ml: 0, mb: 1 }}
                />

                {form.admin ? (
                  <Alert severity="warning" sx={{ fontSize: 12.5 }}>
                    Administrators can do everything, including changing server settings and managing other users.
                  </Alert>
                ) : (
                  <PermissionPicker
                    access={access}
                    value={form.permissions}
                    onChange={(permissions) => setForm((f) => ({ ...f, permissions }))}
                  />
                )}
              </Box>

              <Box>
                <Typography sx={{ fontSize: 12.5, fontWeight: 700, color: 'rgb(var(--fs-muted))', mb: 1 }}>PASSWORD</Typography>
                <ToggleButtonGroup
                  size="small"
                  exclusive
                  value={form.mode}
                  onChange={(_, v) => v && setForm((f) => ({ ...f, mode: v }))}
                  sx={{ mb: 1.5 }}
                >
                  <ToggleButton value="invite">Send a setup link</ToggleButton>
                  <ToggleButton value="password">Set one now</ToggleButton>
                </ToggleButtonGroup>

                {form.mode === 'invite' ? (
                  <Typography sx={{ fontSize: 12.5, color: 'rgb(var(--fs-muted))' }}>
                    Fireshare generates a one-time link for you to pass on. You never see their password.
                  </Typography>
                ) : (
                  <Stack spacing={1.5}>
                    <TextField
                      type="password"
                      label="Initial password"
                      value={form.password}
                      onChange={(e) => setForm((f) => ({ ...f, password: e.target.value }))}
                      fullWidth
                      sx={inputSx}
                      helperText={`At least ${PASSWORD_MIN_LENGTH} characters.`}
                      FormHelperTextProps={{ sx: helperTextSx }}
                    />
                    <FormControlLabel
                      control={
                        <Switch
                          checked={form.requireChange}
                          onChange={(e) => setForm((f) => ({ ...f, requireChange: e.target.checked }))}
                        />
                      }
                      label={
                        <Typography sx={{ fontSize: 12.5, ...switchLabelSx }}>
                          Make them choose a new password at first sign-in
                        </Typography>
                      }
                    />
                  </Stack>
                )}
              </Box>
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          {inviteUrl ? (
            <Button
              onClick={() => {
                setAddOpen(false)
                setInviteUrl(null)
              }}
              variant="contained"
            >
              Done
            </Button>
          ) : (
            <>
              <Button onClick={() => setAddOpen(false)} sx={{ color: 'rgb(var(--fs-muted))' }}>
                Cancel
              </Button>
              <Button
                onClick={createUser}
                variant="contained"
                disabled={
                  busy ||
                  form.username.trim().length < USERNAME_MIN ||
                  Boolean(addDisplayNameProblem) ||
                  (form.mode === 'password' && form.password.length < PASSWORD_MIN_LENGTH)
                }
              >
                {busy ? 'Creating…' : 'Create user'}
              </Button>
            </>
          )}
        </DialogActions>
      </Dialog>

      {/* ---------- Change access ---------- */}
      <Dialog
        open={Boolean(editUser)}
        onClose={() => setEditUser(null)}
        fullWidth
        maxWidth="sm"
        PaperProps={{ sx: dialogPaperSx }}
      >
        <DialogTitle sx={dialogTitleSx}>Access and storage for @{editUser?.username}</DialogTitle>
        <DialogContent>
          {editUser && (
            <Stack spacing={2.5} sx={{ mt: 1 }}>
              <FormControlLabel
                control={
                  <Switch
                    checked={editUser.admin}
                    disabled={Boolean(blockedReason(editUser, editUser.admin ? 'demote' : 'promote'))}
                    onChange={(e) => setEditUser((u) => ({ ...u, admin: e.target.checked }))}
                  />
                }
                label={<Typography sx={{ fontSize: 13.5, ...switchLabelSx }}>Administrator</Typography>}
              />
              {blockedReason(editUser, 'demote') && editUser.admin && (
                <Alert severity="info" sx={{ fontSize: 12.5 }}>
                  {blockedReason(editUser, 'demote')}
                </Alert>
              )}

              {!editUser.admin && (
                <PermissionPicker
                  access={access}
                  value={editUser.permissions}
                  onChange={(permissions) => setEditUser((u) => ({ ...u, permissions }))}
                />
              )}

              <Box>
                <Typography sx={{ fontSize: 12.5, fontWeight: 700, color: 'rgb(var(--fs-muted))', mb: 1 }}>STORAGE LIMIT</Typography>
                <ToggleButtonGroup
                  size="small"
                  exclusive
                  aria-label="Storage limit"
                  value={editUser.storageMode}
                  onChange={(_, v) => v && setEditUser((u) => ({ ...u, storageMode: v }))}
                  sx={{ flexWrap: 'wrap' }}
                >
                  <ToggleButton value="default">Default</ToggleButton>
                  <ToggleButton value="unlimited">No limit</ToggleButton>
                  <ToggleButton value="custom">Custom</ToggleButton>
                </ToggleButtonGroup>
                {editUser.storageMode === 'custom' && (
                  <TextField
                    type="number"
                    label="Limit in GB"
                    value={editUser.storageGb}
                    onChange={(e) => setEditUser((u) => ({ ...u, storageGb: e.target.value }))}
                    inputProps={{ min: 0, step: 'any', inputMode: 'decimal' }}
                    size="small"
                    autoFocus
                    sx={{ ...inputSx, display: 'block', mt: 2, width: 180 }}
                  />
                )}
                <Typography sx={{ mt: 1.25, fontSize: 12.5, lineHeight: 1.5, color: 'rgb(var(--fs-muted))' }}>
                  {editUser.storageMode === 'default' &&
                    (editUser.admin
                      ? 'Administrators have no limit unless one is set here.'
                      : defaultStorageLimit
                        ? `The default for accounts, now ${defaultStorageLimit}. Change it in Settings > General.`
                        : 'No default limit is set, so this account has none. Set one in Settings > General.')}
                  {editUser.storageMode === 'unlimited' && 'This account can upload whatever the server has room for.'}
                  {editUser.storageMode === 'custom' &&
                    'Counts the videos and images this account uploaded. Uploads past it are refused.'}
                </Typography>
                {editUser.storage && (
                  <Typography sx={{ mt: 0.5, fontSize: 12.5, color: 'rgb(var(--fs-faint))' }}>
                    Using {editUser.storage.used_pretty} now.
                  </Typography>
                )}
              </Box>
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setEditUser(null)} sx={{ color: 'rgb(var(--fs-muted))' }}>
            Cancel
          </Button>
          <Button
            onClick={saveEdit}
            variant="contained"
            disabled={busy || (editUser && editedStorageLimit(editUser) === undefined)}
          >
            {busy ? 'Saving…' : 'Save'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* ---------- Set password ---------- */}
      <Dialog
        open={Boolean(passwordUser)}
        onClose={() => setPasswordUser(null)}
        fullWidth
        maxWidth="xs"
        PaperProps={{ sx: dialogPaperSx }}
      >
        <DialogTitle sx={dialogTitleSx}>Set password for @{passwordUser?.username}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ mt: 1 }}>
            <TextField
              type="password"
              label="New password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              autoFocus
              fullWidth
              sx={inputSx}
              helperText={`At least ${PASSWORD_MIN_LENGTH} characters.`}
              FormHelperTextProps={{ sx: helperTextSx }}
            />
            <FormControlLabel
              control={<Switch checked={requireChange} onChange={(e) => setRequireChange(e.target.checked)} />}
              label={
                <Typography sx={{ fontSize: 12.5, ...switchLabelSx }}>
                  Make them choose a new one at next sign-in
                </Typography>
              }
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setPasswordUser(null)} sx={{ color: 'rgb(var(--fs-muted))' }}>
            Cancel
          </Button>
          <Button
            onClick={submitPassword}
            variant="contained"
            disabled={busy || newPassword.length < PASSWORD_MIN_LENGTH}
          >
            {busy ? 'Saving…' : 'Set password'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* ---------- Delete ---------- */}
      <Dialog
        open={Boolean(deleteUser)}
        onClose={() => setDeleteUser(null)}
        fullWidth
        maxWidth="xs"
        PaperProps={{ sx: dialogPaperSx }}
      >
        <DialogTitle sx={dialogTitleSx}>Delete @{deleteUser?.username}?</DialogTitle>
        <DialogContent>
          <DialogContentText sx={{ fontSize: 13.5, color: 'rgb(var(--fs-muted))' }}>
            {deleteUser?.profile_only
              ? `If they post on ${deleteUser.created_by || 'the same service'} again, this profile is made again. To keep it out of sight, hide it instead.`
              : 'Their account is removed and any active session ends immediately.'}
            {deleteUser?.created_by &&
              !deleteUser.profile_only &&
              ` What they post on ${deleteUser.created_by} no longer goes under it.`}
          </DialogContentText>
          <Alert severity="info" sx={{ mt: 2, fontSize: 12.5 }}>
            Their uploads stay in the library. The videos and images they added simply stop showing an uploader.
          </Alert>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDeleteUser(null)} sx={{ color: 'rgb(var(--fs-muted))' }}>
            Cancel
          </Button>
          <Button onClick={confirmDelete} color="error" variant="contained" disabled={busy}>
            {busy ? 'Deleting…' : deleteUser?.profile_only ? 'Delete profile' : 'Delete account'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* ---------- Everyone from one address ---------- */}
      <Dialog
        open={Boolean(disableFrom)}
        onClose={() => !busy && setDisableFrom(null)}
        fullWidth
        maxWidth="xs"
        PaperProps={{ sx: dialogPaperSx }}
      >
        <DialogTitle sx={dialogTitleSx}>Disable everyone from {disableFrom}?</DialogTitle>
        <DialogContent>
          <DialogContentText sx={{ fontSize: 13.5, color: 'rgb(var(--fs-muted))' }}>
            These accounts were created from the same address:{' '}
            {sameAddress(disableFrom)
              .map((u) => `@${u.username}`)
              .join(', ')}
            . They are signed out and can’t sign in, and requests waiting from there are denied. You can enable each one
            again.
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDisableFrom(null)} disabled={busy} sx={{ color: 'rgb(var(--fs-muted))' }}>
            Cancel
          </Button>
          <Button onClick={confirmDisableFrom} color="error" variant="contained" disabled={busy}>
            {busy ? 'Disabling…' : 'Disable accounts'}
          </Button>
        </DialogActions>
      </Dialog>
    </SettingsPage>
  )
}

export default UserManagement
