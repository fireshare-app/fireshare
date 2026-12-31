import React from 'react'
import { Link as RouterLink } from 'react-router-dom'
import {
  InfoButton,
  Note,
  RadioRows,
  SButton,
  SelectInput,
  SettingRow,
  SettingsCard,
  SettingsPage,
  SettingsSection,
  SwitchRow,
  TextInput,
} from '../SettingsUI'
import { clean } from '../../../common/quickShareSettings'
import { inviteUrl } from '../../../common/hearth'
import { withoutScheme } from '../../../common/quickShare'
import { addressBehind, tooManyProxies } from '../../../common/visitorAddress'
import { ACCOUNTS, ADMINS, EVERYONE, websiteOf, withWebsite } from '../../../common/website'
import { ConfigService, HearthService } from '../../../services'

// Settings › Access: who can use the website, and what everyone else sees at its address
// (server: website.py), who may ask for an account, and how visitors' addresses are read.

// How many proxies to look past for a visitor's address, with the address that gives this
// browser, as the number is typed.
function ProxiesSection({ seen, value, onChange }) {
  const count = value ?? seen?.trusted_proxies
  const [text, setText] = React.useState('')
  // Changed from outside the field: a discard, or a reload.
  React.useEffect(() => {
    if (count !== undefined)
      setText((current) => (current !== '' && Number(current) === count ? current : String(count)))
  }, [count])
  if (!seen) return null
  const tooMany = tooManyProxies(seen, count)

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
              Fireshare sees your address as <strong>{addressBehind(seen, count)}</strong>. If that’s your proxy or
              server, raise this by one. The built-in proxy counts as 1, so with one of your own it’s 2.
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
      {tooMany && (
        <Note tone="warn" sx={noteSx}>
          {tooMany}
        </Note>
      )}
    </SettingsSection>
  )
}

const noteSx = { fontSize: 13.5, lineHeight: 1.5, overflowWrap: 'anywhere' }
// Between the rows of a card.
const rowNoteSx = { ...noteSx, borderRadius: 0, borderWidth: '1px 0 0', px: { xs: '16px', sm: '20px' }, py: '12px' }

/** Which permanent invite the page about Hearth shows. They are made in the app. */
function InviteRow({ value, onChange, invitesOn }) {
  const [links, setLinks] = React.useState(null)
  React.useEffect(() => {
    HearthService.getInvites()
      .then((res) => setLinks((res.data.invites || []).filter((invite) => invite.link)))
      .catch(() => setLinks([]))
  }, [])
  const chosen = links?.find((invite) => invite.link === value)
  const working = (links || []).filter((invite) => invite.on)
  const broken = Boolean(value) && links !== null && !chosen?.on
  return (
    <>
      <SettingRow
        title={
          <>
            Invite link on the page
            <InfoButton about="the invite link">
              Make a permanent link in Hearth, under Invite people, and choose it here. It leaves the page when you turn
              it off or delete it.
            </InfoButton>
          </>
        }
        description={
          !invitesOn
            ? 'Invite links are turned off under Hearth, so the page shows none.'
            : links !== null && working.length === 0 && !value
              ? 'There is no permanent link yet.'
              : 'Lets people join without asking you.'
        }
        setting="app_config.hearth_page_invite"
        stack
      >
        <SelectInput
          aria-label="Invite link on the page"
          value={value}
          disabled={links === null || (working.length === 0 && !value)}
          onChange={(e) => onChange(e.target.value)}
          sx={{ width: { xs: '100%', sm: 260 } }}
        >
          <option value="">None</option>
          {value && !chosen?.on && <option value={value}>{`#${value}`}</option>}
          {working.map(({ link, note }) => (
            <option key={link} value={link}>
              {note ? `#${link} (${note})` : `#${link}`}
            </option>
          ))}
        </SelectInput>
      </SettingRow>
      {broken && invitesOn && (
        <Note tone="warn" sx={rowNoteSx}>
          This link doesn’t work any more, so the page doesn’t show it.
        </Note>
      )}
      {value && !broken && invitesOn && (
        <Note tone="warn" sx={rowNoteSx}>
          Anyone who opens this server’s address can make an account with{' '}
          <strong>{withoutScheme(inviteUrl(value))}</strong>. You don’t approve them.
        </Note>
      )}
    </>
  )
}

export default function AccessPane({ draft, patch, setDraft, hearth }) {
  const app = draft.app_config || {}
  const quick = clean(draft.quick_share)
  const { access, front } = websiteOf(draft, hearth)
  const setApp = (key) => (value) => patch('app_config', key, value)
  const choose = (change) => setDraft((prev) => withWebsite(prev, { ...websiteOf(prev, hearth), ...change }))

  // What the server sees of this browser, and whether LOGIN_IP_WHITELIST is set.
  const [seen, setSeen] = React.useState(null)
  React.useEffect(() => {
    ConfigService.getClientAddress()
      .then((res) => setSeen(res.data))
      .catch(() => {})
  }, [])

  const fronts = [
    { value: 'login', label: 'The sign-in page' },
    quick.enabled && {
      value: 'quick_share',
      label: 'Quick Share',
      description: 'The upload page, for people without an account.',
    },
    hearth !== 'off' && {
      value: 'hearth',
      label: 'A page about Hearth',
      description: 'Where to get the desktop app, and this server’s address for it.',
    },
  ].filter(Boolean)
  const noUploads = app.allow_public_upload && (access === ADMINS || (access === ACCOUNTS && front !== 'login'))

  return (
    <SettingsPage title="Access" description="Who can use this website, and what everyone else sees.">
      <SettingsSection
        title="Who can use the website"
        description="Links to a video, image, shared folder or live room open for anyone, whichever you pick."
      >
        <SettingsCard>
          <RadioRows
            label="Who can use the website"
            setting="app_config.website_access"
            value={access}
            onChange={(value) => choose({ access: value })}
            options={[
              { value: EVERYONE, label: 'Everyone', description: 'Anyone can browse what is public.' },
              { value: ACCOUNTS, label: 'People with an account', description: 'Everyone else has to sign in first.' },
              {
                value: ADMINS,
                label: 'Administrators only',
                description: 'Everyone else uses Hearth, the desktop app.',
                info: (
                  <>
                    <p>
                      Other people can still sign in here, but only to change their password and two-factor sign-in. On
                      links they open they count as guests.
                    </p>
                    <p>
                      Their upload tokens and streaming with OBS go on working, but they can’t make a new token or
                      change their live room here.
                    </p>
                  </>
                ),
              },
            ]}
          />
        </SettingsCard>
        {access === ADMINS && hearth === 'off' && (
          <Note tone="warn" sx={noteSx}>
            Hearth is turned off on this server (ENABLE_HEARTH=false), so everyone but administrators has nothing to
            use.
          </Note>
        )}
        {access === ADMINS && hearth !== 'off' && seen?.login_limited && (
          <Note tone="warn" sx={noteSx}>
            LOGIN_IP_WHITELIST is set. It also decides who can sign in from Hearth, so people at other addresses can’t.
          </Note>
        )}
      </SettingsSection>

      {access !== EVERYONE && (
        <SettingsSection title="What everyone else sees" description="At this server’s address, before signing in.">
          <SettingsCard>
            <RadioRows
              label="What everyone else sees"
              setting="app_config.website_front_page"
              value={front}
              onChange={(value) => choose({ front: value })}
              options={fronts}
            />
          </SettingsCard>
          {front === 'quick_share' && (
            <SettingsCard>
              <SwitchRow
                id="quick-share-show-login"
                setting="quick_share.show_login"
                title="Show the login button"
                description="Without it, sign in by adding /login to this server’s address."
                checked={quick.show_login}
                onChange={(value) => patch('quick_share', 'show_login', value)}
              />
            </SettingsCard>
          )}
          {front === 'hearth' && (
            <SettingsCard>
              <InviteRow
                value={app.hearth_page_invite || ''}
                onChange={setApp('hearth_page_invite')}
                invitesOn={draft.hearth?.invites !== false}
              />
              <SettingRow title="See the page">
                <SButton component={RouterLink} to="/hearth" target="_blank">
                  Open
                </SButton>
              </SettingRow>
            </SettingsCard>
          )}
          {noUploads && (
            <Note tone="blue" sx={noteSx}>
              Public uploads are off while visitors can’t reach your library.
            </Note>
          )}
        </SettingsSection>
      )}

      <SettingsSection title="New accounts">
        <SettingsCard>
          <SwitchRow
            id="allow-account-requests"
            setting="app_config.allow_account_requests"
            title="Let people request an account"
            description="You approve each one under Users before it works."
            checked={Boolean(app.allow_account_requests)}
            onChange={setApp('allow_account_requests')}
          />
        </SettingsCard>
      </SettingsSection>

      <ProxiesSection seen={seen} value={app.trusted_proxies} onChange={setApp('trusted_proxies')} />
    </SettingsPage>
  )
}
