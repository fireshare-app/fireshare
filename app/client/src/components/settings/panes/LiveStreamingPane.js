import React from 'react'
import { Link as RouterLink } from 'react-router-dom'
import Box from '@mui/material/Box'
import {
  SettingsPage,
  SettingsSection,
  SettingsCard,
  SettingRow,
  SwitchRow,
  SButton,
  TextInput,
  Segmented,
  SelectInput,
  ChipToggle,
  Note,
  Pill,
  monoSx,
  SETTINGS_COLORS as C,
} from '../SettingsUI'
import { InfoIcon } from '../settingsIcons'
import { CommentService, LiveStreamService } from '../../../services'
import { getSetting } from '../../../common/utils'
import { Avatar, roomPath } from '../../live/liveUi'
import RestrictionsDialog from '../../moderation/RestrictionsDialog'
import ObsSettingsDialog from '../../live/ObsSettingsDialog'
import { SecretField, RefreshGlyph } from '../../live/SecretField'

// Settings › Live streaming: your own OBS server and key, who may stream and how
// many at once, delivery, saving streams as VODs, the chat's defaults and who
// moderates it. Each room's title, game, privacy and private link are its
// streamer's, set from the room (Stream setup). Stream keys are secrets kept
// apart from config.json, so yours is read and changed through its own route,
// not saved with the rest of the page.

const RETENTION = [
  { value: 30, label: '30 days' },
  { value: 365, label: '1 year' },
  { value: 0, label: 'Forever' },
]
const SLOW = [
  { value: 0, label: 'Off' },
  { value: 3, label: '3s' },
  { value: 10, label: '10s' },
  { value: 30, label: '30s' },
  { value: 60, label: '1m' },
]

// The sizes a stream can be made smaller in, and how many at once in every room together.
const SIZES = [720, 480]
const SIZES_AT_ONCE = [1, 2, 4]

// Emotes' images are fetched from BetterTTV the first time each is shown; this
// fetches them all now, so none waits on BetterTTV and all of them still show if
// the server later can't reach it.
function EmoteDownloadRow({ onAlert }) {
  const [state, setState] = React.useState(null)
  const load = React.useCallback(
    () =>
      LiveStreamService.getEmoteCache()
        .then((r) => setState(r.data))
        .catch(() => {}),
    [],
  )
  React.useEffect(() => {
    load()
  }, [load])
  const running = Boolean(state?.running)
  React.useEffect(() => {
    if (!running) return undefined
    const t = setInterval(load, 1000)
    return () => clearInterval(t)
  }, [running, load])
  const wasRunning = React.useRef(false)
  React.useEffect(() => {
    if (wasRunning.current && !running && state?.failed) {
      onAlert?.({
        open: true,
        type: 'warning',
        message: `${state.failed} emote images couldn’t be downloaded. Try again later.`,
      })
    }
    wasRunning.current = running
  }, [running, state, onAlert])
  const start = async () => {
    try {
      setState((await LiveStreamService.downloadEmotes()).data)
    } catch {
      onAlert?.({ open: true, type: 'error', message: 'The emote download could not start.' })
    }
  }
  const all = state && state.cached >= state.total
  let status = 'Checking…'
  if (state) {
    if (running) status = `Downloading… ${state.cached} of ${state.total}`
    else if (all) status = `All ${state.total} images are on this server.`
    else if (state.cached === 0) status = 'None yet: each is fetched the first time someone uses it.'
    else status = `${state.cached} of ${state.total} images are on this server.`
  }
  return (
    <SettingRow
      title="Emotes"
      description={
        <>
          Chat has BetterTTV’s best-known emotes, typed by their Twitch codes. Viewers get them from this server, which
          fetches each from BetterTTV once. Download them all now so none waits on BetterTTV.{' '}
          <Box component="span" sx={{ color: C.muted }}>
            {status}
          </Box>
        </>
      }
    >
      <SButton onClick={start} disabled={!state || running || all}>
        {running ? 'Downloading…' : all ? 'Downloaded' : 'Download emotes'}
      </SButton>
    </SettingRow>
  )
}

function Hint({ children, tone }) {
  return (
    <Box
      sx={{
        display: 'flex',
        gap: '10px',
        alignItems: 'flex-start',
        px: { xs: '16px', sm: '20px' },
        py: '12px',
        borderTop: `1px solid ${C.rowBorder}`,
        fontSize: 13,
        lineHeight: 1.5,
        color: C.muted,
        '& b': { color: 'rgb(var(--fs-text))' },
        '& svg': { mt: '2px', flexShrink: 0, color: tone === 'warn' ? C.warn : 'inherit' },
      }}
    >
      <InfoIcon size={16} />
      <Box>{children}</Box>
    </Box>
  )
}

// Settings › Live streaming › Delivery: whether this browser can read from the
// bucket, as viewers' players must for "Large audience" (the bucket's CORS rules).
function BucketCheck() {
  const [check, setCheck] = React.useState(null)
  const run = async () => {
    setCheck({ busy: true })
    let link
    try {
      link = (await LiveStreamService.checkBucket()).data
    } catch (e) {
      setCheck({ ok: false, text: e.response?.data?.error || 'The check could not run.' })
      return
    }
    try {
      const res = await fetch(link.url, { cache: 'no-store' })
      if (!res.ok || (await res.text()) !== link.expect) throw new Error('unreadable')
      setCheck({ ok: true, text: 'This browser can read from the bucket, so viewers’ players can too.' })
    } catch {
      setCheck({
        ok: false,
        text: `This browser could not read from the bucket. Allow GET requests from ${window.location.origin} in the bucket’s CORS rules, then check again.`,
      })
    }
  }
  return (
    <SettingRow
      nested
      title="Check the bucket"
      description={
        check?.text ||
        'Players read the video from the bucket with script, which the bucket’s CORS rules must allow for this site.'
      }
    >
      <Box sx={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
        {check && !check.busy && <Pill tone={check.ok ? 'on' : 'warn'}>{check.ok ? 'Ready' : 'Blocked'}</Pill>}
        <SButton onClick={run} disabled={check?.busy}>
          {check?.busy ? 'Checking…' : 'Check'}
        </SButton>
      </Box>
    </SettingRow>
  )
}

export default function LiveStreamingPane({ draft, saved, patch, onAlert, onOpenUsers, onOpenIntegrations }) {
  const live = draft.live_streaming || {}
  const set = (key, value) => patch('live_streaming', key, value)
  const [key, setKey] = React.useState(null)
  const [status, setStatus] = React.useState(null)
  const [mods, setMods] = React.useState(null)
  const [streamers, setStreamers] = React.useState(null)
  const [restrictions, setRestrictions] = React.useState(null)
  const [restrictionsOpen, setRestrictionsOpen] = React.useState(false)
  const [obsOpen, setObsOpen] = React.useState(false)
  const room = key?.room

  const refreshStatus = React.useCallback(() => {
    if (!room) return
    LiveStreamService.getStatus(room)
      .then((r) => setStatus(r.data))
      .catch(() => setStatus(null))
  }, [room])

  const loadRestrictions = React.useCallback(() => {
    CommentService.getRestrictions()
      .then((r) => setRestrictions(r.data))
      .catch(() => setRestrictions([]))
  }, [])

  React.useEffect(() => {
    LiveStreamService.getKey()
      .then((r) => setKey(r.data))
      .catch(() => setKey(null))
    LiveStreamService.getModerators()
      .then((r) => setMods(r.data))
      .catch(() => setMods([]))
    LiveStreamService.getStreamers()
      .then((r) => setStreamers(r.data))
      .catch(() => setStreamers([]))
    loadRestrictions()
  }, [loadRestrictions])

  React.useEffect(() => {
    refreshStatus()
    const t = setInterval(refreshStatus, 10000)
    return () => clearInterval(t)
  }, [refreshStatus])

  const regenerateKey = async () => {
    if (
      !window.confirm(
        'Make a new stream key? The old one stops working at once, and a stream using it is disconnected. Paste the new key into OBS.',
      )
    )
      return
    try {
      setKey((await LiveStreamService.regenerateKey()).data)
      onAlert?.({ open: true, type: 'success', message: 'New stream key made. Update it in OBS.' })
    } catch {
      onAlert?.({ open: true, type: 'error', message: 'The stream key could not be changed.' })
    }
  }

  const moderators = (mods || []).filter((m) => !m.admin)
  // ENABLE_LIVE_VODS=false: this server never keeps a stream, so there is nothing to set.
  const vodsAllowed = getSetting('ui_config')?.live_vods_allowed !== false
  const saving = live.save_vods !== false
  const bucketAvailable = Boolean(key?.bucket_available)
  // Announcing needs the Discord webhook as saved, which is what the server posts to.
  const hasDiscord = Boolean(saved?.integrations?.discord_webhook_url)
  const fromBucket = live.delivery === 'bucket'
  const offering = live.qualities === true
  const sizes = live.quality_sizes || SIZES
  const atOnce = live.quality_max || 2
  const limitInput = (field, label) => (
    <TextInput
      type="number"
      min={0}
      step={1}
      aria-label={label}
      placeholder="No limit"
      value={live[field] ? String(live[field]) : ''}
      onChange={(e) => {
        const n = parseInt(e.target.value, 10)
        set(field, Number.isFinite(n) && n > 0 ? n : 0)
      }}
      sx={{ width: { xs: '100%', sm: 160 } }}
    />
  )

  return (
    <SettingsPage
      title="Live streaming"
      description="Stream from OBS to a room on this server, with live chat beside it. Every account that can go live has a room of its own."
    >
      <SettingsSection
        title="Your stream"
        description="In OBS, open Settings › Stream, choose Custom, and paste these two. The key is yours: it streams to your room."
      >
        <SettingsCard>
          <SettingRow
            title="Status"
            description={
              room ? (
                <>
                  Your room is{' '}
                  <Box component={RouterLink} to={roomPath(room)} sx={{ color: 'rgb(var(--fs-text))' }}>
                    /live/{room}
                  </Box>
                  . Title, game and who can watch are set there, under Stream setup.
                </>
              ) : (
                'Goes live as soon as OBS connects with the key below.'
              )
            }
          >
            {status?.server_up === false ? (
              <Pill tone="warn">Not running</Pill>
            ) : status?.live ? (
              <Pill tone="red">Live · {status.viewers} watching</Pill>
            ) : (
              <Pill tone="off">Not live</Pill>
            )}
          </SettingRow>
          <SettingRow title="Server" stack>
            <SecretField value={key?.obs_server || ''} label="Server" />
          </SettingRow>
          <SettingRow title="Stream key" description="Anyone with the key can stream to your room." stack>
            <Box sx={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
              <SecretField value={key?.obs_stream_key || ''} secret label="Stream key" />
              <SButton startIcon={<RefreshGlyph />} onClick={regenerateKey}>
                Regenerate
              </SButton>
            </Box>
          </SettingRow>
          <SettingRow
            title="Recommended OBS settings"
            description="The encoder settings for the lowest possible latency."
          >
            <SButton onClick={() => setObsOpen(true)}>Show</SButton>
          </SettingRow>
          <Hint>
            {key?.custom_server ? (
              'OBS needs to reach the Server above.'
            ) : (
              <>
                OBS needs to reach TCP port <b>1935</b> on this server.
              </>
            )}
          </Hint>
        </SettingsCard>
      </SettingsSection>

      <SettingsSection
        title="Streamers"
        description="Administrators, and accounts with the Go live permission. Each has a room at /live/<username> and a stream key of their own, shown on their room."
      >
        <SettingsCard>
          {(streamers || []).map((m) => (
            <SettingRow
              key={m.username}
              icon={<Avatar name={m.name} size={28} />}
              title={m.name}
              description={`/live/${m.username}`}
              sx={{ py: '12px' }}
            >
              <SButton component={RouterLink} to={roomPath(m.username)}>
                Open room
              </SButton>
            </SettingRow>
          ))}
          <SettingRow title="Let someone stream" description="Give their account the Go live permission under Users.">
            <SButton onClick={onOpenUsers}>Open Users</SButton>
          </SettingRow>
          <SettingRow
            title="Streams at once"
            description="The most streams that can be live at the same time. One more is refused when OBS connects."
            stack
            setting="live_streaming.max_streams"
          >
            {limitInput('max_streams', 'Streams at once')}
          </SettingRow>
          <SettingRow
            title="Viewer limit"
            description="The most people who can watch at once, counting every live room together. Others see that the room is full, and get in when a spot opens. A room’s streamer, administrators and moderators always get in."
            stack
            setting="live_streaming.max_viewers"
          >
            {limitInput('max_viewers', 'Viewer limit')}
          </SettingRow>
        </SettingsCard>
      </SettingsSection>

      <SettingsSection
        title="Delivery"
        description="How viewers get the video. Switching while live moves everyone watching over within about 15 seconds."
      >
        <SettingsCard>
          <SettingRow
            title="Mode"
            description={
              fromBucket
                ? 'About 8–12 seconds behind. This server uploads the stream once to the S3 bucket, and viewers download it from there.'
                : 'About 1–3 seconds behind. Every viewer streams the video from this server.'
            }
            stack
            setting="live_streaming.delivery"
          >
            <Segmented
              label="Delivery"
              value={fromBucket ? 'bucket' : 'direct'}
              onChange={(v) => set('delivery', v)}
              options={[
                { value: 'direct', label: 'Low latency' },
                { value: 'bucket', label: 'Large audience', disabled: !bucketAvailable && !fromBucket },
              ]}
            />
          </SettingRow>
          {fromBucket && bucketAvailable && <BucketCheck />}
          {fromBucket ? (
            bucketAvailable ? (
              <Hint tone="warn">
                This server’s upload no longer limits how many can watch, but your bucket provider may charge for the
                data viewers download from it: at a 6 Mbps stream, each viewer downloads about <b>2.7 GB an hour</b>.
                Check your provider’s pricing for data downloaded from the bucket.
              </Hint>
            ) : (
              <Hint tone="warn">
                S3 storage isn’t set up on this server, so the stream is delivered with Low latency until it is. Set{' '}
                <b>S3_BUCKET</b> and its settings on the container.
              </Hint>
            )
          ) : (
            <Hint tone="warn">
              How many can watch depends on this server’s <b>upload speed</b>: each viewer takes about your OBS bitrate.
              At 6 Mbps, a 100 Mbps upload carries roughly <b>14 viewers</b>, and past that everyone buffers.{' '}
              {bucketAvailable
                ? 'For a bigger audience, use Large audience.'
                : 'Large audience, for a bigger one, needs S3 storage (S3_BUCKET).'}
            </Hint>
          )}
        </SettingsCard>
      </SettingsSection>

      <SettingsSection
        title="Viewer quality"
        description="Smaller pictures for viewers on slow connections. Each is made only while someone is watching it."
      >
        <SettingsCard>
          <SwitchRow
            id="live-qualities"
            setting="live_streaming.qualities"
            title="Offer lower qualities"
            description="Uses your server’s processor or graphics card while people watch them."
            checked={offering}
            onChange={(v) => set('qualities', v)}
          />
          <SettingRow
            nested
            title="Sizes"
            description="Only sizes smaller than the stream itself are offered."
            disabled={!offering}
            setting="live_streaming.quality_sizes"
          >
            <Box sx={{ display: 'flex', gap: '6px' }}>
              {SIZES.map((size) => (
                <ChipToggle
                  key={size}
                  selected={sizes.includes(size)}
                  disabled={!offering}
                  onClick={() =>
                    set(
                      'quality_sizes',
                      SIZES.filter((s) => (s === size ? !sizes.includes(s) : sizes.includes(s))),
                    )
                  }
                >
                  {size}p
                </ChipToggle>
              ))}
            </Box>
          </SettingRow>
          <SettingRow
            nested
            title="At the same time"
            description="Across every room. At the limit, viewers stay on Source."
            disabled={!offering}
            htmlFor="live-quality-max"
            setting="live_streaming.quality_max"
          >
            <SelectInput
              id="live-quality-max"
              value={String(atOnce)}
              disabled={!offering}
              onChange={(e) => set('quality_max', Number(e.target.value))}
              sx={{ width: 150 }}
            >
              {[...new Set([...SIZES_AT_ONCE, atOnce])]
                .sort((a, b) => a - b)
                .map((n) => (
                  <option key={n} value={String(n)}>
                    {n} {n === 1 ? 'size' : 'sizes'}
                  </option>
                ))}
            </SelectInput>
          </SettingRow>
        </SettingsCard>
        {offering && key?.sizes_on_gpu === false && (
          <Note tone="warn">
            This server has no graphics card set up for video, so each size keeps about 2 processor cores busy while
            it’s watched.
          </Note>
        )}
      </SettingsSection>

      {vodsAllowed ? (
        <SettingsSection
          title="Saving streams"
          description="Saved streams are VODs. They stay with the room, under Past streams, and never join your library: library scans, Videos, search and folders don’t pick them up."
        >
          <SettingsCard>
            <SwitchRow
              id="live-save-vods"
              setting="live_streaming.save_vods"
              title="Save streams as VODs"
              description="On by default. Each stream is kept when it ends, with its title, game and chat replay."
              checked={saving}
              onChange={(v) => set('save_vods', v)}
            />
            <SettingRow
              nested
              disabled={!saving}
              title="Where VODs are kept"
              description="Under the processed folder, apart from your video folders, so a library scan never finds them. With S3 storage on, they move to the bucket like library files."
              stack
            >
              <Box
                sx={{
                  ...monoSx,
                  px: '12px',
                  py: '9px',
                  borderRadius: '9px',
                  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.10)',
                  color: C.muted,
                }}
              >
                /processed/streams
              </Box>
            </SettingRow>
            <SettingRow
              nested
              disabled={!saving}
              title="Keep VODs for"
              description="Older ones are deleted with their chat."
              stack
              setting="live_streaming.vod_retention_days"
            >
              <Segmented
                label="Keep VODs for"
                value={RETENTION.some((r) => r.value === live.vod_retention_days) ? live.vod_retention_days : 0}
                onChange={(v) => set('vod_retention_days', v)}
                options={RETENTION}
              />
            </SettingRow>
            <SwitchRow
              nested
              disabled={!saving}
              id="live-keep-chat"
              setting="live_streaming.keep_chat"
              title="Keep the chat with each stream"
              description="Replays the chat beside the saved video, in time with it."
              checked={live.keep_chat !== false}
              onChange={(v) => set('keep_chat', v)}
            />
            <Hint>Each streamer can also turn saving off for one stream from their room, before or during it.</Hint>
          </SettingsCard>
        </SettingsSection>
      ) : (
        <SettingsSection title="Saving streams">
          <SettingsCard>
            <Hint>Saving streams as VODs is turned off on this server. Streams can be watched live only.</Hint>
          </SettingsCard>
        </SettingsSection>
      )}

      <SettingsSection
        title="Chat"
        description="Defaults for each stream. Moderators can change these from the chat while live."
      >
        <SettingsCard>
          <SwitchRow
            id="live-chat"
            setting="live_streaming.chat_enabled"
            title="Live chat"
            description="Viewers can talk while you stream."
            checked={live.chat_enabled !== false}
            onChange={(v) => set('chat_enabled', v)}
          />
          <SwitchRow
            id="live-guests"
            setting="live_streaming.guests_can_chat"
            title="Guests can chat"
            description="Signed-out viewers pick a nickname. They are muted and banned by IP address."
            checked={live.guests_can_chat !== false}
            onChange={(v) => set('guests_can_chat', v)}
            disabled={live.chat_enabled === false}
          />
          <SwitchRow
            id="live-emoji"
            setting="live_streaming.emoji_only"
            title="Emote-only mode"
            description="Messages must be emotes or emoji only."
            checked={live.emoji_only === true}
            onChange={(v) => set('emoji_only', v)}
            disabled={live.chat_enabled === false}
          />
          <SettingRow
            title="Slow mode"
            description="How long each viewer waits between messages. Moderators aren’t held to it."
            stack
            disabled={live.chat_enabled === false}
            setting="live_streaming.slow_mode"
          >
            <Segmented
              label="Slow mode"
              value={live.slow_mode || 0}
              onChange={(v) => set('slow_mode', v)}
              options={SLOW}
            />
          </SettingRow>
          <EmoteDownloadRow onAlert={onAlert} />
        </SettingsCard>
      </SettingsSection>

      <SettingsSection title="Announcements" description="Let people know when someone goes live.">
        <SettingsCard>
          <SwitchRow
            id="live-announce-discord"
            setting="live_streaming.announce_discord"
            title="Announce streams on Discord"
            description="Posts to your Discord webhook 15 seconds after someone goes live, with the stream’s title, game and a picture of the stream. Private rooms aren’t announced."
            checked={hasDiscord && live.announce_discord === true}
            onChange={(v) => set('announce_discord', v)}
            disabled={!hasDiscord}
          />
          {!hasDiscord && (
            <SettingRow title="No Discord webhook yet" description="Add one under Integrations to announce streams.">
              <SButton onClick={onOpenIntegrations}>Open Integrations</SButton>
            </SettingRow>
          )}
        </SettingsCard>
      </SettingsSection>

      <SettingsSection
        title="Moderators"
        description="Accounts with the Moderate live chat permission moderate every room. Administrators can too, and each streamer in their own room. Timeouts and bans apply in every room."
      >
        <SettingsCard>
          {moderators.map((m) => (
            <SettingRow key={m.username} icon={<Avatar name={m.name} size={28} />} title={m.name} sx={{ py: '12px' }}>
              <Box sx={{ fontSize: 13, color: C.muted }}>Moderator</Box>
            </SettingRow>
          ))}
          <SettingRow
            title={moderators.length ? 'Give the permission from Users.' : 'No moderators yet'}
            description={moderators.length ? null : 'Give an account the Moderate live chat permission under Users.'}
          >
            <SButton onClick={onOpenUsers}>Open Users</SButton>
          </SettingRow>
          <SettingRow title="Timed out and banned">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <Box sx={{ fontSize: 13, color: C.muted }}>
                {restrictions == null
                  ? ''
                  : `${restrictions.length} ${restrictions.length === 1 ? 'person' : 'people'}`}
              </Box>
              <SButton onClick={() => setRestrictionsOpen(true)}>Manage</SButton>
            </Box>
          </SettingRow>
        </SettingsCard>
      </SettingsSection>
      <ObsSettingsDialog open={obsOpen} onClose={() => setObsOpen(false)} />
      <RestrictionsDialog
        open={restrictionsOpen}
        onClose={() => {
          setRestrictionsOpen(false)
          loadRestrictions()
        }}
      />
    </SettingsPage>
  )
}
