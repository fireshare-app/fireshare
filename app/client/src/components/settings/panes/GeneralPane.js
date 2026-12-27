import React from 'react'
import { useNavigate } from 'react-router-dom'
import { Box } from '@mui/material'
import {
  SettingsPage,
  SettingsSection,
  SettingsCard,
  SettingRow,
  SwitchRow,
  Segmented,
  TextInput,
  Note,
  SButton,
  SETTINGS_COLORS as C,
} from '../SettingsUI'
import { plural, sizeLabel } from '../../../common/trash'
import { ConfigService, TrashService } from '../../../services'
import { GlobeIcon, LockIcon } from '../settingsIcons'

const fieldWidth = { xs: '100%', sm: 240 }

// A size in GB, 0 or more. It keeps what was typed ("0." on the way to "0.5") and
// hands back the number, 0 for anything that isn't one.
function GigabytesInput({ value, onChange, ...rest }) {
  const number = Number(value) > 0 ? Number(value) : 0
  const [text, setText] = React.useState(String(number))
  // The setting changed from outside the field: a discard, or a reload.
  React.useEffect(() => {
    setText((current) => ((Number(current) > 0 ? Number(current) : 0) === number ? current : String(number)))
  }, [number])
  return (
    <TextInput
      type="number"
      min={0}
      step="any"
      inputMode="decimal"
      value={text}
      onChange={(e) => {
        setText(e.target.value)
        const gb = Number(e.target.value)
        onChange(Number.isFinite(gb) && gb > 0 ? gb : 0)
      }}
      {...rest}
    />
  )
}

function TrashSection({ value, onChange, savedValue }) {
  const navigate = useNavigate()
  const days = Number.isFinite(Number(value)) ? Number(value) : 30
  const [summary, setSummary] = React.useState(null)
  // How many items the typed number would delete at the next cleanup.
  React.useEffect(() => {
    let gone = false
    const timer = setTimeout(
      () =>
        TrashService.summary(days)
          .then((res) => !gone && setSummary({ ...res.data, days }))
          .catch(() => {}),
      summary ? 300 : 0,
    )
    return () => {
      gone = true
      clearTimeout(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [days, savedValue])
  const due = summary?.days === days ? summary.due : 0
  const items = summary?.items || 0

  return (
    <SettingsSection title="Trash" description="What people delete waits in the trash, where they can restore it. Administrators can restore anyone’s.">
      <SettingsCard>
        <SettingRow
          title="Keep deleted items for"
          description="They still use the disk, and count toward each person’s storage limit, until they’re gone."
          htmlFor="trash-retention-days"
          setting="app_config.trash_retention_days"
          stack
        >
          <Box sx={{ display: 'flex', alignItems: 'center', gap: '10px', fontSize: 14, color: C.muted }}>
            <TextInput
              id="trash-retention-days"
              type="number"
              min={0}
              max={3650}
              step={1}
              inputMode="numeric"
              value={value ?? 30}
              onChange={(e) => onChange(e.target.value === '' ? '' : Math.max(0, Math.min(3650, Math.floor(Number(e.target.value) || 0))))}
              onBlur={() => value === '' && onChange(savedValue ?? 30)}
              sx={{ width: 84 }}
            />
            {days === 1 ? 'day' : 'days'}
          </Box>
        </SettingRow>
        <SettingRow
          title="In the trash now"
          description={
            !summary
              ? 'Counting…'
              : items === 0
                ? 'Nothing.'
                : `${plural(items, 'item')} from ${summary.people === 1 ? '1 person' : `${summary.people} people`}, ${sizeLabel(summary.bytes)}.`
          }
          stack
        >
          <SButton onClick={() => navigate('/trash')}>Open the trash</SButton>
        </SettingRow>
      </SettingsCard>
      {value !== '' && days === 0 && (
        <Note tone="warn">
          With 0 days there is no trash: deleting removes a file at once.
          {items > 0 && ` The ${plural(items, 'item')} there now ${items === 1 ? 'is' : 'are'} deleted at the next cleanup, within 6 hours.`}
        </Note>
      )}
      {days > 0 && due > 0 && (
        <Note tone="warn">
          {plural(due, 'item')} {due === 1 ? 'has' : 'have'} been in the trash for more than {plural(days, 'day')}.{' '}
          {due === 1 ? 'It’s' : 'They’re'} deleted at the next cleanup, within 6 hours.
        </Note>
      )}
    </SettingsSection>
  )
}

// How many proxies to look past for a visitor's address, with the address that gives this
// browser, as the number is typed.
function ProxiesSection({ value, onChange }) {
  const [seen, setSeen] = React.useState(null)
  React.useEffect(() => {
    ConfigService.getClientAddress()
      .then((res) => setSeen(res.data))
      .catch(() => {})
  }, [])
  const count = value ?? seen?.trusted_proxies
  const [text, setText] = React.useState('')
  // Changed from outside the field: a discard, or a reload.
  React.useEffect(() => {
    if (count !== undefined) setText((current) => (current !== '' && Number(current) === count ? current : String(count)))
  }, [count])
  if (!seen) return null
  const most = seen.addresses.length - 1

  return (
    <SettingsSection
      title="Visitor addresses"
      description="Quick Share, comments, live chat, view counts and sign-in tell visitors apart by IP address."
    >
      <SettingsCard>
        <SettingRow
          title="Proxies in front of Fireshare"
          description={
            <>
              Fireshare sees your address as <strong>{seen.addresses[Math.min(count, most)]}</strong>. If that’s your
              proxy or server, raise this by one. The built-in proxy counts as 1, so with one of your own it’s 2.
            </>
          }
          htmlFor="trusted-proxies"
          setting="app_config.trusted_proxies"
          stack
        >
          <TextInput
            id="trusted-proxies"
            type="number"
            min={0}
            step={1}
            inputMode="numeric"
            value={text}
            onChange={(e) => {
              setText(e.target.value)
              const number = Number(e.target.value)
              if (e.target.value !== '' && Number.isInteger(number) && number >= 0) onChange(number)
            }}
            onBlur={() => setText(String(count))}
            sx={{ width: 84 }}
          />
        </SettingRow>
      </SettingsCard>
      {count > most && (
        <Note tone="warn">
          Only {most} {most === 1 ? 'proxy' : 'proxies'} passed an address on. Use {most}, or check that yours sends
          X-Forwarded-For. With a number that’s too high, visitors can fake their address.
        </Note>
      )}
    </SettingsSection>
  )
}

export default function GeneralPane({ draft, saved, patch, setDraft }) {
  const app = draft.app_config || {}
  const ui = draft.ui_config || {}
  const setApp = (key) => (value) => patch('app_config', key, value)
  const setUi = (key) => (value) => patch('ui_config', key, value)
  const publicUpload = Boolean(app.allow_public_upload)

  // One choice sets both: new videos and new images start out the same way.
  const setDefaultPrivacy = (value) =>
    setDraft((prev) => ({
      ...prev,
      app_config: {
        ...prev.app_config,
        video_defaults: { ...prev.app_config?.video_defaults, private: value === 'private' },
        image_defaults: { ...prev.app_config?.image_defaults, private: value === 'private' },
      },
    }))

  return (
    <SettingsPage title="General" description="How this server shares media, takes uploads and greets visitors.">
      <SettingsSection title="Sharing & privacy">
        <SettingsCard>
          <SettingRow
            title="Default visibility for new media"
            description="Applies to videos and images as they're added. You can change any of them later."
            stack
          >
            <Segmented
              label="Default visibility for new media"
              fullWidth="xs"
              value={app.video_defaults?.private ? 'private' : 'public'}
              onChange={setDefaultPrivacy}
              options={[
                { value: 'public', label: 'Public', icon: <GlobeIcon /> },
                { value: 'private', label: 'Private', icon: <LockIcon /> },
              ]}
            />
          </SettingRow>
          <SwitchRow
            id="require-login-to-browse"
            setting="app_config.require_login_to_browse"
            title="Require sign-in to browse"
            description="Direct links to a video, image or shared folder still open for anyone. Browsing pages, profiles and the RSS feed ask visitors to sign in first."
            checked={Boolean(app.require_login_to_browse)}
            onChange={setApp('require_login_to_browse')}
          />
          <SwitchRow
            id="allow-account-requests"
            setting="app_config.allow_account_requests"
            title="Let people request an account"
            description="The login page offers a form to ask for an account. Nobody can sign in with it until an administrator approves them under Users."
            checked={Boolean(app.allow_account_requests)}
            onChange={setApp('allow_account_requests')}
          />
          <SettingRow
            title="Share link domain"
            description="Links you copy use this address instead of the one you're browsing from."
            htmlFor="shareable-link-domain"
            setting="ui_config.shareable_link_domain"
            stack
          >
            <TextInput
              id="shareable-link-domain"
              placeholder="clips.example.com"
              value={ui.shareable_link_domain || ''}
              onChange={(e) => setUi('shareable_link_domain')(e.target.value)}
              sx={{ width: fieldWidth }}
            />
          </SettingRow>
        </SettingsCard>
      </SettingsSection>

      <SettingsSection title="Uploads" description="Who can add media, and where it's saved.">
        <SettingsCard>
          <SwitchRow
            id="show-admin-upload"
            setting="ui_config.show_admin_upload"
            title="Show the upload card"
            description="Adds the upload card to the sidebar while you're signed in as an administrator."
            checked={Boolean(ui.show_admin_upload)}
            onChange={setUi('show_admin_upload')}
          />
          <SettingRow
            title="Upload folder"
            description="Where uploads from signed-in accounts are saved."
            htmlFor="admin-upload-folder"
            setting="app_config.admin_upload_folder_name"
            stack
          >
            <TextInput
              id="admin-upload-folder"
              value={app.admin_upload_folder_name || ''}
              onChange={(e) => setApp('admin_upload_folder_name')(e.target.value)}
              sx={{ width: fieldWidth }}
            />
          </SettingRow>
          <SettingRow
            title="Storage limit per account"
            description="How much each account's uploads can take up, in GB. Leave it at 0 for no limit. Administrators are outside it, and you can set a different limit on any account in Users."
            htmlFor="default-user-storage-limit"
            setting="app_config.default_user_storage_limit_gb"
            stack
          >
            <GigabytesInput
              id="default-user-storage-limit"
              aria-label="Storage limit per account in GB"
              value={app.default_user_storage_limit_gb}
              onChange={setApp('default_user_storage_limit_gb')}
              sx={{ width: { xs: '100%', sm: 120 } }}
            />
          </SettingRow>
          <SwitchRow
            id="allow-public-upload"
            setting="app_config.allow_public_upload"
            title="Allow public uploads"
            description="Anyone who can open Fireshare can upload, without signing in."
            checked={publicUpload}
            onChange={setApp('allow_public_upload')}
          />
          <SettingRow
            title="Public upload folder"
            description="Where visitors' uploads are saved."
            htmlFor="public-upload-folder"
            setting="app_config.public_upload_folder_name"
            nested
            disabled={!publicUpload}
            stack
          >
            <TextInput
              id="public-upload-folder"
              value={app.public_upload_folder_name || ''}
              disabled={!publicUpload}
              onChange={(e) => setApp('public_upload_folder_name')(e.target.value)}
              sx={{ width: fieldWidth }}
            />
          </SettingRow>
          <SwitchRow
            id="allow-public-folder-selection"
            setting="app_config.allow_public_folder_selection"
            title="Let visitors choose a folder"
            description="Visitors can pick another folder instead of the public upload folder."
            checked={Boolean(app.allow_public_folder_selection)}
            onChange={setApp('allow_public_folder_selection')}
            nested
            disabled={!publicUpload}
          />
          <SwitchRow
            id="allow-public-game-tag"
            setting="app_config.allow_public_game_tag"
            title="Let visitors tag a game"
            description="Visitors can say which game a clip is from as they upload it."
            checked={Boolean(app.allow_public_game_tag)}
            onChange={setApp('allow_public_game_tag')}
            nested
            disabled={!publicUpload}
          />
        </SettingsCard>
      </SettingsSection>

      <TrashSection
        value={app.trash_retention_days}
        savedValue={saved?.app_config?.trash_retention_days}
        onChange={setApp('trash_retention_days')}
      />

      <ProxiesSection value={app.trusted_proxies} onChange={setApp('trusted_proxies')} />

      <SettingsSection title="Home page">
        <SettingsCard>
          <SwitchRow
            id="home-own-uploads-only"
            setting="ui_config.home_own_uploads_only"
            title="Show only your own uploads on Home"
            description="Each signed-in uploader sees just their own videos and images on Home. Viewers, visitors, and the Videos and Images pages still show everything."
            checked={Boolean(ui.home_own_uploads_only)}
            onChange={setUi('home_own_uploads_only')}
          />
        </SettingsCard>
      </SettingsSection>
    </SettingsPage>
  )
}
