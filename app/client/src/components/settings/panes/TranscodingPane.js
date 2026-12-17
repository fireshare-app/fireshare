import React from 'react'
import Box from '@mui/material/Box'
import {
  SettingsPage,
  SettingsSection,
  SettingsCard,
  SettingRow,
  SwitchRow,
  SelectInput,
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
                title="Qualities to make"
                description={
                  <>
                    {qualities.length === QUALITIES.length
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
                  <Box role="group" aria-label="Qualities to make" sx={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                    {qualities.map((q) => (
                      <ChipToggle
                        key={q.key}
                        selected={t[q.key] !== false}
                        disabled={Boolean(qualityLock(q))}
                        onClick={() => set(q.key)(t[q.key] === false)}
                      >
                        {q.label}
                      </ChipToggle>
                    ))}
                  </Box>
                )}
              </SettingRow>
              <SwitchRow
                id="auto-transcode"
                setting="transcoding.auto_transcode"
                title="Transcode new videos automatically"
                description="Start on each video as it's added. Off, nothing is transcoded until you run it."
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
