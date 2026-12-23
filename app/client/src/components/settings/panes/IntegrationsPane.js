import React from 'react'
import Box from '@mui/material/Box'
import Chip from '@mui/material/Chip'
import {
  SettingsPage,
  SettingsSection,
  SettingsCard,
  SwitchRow,
  SettingRow,
  Field,
  TextInput,
  IconTile,
  IconBtn,
  Pill,
  SButton,
  SETTINGS_COLORS as C,
} from '../SettingsUI'
import { CopyIcon, EyeIcon, EyeOffIcon, GamepadIcon, MessageIcon, SendIcon, WebhookIcon } from '../settingsIcons'
import { useSettingLock } from '../../../common/settingLocks'
import WebhookFieldsDialog from '../WebhookFieldsDialog'

export const isValidDiscordWebhook = (url) => /^https:\/\/discord\.com\/api\/webhooks\/\d{17,20}\/[\w-]{60,}$/.test(url)
const isValidGenericWebhook = (url) => /^https?:\/\/[^\s/$.?#].[^\s]*$/.test(url)
export const isValidJson = (str) => {
  try {
    JSON.parse(str)
    return true
  } catch (e) {
    return false
  }
}

const inputRowSx = { display: 'flex', gap: 1, alignItems: 'center' }
const readOnlyBg = { bgcolor: '#041223' }

/**
 * Where a service stands: set up as saved, changed here but not saved yet, or not
 * set up. A URL typed (and even tested) does nothing until Save changes, and the
 * pill says so rather than "Not set up".
 */
function serviceStatus(saved, draft) {
  const s = (saved || '').trim()
  const d = (draft ?? saved ?? '').trim()
  if (d !== s) return d ? 'unsaved' : 'removing'
  return s ? 'connected' : 'off'
}

const STATUS_PILLS = {
  connected: { tone: 'on', label: 'Connected' },
  unsaved: { tone: 'warn', label: 'Save to connect' },
  removing: { tone: 'warn', label: 'Removed on save' },
  off: { tone: 'off', label: 'Not set up' },
}

/** One service: its icon, name, what it does and whether it is set up, then its fields. */
function ServiceCard({ icon, title, description, status, children }) {
  const pill = STATUS_PILLS[status] || STATUS_PILLS.off
  return (
    <SettingsCard>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: '14px', p: { xs: '16px', sm: '18px 20px' } }}>
        <IconTile>{icon}</IconTile>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Box sx={{ fontSize: 14, fontWeight: 600 }}>{title}</Box>
          <Box sx={{ fontSize: 13, lineHeight: 1.5, color: C.muted, mt: '1px' }}>{description}</Box>
        </Box>
        <Pill tone={pill.tone}>{pill.label}</Pill>
      </Box>
      <Box
        sx={{
          display: 'flex',
          flexDirection: 'column',
          gap: 2,
          px: { xs: '16px', sm: '20px' },
          pb: { xs: '16px', sm: '20px' },
          pl: { sm: '72px' },
        }}
      >
        {children}
      </Box>
    </SettingsCard>
  )
}

async function postTest(url, body) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  const result = await response.json().catch(() => ({}))
  return { ok: response.ok, error: result.error }
}

export default function IntegrationsPane({
  draft,
  saved,
  setDraft,
  webhookJson,
  setWebhookJson,
  transcoding,
  onAlert,
}) {
  const integrations = draft.integrations || {}
  const savedIntegrations = saved?.integrations || {}
  const discordUrl = integrations.discord_webhook_url || ''
  const webhookUrl = integrations.generic_webhook_url || ''
  const [showKey, setShowKey] = React.useState(false)
  const [testing, setTesting] = React.useState(null)
  const [fieldsOpen, setFieldsOpen] = React.useState(false)
  // Fields the server locks (see SettingsUI's Field, which says why under each one).
  const locked = {
    discord: Boolean(useSettingLock('integrations.discord_webhook_url')),
    hookUrl: Boolean(useSettingLock('integrations.generic_webhook_url')),
    hookJson: Boolean(useSettingLock('integrations.generic_webhook_payload')),
    steamgrid: Boolean(useSettingLock('integrations.steamgriddb_api_key')),
    rssTitle: Boolean(useSettingLock('rss_config.title')),
    rssDesc: Boolean(useSettingLock('rss_config.description')),
  }

  const setIntegration = (key, value) =>
    setDraft((prev) => ({ ...prev, integrations: { ...prev.integrations, [key]: value } }))
  const app = draft.app_config || {}
  const setApp = (key, value) => setDraft((prev) => ({ ...prev, app_config: { ...prev.app_config, [key]: value } }))
  const ignoredGames = app.ignored_suggestion_games || []
  const ignoredLocked = Boolean(useSettingLock('app_config.ignored_suggestion_games'))
  const setRss = (key, value) =>
    setDraft((prev) => ({ ...prev, rss_config: { ...(prev.rss_config || {}), [key]: value } }))

  const discordInvalid = discordUrl !== '' && !isValidDiscordWebhook(discordUrl)
  const webhookInvalid = webhookUrl !== '' && !isValidGenericWebhook(webhookUrl)
  const jsonInvalid = webhookJson !== '' && !isValidJson(webhookJson)
  const feedUrl = `${window.location.origin}/api/feed/rss`

  const runTest = async (which, endpoint, body, successMessage) => {
    setTesting(which)
    try {
      const { ok, error } = await postTest(endpoint, body)
      onAlert(
        ok
          ? { open: true, type: 'success', message: successMessage }
          : { open: true, type: 'error', message: error || 'The test was not sent.' },
      )
    } catch (err) {
      onAlert({ open: true, type: 'error', message: 'Could not reach the server.' })
    }
    setTesting(null)
  }

  const testDiscord = () =>
    runTest(
      'discord',
      '/api/test-discord-webhook',
      { webhook_url: discordUrl, video_url: 'https://fireshare.test.worked' },
      discordUrl.trim() === (savedIntegrations.discord_webhook_url || '').trim()
        ? 'Test message sent to Discord.'
        : 'Test message sent to Discord. Save changes to start posting there.',
    )

  const testWebhook = () => {
    let payload
    try {
      payload = webhookJson ? JSON.parse(webhookJson) : integrations.generic_webhook_payload || {}
    } catch (e) {
      onAlert({ open: true, type: 'error', message: 'Fix the JSON payload first.' })
      return
    }
    runTest(
      'webhook',
      '/api/test-webhook',
      { webhook_url: webhookUrl, video_url: 'https://fireshare.test.worked', payload },
      webhookUrl.trim() === (savedIntegrations.generic_webhook_url || '').trim()
        ? 'Test webhook sent.'
        : 'Test webhook sent. Save changes to start sending there.',
    )
  }

  const copyFeed = async () => {
    try {
      await navigator.clipboard.writeText(feedUrl)
      onAlert({ open: true, type: 'info', message: 'Feed address copied.' })
    } catch {
      onAlert({ open: true, type: 'error', message: 'Could not copy. Select the address and copy it.' })
    }
  }

  const waitDescription = !transcoding.enabled
    ? 'Transcoding is off on this server, so announcements go out as soon as a video is added or made public.'
    : draft.transcoding?.auto_transcode === false
      ? 'Automatic transcoding is off, so announcements go out as soon as a video is added or made public.'
      : "Hold each announcement until the video's lower qualities are ready, so the link plays smoothly for everyone who opens it right away."

  const useExample = (text) => {
    // An empty payload ({} is how an unset one shows) has nothing to lose.
    const current = webhookJson.replace(/\s/g, '')
    if (
      current &&
      current !== '{}' &&
      current !== text.replace(/\s/g, '') &&
      !window.confirm('Replace your JSON payload with the example?')
    )
      return
    setWebhookJson(text)
    setIntegration('generic_webhook_payload', JSON.parse(text))
    setFieldsOpen(false)
  }

  return (
    <SettingsPage
      title="Integrations"
      description="Announce new videos elsewhere, fetch game art, and publish an RSS feed."
    >
      <SettingsSection
        title="Notifications"
        description={
          integrations.webhook_announce_private === true
            ? 'A new video is announced as soon as it is added, public or private.'
            : "A new video is announced when it's added as public, or once it's made public."
        }
      >
        <ServiceCard
          icon={<MessageIcon size={20} />}
          title="Discord"
          description="Post new videos to a channel."
          status={serviceStatus(savedIntegrations.discord_webhook_url, discordUrl)}
        >
          <Field
            label="Webhook URL"
            htmlFor="discord-url"
            setting="integrations.discord_webhook_url"
            error={discordInvalid && 'That isn’t a Discord webhook. It starts with https://discord.com/api/webhooks/'}
            hint={
              <>
                In Discord, open the channel's settings, then Integrations → Webhooks.{' '}
                <a
                  href="https://support.discord.com/hc/en-us/articles/228383668-Intro-to-Webhooks"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  How to make one
                </a>
              </>
            }
          >
            <Box sx={inputRowSx}>
              <TextInput
                id="discord-url"
                disabled={locked.discord}
                mono
                error={discordInvalid}
                placeholder="https://discord.com/api/webhooks/…"
                value={discordUrl}
                onChange={(e) => setIntegration('discord_webhook_url', e.target.value)}
              />
              <SButton
                startIcon={<SendIcon />}
                onClick={testDiscord}
                disabled={!discordUrl || discordInvalid || testing === 'discord'}
              >
                {testing === 'discord' ? 'Sending…' : 'Send test'}
              </SButton>
            </Box>
          </Field>
        </ServiceCard>

        <ServiceCard
          icon={<WebhookIcon size={20} />}
          title="Custom webhook"
          description="POST a JSON payload to any service that accepts webhooks."
          status={serviceStatus(savedIntegrations.generic_webhook_url, webhookUrl)}
        >
          <Field
            label="Endpoint URL"
            htmlFor="hook-url"
            setting="integrations.generic_webhook_url"
            error={webhookInvalid && 'Enter the full address, starting with http:// or https://'}
          >
            <TextInput
              id="hook-url"
              disabled={locked.hookUrl}
              mono
              error={webhookInvalid}
              placeholder="https://example.com/hooks/fireshare"
              value={webhookUrl}
              onChange={(e) => setIntegration('generic_webhook_url', e.target.value)}
            />
          </Field>
          <Field
            label="JSON payload"
            htmlFor="hook-json"
            setting="integrations.generic_webhook_payload"
            error={jsonInvalid && "That isn't valid JSON yet. Only valid JSON is saved."}
            hint="Use the fields your service's webhook docs ask for, and Fireshare's own fields for the video's details. Fireshare checks it's valid JSON as you type."
          >
            <TextInput
              id="hook-json"
              disabled={locked.hookJson}
              mono
              multiline
              rows={5}
              error={jsonInvalid}
              placeholder={'{ "title": "Fireshare", "body": "New video uploaded!" }'}
              value={webhookJson}
              onChange={(e) => {
                const value = e.target.value
                setWebhookJson(value)
                if (isValidJson(value)) setIntegration('generic_webhook_payload', JSON.parse(value))
              }}
              sx={readOnlyBg}
            />
            <Box>
              <SButton variant="outline" onClick={() => setFieldsOpen(true)}>
                Fireshare fields
              </SButton>
            </Box>
          </Field>
          <Box>
            <SButton
              startIcon={<SendIcon />}
              onClick={testWebhook}
              disabled={!webhookUrl || webhookInvalid || jsonInvalid || testing === 'webhook'}
            >
              {testing === 'webhook' ? 'Sending…' : 'Send test'}
            </SButton>
          </Box>
        </ServiceCard>

        <SettingsCard>
          <SwitchRow
            id="webhook-announce-private"
            setting="integrations.webhook_announce_private"
            title="Announce private videos"
            description="Post private (link-only) videos as soon as they are added, as public ones are. Everyone the webhook reaches gets the link. Private videos added while this was off and still waiting are posted at the next scan."
            checked={integrations.webhook_announce_private === true}
            onChange={(value) => setIntegration('webhook_announce_private', value)}
          />
          <SwitchRow
            id="webhook-wait-for-transcodes"
            setting="integrations.webhook_wait_for_transcodes"
            title="Wait for transcodes to finish"
            description={waitDescription}
            checked={integrations.webhook_wait_for_transcodes === true}
            disabled={!transcoding.enabled}
            onChange={(value) => setIntegration('webhook_wait_for_transcodes', value)}
          />
        </SettingsCard>
      </SettingsSection>

      <SettingsSection title="Game art">
        <ServiceCard
          icon={<GamepadIcon size={20} />}
          title="SteamGridDB"
          description="Finds games and their cover art when you tag a clip."
          status={serviceStatus(savedIntegrations.steamgriddb_api_key, integrations.steamgriddb_api_key)}
        >
          <Field
            label="API key"
            htmlFor="steamgrid-api-key-field"
            setting="integrations.steamgriddb_api_key"
            hint={
              <>
                Get a free key from your{' '}
                <a href="https://www.steamgriddb.com/profile/preferences/api" target="_blank" rel="noopener noreferrer">
                  SteamGridDB profile
                </a>
                .
              </>
            }
          >
            <Box sx={inputRowSx}>
              <TextInput
                id="steamgrid-api-key-field"
                disabled={locked.steamgrid}
                mono
                type={showKey ? 'text' : 'password'}
                autoComplete="off"
                value={integrations.steamgriddb_api_key || ''}
                onChange={(e) => setIntegration('steamgriddb_api_key', e.target.value)}
              />
              <IconBtn
                size={38}
                disabled={locked.steamgrid}
                aria-label={showKey ? 'Hide API key' : 'Show API key'}
                onClick={() => setShowKey((v) => !v)}
                sx={{ border: '1px solid rgba(255, 255, 255, 0.16)' }}
              >
                {showKey ? <EyeOffIcon /> : <EyeIcon />}
              </IconBtn>
            </Box>
          </Field>
        </ServiceCard>
      </SettingsSection>

      <SettingsSection
        title="Game suggestions"
        description="Fireshare guesses the game of a video from its folder or file name, and offers it on the video's card."
      >
        <SettingsCard>
          <SwitchRow
            id="game-suggestions"
            setting="app_config.game_suggestions"
            title="Suggest games"
            description="When off, scans and uploads suggest no games and the suggestions already made are hidden. You can still pick a game for any video yourself."
            checked={app.game_suggestions !== false}
            onChange={(value) => setApp('game_suggestions', value)}
          />
          <SettingRow
            title="Games never suggested"
            setting="app_config.ignored_suggestion_games"
            description={
              ignoredGames.length
                ? 'Remove one to have it suggested again.'
                : 'None yet. Choose ⊘ on a suggestion to stop that game being suggested.'
            }
          >
            {ignoredGames.length > 0 && (
              <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, justifyContent: 'flex-end', maxWidth: 360 }}>
                {ignoredGames.map((name) => (
                  <Chip
                    key={name}
                    label={name}
                    size="small"
                    onDelete={
                      ignoredLocked
                        ? undefined
                        : () =>
                            setApp(
                              'ignored_suggestion_games',
                              ignoredGames.filter((n) => n !== name),
                            )
                    }
                    sx={{ bgcolor: C.raised, color: C.soft, '& .MuiChip-deleteIcon': { color: C.muted } }}
                  />
                ))}
              </Box>
            )}
          </SettingRow>
        </SettingsCard>
      </SettingsSection>

      <SettingsSection title="RSS feed" description="Lists public videos for feed readers and automations.">
        <SettingsCard sx={{ display: 'flex', flexDirection: 'column', gap: 2, p: { xs: '16px', sm: '20px' } }}>
          <Field label="Feed address" htmlFor="rss-url">
            <Box sx={inputRowSx}>
              <TextInput
                id="rss-url"
                mono
                readOnly
                value={feedUrl}
                onFocus={(e) => e.target.select()}
                sx={readOnlyBg}
              />
              <SButton startIcon={<CopyIcon />} onClick={copyFeed}>
                Copy
              </SButton>
            </Box>
          </Field>
          <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap' }}>
            <Field label="Feed title" htmlFor="rss-title" setting="rss_config.title" sx={{ flex: '1 1 220px' }}>
              <TextInput
                id="rss-title"
                disabled={locked.rssTitle}
                value={draft.rss_config?.title || ''}
                onChange={(e) => setRss('title', e.target.value)}
              />
            </Field>
            <Field
              label="Feed description"
              htmlFor="rss-desc"
              setting="rss_config.description"
              sx={{ flex: '2 1 300px' }}
            >
              <TextInput
                id="rss-desc"
                disabled={locked.rssDesc}
                placeholder="Latest clips from our group"
                value={draft.rss_config?.description || ''}
                onChange={(e) => setRss('description', e.target.value)}
              />
            </Field>
          </Box>
        </SettingsCard>
      </SettingsSection>
      <WebhookFieldsDialog
        open={fieldsOpen}
        onClose={() => setFieldsOpen(false)}
        canUse={!locked.hookJson}
        onUseExample={useExample}
        onAlert={onAlert}
      />
    </SettingsPage>
  )
}
