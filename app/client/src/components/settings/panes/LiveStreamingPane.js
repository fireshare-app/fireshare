import React from 'react'
import Box from '@mui/material/Box'
import {
  SettingsPage,
  SettingsSection,
  SettingsCard,
  SettingRow,
  SwitchRow,
  SButton,
  IconBtn,
  TextInput,
  SelectInput,
  Segmented,
  Pill,
  monoSx,
  SETTINGS_COLORS as C,
} from '../SettingsUI'
import { CopyIcon, EyeIcon, EyeOffIcon, InfoIcon } from '../settingsIcons'
import { LiveStreamService } from '../../../services'
import { copyToClipboard, getSetting } from '../../../common/utils'
import { Avatar, roomUrl } from '../../live/liveUi'
import { RestrictionsDialog } from '../../live/ChatPanel'
import ObsSettingsDialog from '../../live/ObsSettingsDialog'

// Settings › Live streaming: OBS's server and key, the room (title, who can
// watch), saving streams as VODs, the chat's defaults and who moderates it. The
// stream key and the private link are secrets kept apart from config.json, so
// they are read and changed here through their own routes, not saved with the
// rest of the page.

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

function SecretField({ value, secret, label }) {
  const [shown, setShown] = React.useState(!secret)
  const [copied, setCopied] = React.useState(false)
  const display = shown ? value : value ? value.replace(/(key=).*/, (_, k) => k + '•'.repeat(12)) : ''
  return (
    <Box
      sx={{
        display: 'flex',
        alignItems: 'center',
        gap: '2px',
        height: 38,
        pl: '12px',
        pr: '3px',
        borderRadius: '9px',
        border: '1px solid rgba(255, 255, 255, 0.16)',
        bgcolor: 'rgba(255, 255, 255, 0.04)',
        width: { xs: '100%', sm: 320 },
        minWidth: 0,
      }}
    >
      <Box
        sx={{ ...monoSx, flex: 1, minWidth: 0, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}
        aria-label={label}
      >
        {display || '…'}
      </Box>
      {secret && (
        <IconBtn size={30} aria-label={shown ? `Hide ${label}` : `Show ${label}`} onClick={() => setShown((s) => !s)}>
          {shown ? <EyeOffIcon /> : <EyeIcon />}
        </IconBtn>
      )}
      <IconBtn
        size={30}
        aria-label={copied ? 'Copied' : `Copy ${label}`}
        onClick={() => {
          copyToClipboard(value)
          setCopied(true)
          setTimeout(() => setCopied(false), 1500)
        }}
      >
        <CopyIcon />
      </IconBtn>
    </Box>
  )
}

const RefreshGlyph = () => (
  <Box component="svg" viewBox="0 0 24 24" sx={{ fill: 'none', stroke: 'currentColor', strokeWidth: 1.8 }}>
    <path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7" />
  </Box>
)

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
        '& b': { color: '#fff' },
        '& svg': { mt: '2px', flexShrink: 0, color: tone === 'warn' ? C.warn : 'inherit' },
      }}
    >
      <InfoIcon size={16} />
      <Box>{children}</Box>
    </Box>
  )
}

// The title and game are the room's, which the streamer also changes from the live
// page, so they are saved on their own as each field is left, not with the rest
// of the page (whose copy could be older than what the streamer set meanwhile).
function RoomField({ field, value, placeholder, onSaved, onAlert }) {
  const [text, setText] = React.useState(value ?? '')
  const [editing, setEditing] = React.useState(false)
  React.useEffect(() => {
    if (!editing) setText(value ?? '')
  }, [value, editing])
  const commit = async () => {
    setEditing(false)
    const next = text.trim()
    if (value == null || next === (value || '')) return
    try {
      await LiveStreamService.updateRoom({ [field]: next })
      onSaved?.()
    } catch {
      setText(value || '')
      onAlert?.({ open: true, type: 'error', message: `The ${field} could not be saved.` })
    }
  }
  return (
    <TextInput
      value={text}
      placeholder={placeholder}
      disabled={value == null}
      onFocus={() => setEditing(true)}
      onChange={(e) => setText(e.target.value.slice(0, 256))}
      onBlur={commit}
      onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
      sx={{ width: { xs: '100%', sm: 320 } }}
    />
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

export default function LiveStreamingPane({ draft, patch, onAlert, onOpenUsers }) {
  const live = draft.live_streaming || {}
  const set = (key, value) => patch('live_streaming', key, value)
  const [key, setKey] = React.useState(null)
  const [roomToken, setRoomToken] = React.useState(null)
  const [status, setStatus] = React.useState(null)
  const [mods, setMods] = React.useState(null)
  const [restrictions, setRestrictions] = React.useState(null)
  const [restrictionsOpen, setRestrictionsOpen] = React.useState(false)
  const [obsOpen, setObsOpen] = React.useState(false)

  const refreshStatus = React.useCallback(() => {
    LiveStreamService.getStatus()
      .then((r) => setStatus(r.data))
      .catch(() => setStatus(null))
  }, [])

  const loadRestrictions = React.useCallback(() => {
    LiveStreamService.getRestrictions()
      .then((r) => setRestrictions(r.data))
      .catch(() => setRestrictions([]))
  }, [])

  React.useEffect(() => {
    LiveStreamService.getKey()
      .then((r) => setKey(r.data))
      .catch(() => setKey(null))
    LiveStreamService.getRoomLink()
      .then((r) => setRoomToken(r.data.token))
      .catch(() => {})
    LiveStreamService.getModerators()
      .then((r) => setMods(r.data))
      .catch(() => setMods([]))
    loadRestrictions()
    refreshStatus()
    const t = setInterval(refreshStatus, 10000)
    return () => clearInterval(t)
  }, [loadRestrictions, refreshStatus])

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
  const regenerateLink = async () => {
    if (
      !window.confirm(
        'Make a new private link? The old link stops working, and anyone watching with it is disconnected.',
      )
    )
      return
    try {
      setRoomToken((await LiveStreamService.regenerateRoomLink()).data.token)
    } catch {
      onAlert?.({ open: true, type: 'error', message: 'The link could not be changed.' })
    }
  }

  const admins = (mods || []).filter((m) => m.admin)
  const moderators = (mods || []).filter((m) => !m.admin)
  const isPrivate = live.access === 'private'
  // ENABLE_LIVE_VODS=false: this server never keeps a stream, so there is nothing to set.
  const vodsAllowed = getSetting('ui_config')?.live_vods_allowed !== false
  const saving = live.save_vods !== false
  const bucketAvailable = Boolean(key?.bucket_available)
  const fromBucket = live.delivery === 'bucket'

  return (
    <SettingsPage
      title="Live streaming"
      description="Stream from OBS to a room on this server, with live chat beside it."
    >
      <SettingsSection
        title="Stream from OBS"
        description="In OBS, open Settings › Stream, choose Custom, and paste these two."
      >
        <SettingsCard>
          <SettingRow title="Status" description="Goes live as soon as OBS connects with the key below.">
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
          <SettingRow title="Stream key" description="Anyone with the key can stream here." stack>
            <Box sx={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
              <SecretField value={key?.obs_stream_key || ''} secret label="Stream key" />
              <SButton startIcon={<RefreshGlyph />} onClick={regenerateKey}>
                Regenerate
              </SButton>
            </Box>
          </SettingRow>
          <SettingRow
            title="Recommended OBS settings"
            description="The encoder settings that keep viewers about 2 seconds behind you."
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

      <SettingsSection title="Room" description="What viewers see, and who can get in.">
        <SettingsCard>
          <SettingRow
            title="Stream title"
            description={
              status?.live
                ? 'Shown on the room and on its VOD. Changes the stream on now, as you leave the field.'
                : 'Shown on the room and on its VOD. Saved as you leave the field.'
            }
            stack
          >
            <RoomField
              field="title"
              value={status ? status.title : null}
              placeholder="What are you streaming?"
              onSaved={refreshStatus}
              onAlert={onAlert}
            />
          </SettingRow>
          <SettingRow title="Game" stack>
            <RoomField
              field="game"
              value={status ? status.game : null}
              placeholder="Optional"
              onSaved={refreshStatus}
              onAlert={onAlert}
            />
          </SettingRow>
          <SettingRow
            title="Streamer"
            description="The account the room is named for. It can edit and delete the VODs, as administrators can."
            stack
            setting="live_streaming.streamer"
          >
            <SelectInput
              value={live.streamer || ''}
              onChange={(e) => set('streamer', e.target.value)}
              sx={{ width: { xs: '100%', sm: 320 } }}
            >
              <option value="">The first administrator</option>
              {admins.map((a) => (
                <option key={a.username} value={a.username}>
                  {a.name}
                </option>
              ))}
            </SelectInput>
          </SettingRow>
          <SettingRow
            title="Viewer limit"
            description="The most people who can watch at once. Others see that the room is full, and get in when a spot opens. The streamer, administrators and moderators always get in."
            stack
            setting="live_streaming.max_viewers"
          >
            <TextInput
              type="number"
              min={0}
              step={1}
              aria-label="Viewer limit"
              placeholder="No limit"
              value={live.max_viewers ? String(live.max_viewers) : ''}
              onChange={(e) => {
                const n = parseInt(e.target.value, 10)
                set('max_viewers', Number.isFinite(n) && n > 0 ? n : 0)
              }}
              sx={{ width: { xs: '100%', sm: 160 } }}
            />
          </SettingRow>
          <SettingRow
            title="Who can watch"
            description={
              isPrivate
                ? 'A private room is left out of the sidebar. Only people with its link get in, and administrators.'
                : 'Anyone who can browse this Fireshare. With “Require login to browse” on, that means signed-in accounts.'
            }
            stack
            setting="live_streaming.access"
          >
            <Segmented
              label="Who can watch"
              value={isPrivate ? 'private' : 'public'}
              onChange={(v) => set('access', v)}
              options={[
                { value: 'public', label: 'Public' },
                { value: 'private', label: 'Private link' },
              ]}
            />
          </SettingRow>
          {isPrivate && (
            <SettingRow
              nested
              title="Private link"
              description="A new link stops the old one and disconnects anyone watching with it."
              stack
            >
              <Box sx={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
                <SecretField value={roomToken ? roomUrl(roomToken) : ''} label="Private link" />
                <SButton startIcon={<RefreshGlyph />} onClick={regenerateLink}>
                  New link
                </SButton>
              </Box>
            </SettingRow>
          )}
        </SettingsCard>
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
                  border: '1px solid rgba(255,255,255,0.10)',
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
            <Hint>The streamer can also turn saving off for one stream from the live page, before or during it.</Hint>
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
            title="Emoji-only mode"
            description="Messages must be emoji only."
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
        </SettingsCard>
      </SettingsSection>

      <SettingsSection
        title="Moderators"
        description="Accounts with the Moderate live chat permission. Administrators and the streamer can always moderate."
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
          <SettingRow title="Muted and banned">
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
