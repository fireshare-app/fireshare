import React from 'react'
import Box from '@mui/material/Box'
import {
  SettingsPage,
  SettingsSection,
  SettingsCard,
  SettingRow,
  SwitchRow,
  SelectInput,
  TextInput,
  ChipToggle,
  IconTile,
  Pill,
  SButton,
  monoSx,
  SETTINGS_COLORS as C,
  LockNote,
} from '../SettingsUI'
import { LayersIcon, PlayIcon, StopIcon } from '../settingsIcons'
import { TONEMAP_LABELS, deviceLabel, OperatorInfo } from '../../modal/TonemapCompareModal'
import { ConfigService } from '../../../services'
import { SettingLocksContext } from '../../../common/settingLocks'
import { formatSize } from '../../../common/utils'

const QUALITIES = [
  { key: 'enable_1080p', label: '1080p' },
  { key: 'enable_720p', label: '720p' },
  { key: 'enable_480p', label: '480p' },
]

function StatusCard({ status, onAlert }) {
  const { enabled, gpu_enabled: gpu, is_running: running } = status

  const start = async () => {
    try {
      await ConfigService.startTranscoding()
    } catch (err) {
      onAlert({ open: true, type: 'error', message: err.response?.data || 'Failed to start' })
    }
  }
  const cancel = async () => {
    try {
      await ConfigService.cancelTranscoding()
      window.dispatchEvent(new Event('transcodingCancelled'))
    } catch (err) {
      onAlert({ open: true, type: 'error', message: err.response?.data || 'Failed to cancel' })
    }
  }

  return (
    <SettingsCard sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap', p: '20px' }}>
      <IconTile size={44} tone={enabled ? 'blue' : 'muted'}>
        <LayersIcon size={22} />
      </IconTile>
      <Box sx={{ flex: '1 1 260px', minWidth: 0 }}>
        <Box sx={{ fontSize: 16, fontWeight: 600 }}>{enabled ? 'Transcoding is on' : 'Transcoding is off'}</Box>
        {enabled ? (
          <Box sx={{ display: 'flex', gap: '6px', flexWrap: 'wrap', mt: 1 }}>
            <Pill tone="on">{gpu ? 'GPU encoding' : 'CPU encoding'}</Pill>
            {running ? <Pill tone="on">Running</Pill> : <Pill tone="off">Idle</Pill>}
          </Box>
        ) : (
          <Box sx={{ mt: '4px', fontSize: 13, lineHeight: 1.55, color: C.muted }}>
            Set{' '}
            <Box component="span" sx={{ ...monoSx, color: C.soft }}>
              ENABLE_TRANSCODING=true
            </Box>{' '}
            on the container and restart it to make lower-quality copies of each video.
          </Box>
        )}
      </Box>
      {enabled &&
        (running ? (
          <SButton variant="danger" startIcon={<StopIcon />} onClick={cancel}>
            Cancel transcoding
          </SButton>
        ) : (
          <SButton variant="primary" startIcon={<PlayIcon />} onClick={start}>
            Transcode all videos
          </SButton>
        ))}
    </SettingsCard>
  )
}

// The variable that sets each live transcoding setting, which Settings can't change then.
const LIVE_ENV = {
  live_gpu: 'LIVE_TRANSCODE_GPU',
  live_cpu: 'LIVE_TRANSCODE_CPU',
  live_max_streams: 'LIVE_TRANSCODE_MAX_STREAMS',
  live_cache: 'LIVE_TRANSCODE_CACHE',
  live_cache_size_gb: 'LIVE_TRANSCODE_CACHE_SIZE_GB',
  live_cache_storage: 'LIVE_TRANSCODE_CACHE_STORAGE',
}

const envNote = (key) => (
  <>
    {' '}
    Set by{' '}
    <Box component="span" sx={{ ...monoSx, color: C.soft }}>
      {LIVE_ENV[key]}
    </Box>
    .
  </>
)

function QualityChips({ qualities, t, set, label }) {
  const locks = React.useContext(SettingLocksContext) || {}
  return (
    <Box role="group" aria-label={label} sx={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
      {qualities.map((q) => (
        <ChipToggle
          key={q.key}
          selected={t[q.key] !== false}
          disabled={Boolean(locks[`transcoding.${q.key}`])}
          onClick={() => set(q.key)(t[q.key] === false)}
        >
          {q.label}
        </ChipToggle>
      ))}
    </Box>
  )
}

/**
 * How much the cache holds, with a button that empties it. Clearing asks once, and keeps
 * the qualities being streamed right now.
 */
function CacheUsageRow({ live, cacheOn, sizeGb, onAlert }) {
  const [usage, setUsage] = React.useState(null)
  const [confirming, setConfirming] = React.useState(false)
  const [clearing, setClearing] = React.useState(false)

  // Read again whenever Settings has the live status again, as after a save.
  React.useEffect(() => {
    let current = true
    ConfigService.getLiveCacheUsage()
      .then((res) => current && setUsage(res.data))
      .catch(() => current && setUsage(null))
    return () => {
      current = false
    }
  }, [live])

  const clear = async () => {
    setClearing(true)
    try {
      const { data } = await ConfigService.clearLiveCache()
      setUsage(data.usage)
      const kept = []
      if (data.in_use) kept.push(`${data.in_use} being streamed now`)
      if (data.failed) kept.push(`${data.failed} the S3 bucket wouldn't delete yet`)
      onAlert({
        open: true,
        type: data.failed ? 'warning' : 'success',
        message: kept.length ? `Cache cleared, except ${kept.join(' and ')}.` : 'Cache cleared.',
      })
    } catch (err) {
      onAlert({ open: true, type: 'error', message: err.response?.data || 'Could not clear the cache.' })
    }
    setClearing(false)
    setConfirming(false)
  }

  const used = usage?.used_bytes || 0
  const description = !usage
    ? 'How much the cache holds now.'
    : used
      ? `${formatSize(used)}${cacheOn ? ` of ${sizeGb} GB` : ''}, from ${usage.videos} ${usage.videos === 1 ? 'video' : 'videos'}.` +
        (cacheOn ? '' : " With the cache off, it's deleted once nobody is watching.")
      : 'Empty.'

  return (
    <SettingRow
      title="In the cache now"
      description={
        confirming
          ? `Delete ${formatSize(used)} of transcoded segments? Videos being watched right now keep theirs.`
          : description
      }
      nested
    >
      {confirming ? (
        <Box sx={{ display: 'flex', gap: '8px' }}>
          <SButton size="sm" variant="ghost" onClick={() => setConfirming(false)} disabled={clearing}>
            Cancel
          </SButton>
          <SButton size="sm" variant="danger" onClick={clear} disabled={clearing}>
            {clearing ? 'Clearing…' : 'Clear it'}
          </SButton>
        </Box>
      ) : (
        <SButton size="sm" onClick={() => setConfirming(true)} disabled={!used}>
          Clear cache
        </SButton>
      )}
    </SettingRow>
  )
}

function LiveSection({ live, t, set, qualities, showQualities, onAlert }) {
  const running = Boolean(live?.mode)
  const locked = new Set(live?.locked || [])
  const env = live?.env || {}
  const cache = live?.cache || {}
  const gpuAvailable = live?.gpu_available !== false
  // A setting an environment variable holds shows the value that applies.
  const value = (key, applied, stored) => (locked.has(key) ? applied : stored)
  const gpuOn = gpuAvailable && value('live_gpu', live?.gpu_requested, t.live_gpu === true)
  const cpuOn = value('live_cpu', live?.cpu_requested, t.live_cpu === true)
  const gpuBroken = gpuOn && live?.gpu_works === false
  const on = gpuOn || cpuOn
  const autoStreams = live?.auto_max_streams?.[gpuOn && !gpuBroken ? 'gpu' : 'cpu']
  const streams = value('live_max_streams', env.live_max_streams, t.live_max_streams ?? '')
  const cacheOn = value('live_cache', cache.enabled, t.live_cache !== false)
  const sizeGb = value('live_cache_size_gb', cache.size_gb, t.live_cache_size_gb ?? 10)
  const storage = value('live_cache_storage', cache.storage, t.live_cache_storage || 'local')

  return (
    <SettingsSection
      title="Live transcoding"
      description="Transcode the lower qualities while they're watched, instead of storing a copy of each."
    >
      <SettingsCard>
        <SettingRow
          title={running ? 'Live transcoding is on' : 'Live transcoding is off'}
          description={
            running ? (
              <>
                No quality copies are made while it's on, except for a video you transcode from its menu. Copies
                already made keep playing and spare the {live.mode.toUpperCase()} the work. HDR videos still get
                their SDR copy, which their qualities are streamed from.
                {gpuBroken && ' NVENC could not encode on this server, so the CPU is used.'}
              </>
            ) : (
              'Turn on the GPU or the CPU below. The GPU is used over the CPU when both are on.'
            )
          }
          top
        >
          {running && (
            <Box sx={{ display: 'flex', gap: '6px', flexWrap: 'wrap', justifyContent: 'flex-end' }}>
              <Pill tone="on">{live.mode === 'gpu' ? 'GPU' : 'CPU'}</Pill>
              <Pill tone={live.active_streams ? 'on' : 'off'}>
                {live.active_streams || 0} of {live.max_streams} streams
              </Pill>
            </Box>
          )}
        </SettingRow>
        <SwitchRow
          id="live-gpu"
          title="Transcode on the GPU"
          description={
            <>
              With NVENC on an NVIDIA GPU.
              {gpuAvailable ? ' Used over the CPU when both are on.' : ' The lite image has no GPU encoder.'}
              {gpuBroken && ' NVENC could not encode on this server.'}
              {locked.has('live_gpu') && envNote('live_gpu')}
            </>
          }
          checked={gpuOn}
          onChange={set('live_gpu')}
          disabled={!gpuAvailable || locked.has('live_gpu')}
        />
        <SwitchRow
          id="live-cpu"
          title="Transcode on the CPU"
          description={
            <>
              For a server without a GPU, or when it can't encode. Leave it off if this CPU can't keep up.
              {locked.has('live_cpu') && envNote('live_cpu')}
            </>
          }
          checked={cpuOn}
          onChange={set('live_cpu')}
          disabled={locked.has('live_cpu')}
        />
        {on && (
          <SettingRow
            title="Streams at once"
            description={
              <>
                How many videos can be transcoded at the same time, for every viewer together. Leave it empty to
                let the server pick{autoStreams ? ` (${autoStreams})` : ''}.
                {locked.has('live_max_streams') && envNote('live_max_streams')}
              </>
            }
            htmlFor="live-max-streams"
            disabled={locked.has('live_max_streams')}
          >
            <TextInput
              id="live-max-streams"
              type="number"
              min="1"
              step="1"
              placeholder={autoStreams ? `Auto (${autoStreams})` : 'Auto'}
              value={streams}
              disabled={locked.has('live_max_streams')}
              onChange={(e) => {
                const n = parseInt(e.target.value, 10)
                set('live_max_streams')(n >= 1 ? n : null)
              }}
              sx={{ width: 100 }}
            />
          </SettingRow>
        )}
        {on && showQualities && qualities.length > 0 && (
          <SettingRow title="Qualities" description="The qualities offered below each video's own size." stack>
            <QualityChips qualities={qualities} t={t} set={set} label="Qualities" />
          </SettingRow>
        )}
        {on && (
          <>
            <SwitchRow
              id="live-cache"
              title="Keep what's been transcoded"
              description={
                <>
                  Save the streamed segments, so the next viewer doesn't make them again. Once the cache is full,
                  the videos watched longest ago go first.
                  {locked.has('live_cache') && envNote('live_cache')}
                </>
              }
              checked={cacheOn}
              onChange={set('live_cache')}
              disabled={locked.has('live_cache')}
            />
            <SettingRow
              title="Cache size"
              description={<>How much it keeps, in GB.{locked.has('live_cache_size_gb') && envNote('live_cache_size_gb')}</>}
              htmlFor="live-cache-size"
              disabled={!cacheOn || locked.has('live_cache_size_gb')}
              nested
            >
              <TextInput
                id="live-cache-size"
                type="number"
                min="1"
                step="1"
                value={sizeGb}
                disabled={!cacheOn || locked.has('live_cache_size_gb')}
                onChange={(e) => {
                  const n = Number(e.target.value)
                  set('live_cache_size_gb')(e.target.value === '' || !(n > 0) ? 10 : n)
                }}
                sx={{ width: 100 }}
              />
            </SettingRow>
            <SettingRow
              title="Keep it in"
              description={
                <>
                  {live?.s3_available
                    ? 'The S3 bucket saves local disk; segments are fetched back through this server as they play.'
                    : 'The S3 bucket can hold it once S3 storage is set up.'}
                  {locked.has('live_cache_storage') && envNote('live_cache_storage')}
                </>
              }
              htmlFor="live-cache-storage"
              disabled={!cacheOn || locked.has('live_cache_storage')}
              nested
              stack
            >
              <SelectInput
                id="live-cache-storage"
                value={storage}
                disabled={!cacheOn || locked.has('live_cache_storage')}
                onChange={(e) => set('live_cache_storage')(e.target.value)}
                sx={{ width: { xs: '100%', sm: 180 } }}
              >
                <option value="local">Local disk</option>
                <option value="s3" disabled={!live?.s3_available}>
                  S3 bucket
                </option>
              </SelectInput>
            </SettingRow>
            <CacheUsageRow live={live} cacheOn={cacheOn} sizeGb={cache.size_gb ?? sizeGb} onAlert={onAlert} />
          </>
        )}
      </SettingsCard>
    </SettingsSection>
  )
}

export default function TranscodingPane({ draft, patch, status, tonemapCaps, onAlert }) {
  const t = draft.transcoding || {}
  const set = (key) => (value) => patch('transcoding', key, value)
  const tonemapValue = t.tonemap_default || 'auto'
  const tonemapShown = t.tonemap_default && t.tonemap_default !== 'auto' ? t.tonemap_default : tonemapCaps?.auto_default
  // The server's TRANSCODE_QUALITIES can leave some out; those are never made.
  const qualities = QUALITIES.filter((q) => !status.qualities || status.qualities.includes(q.label))
  // Each quality has its own variable (TRANSCODE_ENABLE_1080P and so on).
  const locks = React.useContext(SettingLocksContext) || {}
  const qualityLock = (q) => locks[`transcoding.${q.key}`] || null

  return (
    <SettingsPage
      title="Transcoding"
      description="Make lower-quality copies of each video, so it streams smoothly on any connection."
    >
      <StatusCard status={status} onAlert={onAlert} />

      <LiveSection
        live={status.live}
        t={t}
        set={set}
        qualities={qualities}
        showQualities={!status.enabled}
        onAlert={onAlert}
      />

      {status.enabled && (
        <>
          <SettingsSection title="Output">
            <SettingsCard>
              <SettingRow
                title="Encoder"
                description="The codec new copies are made in. Auto picks one for this server's hardware."
                htmlFor="encoder-preference"
                setting="transcoding.encoder_preference"
                stack
              >
                <SelectInput
                  id="encoder-preference"
                  value={t.encoder_preference || 'auto'}
                  onChange={(e) => set('encoder_preference')(e.target.value)}
                  sx={{ width: { xs: '100%', sm: 180 } }}
                >
                  <option value="auto">Auto</option>
                  <option value="h264">H.264</option>
                  <option value="av1">AV1</option>
                </SelectInput>
              </SettingRow>
              <SettingRow
                title={status.live?.mode ? 'Qualities' : 'Qualities to make'}
                description={
                  <>
                    {status.live?.mode
                      ? 'Live transcoding streams these below each video’s own size.'
                      : qualities.length === QUALITIES.length
                      ? 'Each one is a copy of the video at that size.'
                      : qualities.length
                        ? 'Each one is a copy of the video at that size. Only these are available on this server.'
                        : 'No qualities are available on this server.'}
                    {qualities.filter(qualityLock).map((q) => (
                      <LockNote key={q.key} lock={qualityLock(q)} />
                    ))}
                  </>
                }
                stack
              >
                {qualities.length > 0 && (
                  <QualityChips
                    qualities={qualities}
                    t={t}
                    set={set}
                    label={status.live?.mode ? 'Qualities' : 'Qualities to make'}
                  />
                )}
              </SettingRow>
              <SwitchRow
                id="auto-transcode"
                setting="transcoding.auto_transcode"
                title="Transcode new videos automatically"
                description={
                  status.live?.mode
                    ? "With live transcoding on, this only makes HDR videos' SDR copies as they're added."
                    : "Start on each video as it's added. Off, nothing is transcoded until you run it."
                }
                checked={t.auto_transcode !== false}
                onChange={set('auto_transcode')}
              />
            </SettingsCard>
          </SettingsSection>

          <SettingsSection
            title="HDR"
            description="How HDR video is converted to SDR for screens and browsers that can't show it."
          >
            <SettingsCard>
              <SettingRow
                title={
                  <>
                    Tone mapping
                    <OperatorInfo operator={tonemapShown} />
                  </>
                }
                description="Auto uses bt.2390 on a GPU and hable otherwise. You can compare operators and change one video's in its editor."
                htmlFor="tonemap-default"
                setting="transcoding.tonemap_default"
                top
                stack
              >
                <SelectInput
                  id="tonemap-default"
                  value={tonemapValue}
                  onChange={(e) => set('tonemap_default')(e.target.value)}
                  sx={{ width: { xs: '100%', sm: 220 } }}
                >
                  <option value="auto">
                    Auto{tonemapCaps ? ` (${tonemapCaps.auto_default || 'none available'})` : ''}
                  </option>
                  {(tonemapCaps?.operators || []).map((op) => (
                    <option key={op.id} value={op.id} disabled={!op.available}>
                      {TONEMAP_LABELS[op.id] || op.id}
                      {deviceLabel(op) ? ` · ${deviceLabel(op)}` : ''}
                      {op.note ? ` – ${op.note}` : ''}
                    </option>
                  ))}
                </SelectInput>
              </SettingRow>
              <SwitchRow
                id="auto-tonemap"
                setting="transcoding.auto_tonemap"
                title="Tone map HDR videos automatically"
                description="Convert HDR videos to SDR as they're transcoded."
                checked={t.auto_tonemap === true}
                onChange={set('auto_tonemap')}
              />
            </SettingsCard>
          </SettingsSection>
        </>
      )}
    </SettingsPage>
  )
}
