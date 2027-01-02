import React from 'react'
import { SettingsPage, SettingsSection, SettingsCard, SettingRow, Segmented } from '../SettingsUI'
import DateCardPicker from '../DateCardPicker'
import ThemePicker from '../ThemePicker'

export default function ThemePane({ draft, patch }) {
  const ui = draft.ui_config || {}
  const setUi = (key) => (value) => patch('ui_config', key, value)

  return (
    <SettingsPage title="Theme" description="How Fireshare looks, for everyone.">
      <SettingsSection title="Appearance">
        <SettingsCard>
          <ThemePicker setting="ui_config.theme" value={ui.theme} onChange={setUi('theme')} />
        </SettingsCard>
      </SettingsSection>

      <SettingsSection title="Home page">
        <SettingsCard>
          <SettingRow
            title="Layout"
            description={
              ui.home_layout === 'sections'
                ? 'Each day is a section of its own, starting with its date, for everyone.'
                : 'Every day runs on from the one before it, for everyone.'
            }
            setting="ui_config.home_layout"
            stack
          >
            <Segmented
              label="Layout"
              value={ui.home_layout === 'sections' ? 'sections' : 'waterfall'}
              onChange={setUi('home_layout')}
              options={[
                { value: 'waterfall', label: 'Waterfall' },
                { value: 'sections', label: 'Sectioned Waterfall' },
              ]}
            />
          </SettingRow>
          <DateCardPicker
            darkens={ui.home_layout !== 'sections'}
            setting="ui_config.home_date_cards"
            value={ui.home_date_cards}
            onChange={setUi('home_date_cards')}
          />
        </SettingsCard>
      </SettingsSection>
    </SettingsPage>
  )
}
