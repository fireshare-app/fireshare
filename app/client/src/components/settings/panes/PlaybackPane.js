import React from 'react'
import Box from '@mui/material/Box'
import {
  SettingsPage,
  SettingsSection,
  SettingsCard,
  SettingRow,
  SettingSwitch,
  SwitchRow,
  SelectInput,
  Note,
  IconTile,
  SButton,
  SETTINGS_COLORS as C,
} from '../SettingsUI'
import { LayersIcon, ChevronRightIcon } from '../settingsIcons'

// What viewers get when they press play. These apply whether or not the server
// transcodes, which is why they are not on the Transcoding page.
const QUALITIES = ['1080p', '720p', '480p']

export default function PlaybackPane({ draft, patch, transcodingEnabled, qualities, onOpenTranscoding }) {
  const ui = draft.ui_config || {}
  const setUi = (key) => (value) => patch('ui_config', key, value)
  const defaultQuality = ui.default_quality || 'source'
  // The qualities the server's TRANSCODE_QUALITIES allows, plus the one already chosen
  // so the list still shows it.
  const startingQualities = QUALITIES.filter((q) => !qualities || qualities.includes(q) || q === defaultQuality)

  return (
    <SettingsPage
      title="Playback"
      description="How videos start for everyone who watches on this server. Viewers can still change quality in the player."
    >
      <SettingsSection title="Player">
        <SettingsCard>
          <SwitchRow
            id="autoplay"
            title="Autoplay videos"
            description="Start playing as soon as a video's page opens."
            checked={Boolean(ui.autoplay)}
            onChange={setUi('autoplay')}
          />
          <SwitchRow
            id="show-suggestions"
            title="Show suggested videos"
            description="Offer more videos to watch next on a video's page."
            checked={ui.show_suggestions !== false}
            onChange={setUi('show_suggestions')}
          />
        </SettingsCard>
      </SettingsSection>

      <SettingsSection title="Quality">
        <SettingsCard>
          <SettingRow
            title="Starting quality"
            description="Auto starts each viewer on the best quality their connection and device can play, up to the source, and steps down and back up as their connection changes. A fixed quality starts there, or on the next one down when a video doesn't have it; a video that hasn't been transcoded, or whose source is no larger, plays its source. Viewers who pick a quality or Auto in the player keep their choice."
            htmlFor="default-quality"
            top
            stack
          >
            <SelectInput
              id="default-quality"
              value={defaultQuality}
              onChange={(e) => setUi('default_quality')(e.target.value)}
              sx={{ width: { xs: '100%', sm: 180 } }}
            >
              <option value="source">Auto</option>
              {startingQualities.map((q) => (
                <option key={q} value={q}>
                  {q}
                </option>
              ))}
            </SelectInput>
          </SettingRow>
          <SettingRow
            title="Prefer hardware decoding"
            htmlFor="hardware-decode-fallback"
            top
            description={
              <>
                When a browser would decode a video's source in software, start on the best quality it can decode in
                hardware instead, so large sources don't stutter.
                <Box component="details" sx={{ mt: 1 }}>
                  <Box component="summary" sx={{ fontSize: 13, fontWeight: 500, color: C.link, cursor: 'pointer' }}>
                    When does this matter?
                  </Box>
                  <Box sx={{ mt: '6px' }}>
                    Firefox on Windows decodes AV1 in software unless Microsoft's AV1 Video Extension is installed. Turn
                    this off to start on the starting quality whenever the browser can play it at all.
                  </Box>
                </Box>
              </>
            }
          >
            <SettingSwitch
              id="hardware-decode-fallback"
              checked={ui.hardware_decode_fallback !== false}
              onChange={setUi('hardware_decode_fallback')}
            />
          </SettingRow>
        </SettingsCard>
      </SettingsSection>

      <Note
        tone="info"
        sx={{ alignItems: 'center' }}
        icon={
          <IconTile size={32}>
            <LayersIcon size={18} />
          </IconTile>
        }
        action={
          <SButton size="sm" onClick={onOpenTranscoding} endIcon={<ChevronRightIcon />}>
            Transcoding settings
          </SButton>
        }
      >
        <Box sx={{ fontSize: 13, lineHeight: 1.5, color: '#CDD2D7' }}>
          {transcodingEnabled
            ? 'Lower qualities come from transcoding, which is on for this server.'
            : 'Lower qualities come from transcoding, which is off on this server, so every video plays its source.'}
        </Box>
      </Note>
    </SettingsPage>
  )
}
