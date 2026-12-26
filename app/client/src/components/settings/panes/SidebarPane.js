import React from 'react'
import Box from '@mui/material/Box'
import { SettingsPage, SettingsSection, SettingsCard, SwitchRow, LockNote, SETTINGS_COLORS as C } from '../SettingsUI'
import { useSettingLock } from '../../../common/settingLocks'
import SidebarPagesEditor from '../SidebarPagesEditor'
import { SIDEBAR_PAGES, resolveSidebarPages, sidebarPagesPatch } from '../../../common/sidebarPages'
import { clean } from '../../../common/quickShareSettings'
import { getSetting } from '../../../common/utils'

const PAGES_BY_KEY = Object.fromEntries(SIDEBAR_PAGES.map((p) => [p.key, p]))

const smallLabelSx = {
  fontSize: 12,
  fontWeight: 700,
  letterSpacing: '0.08em',
  textTransform: 'uppercase',
  color: C.faint,
}

// The sidebar as it will look once saved, with the page it opens on selected.
function SidebarPreview({ pages }) {
  const shown = pages.filter((p) => p.enabled)
  return (
    <Box sx={{ flex: '0 1 220px', minWidth: 200, display: 'flex', flexDirection: 'column', gap: '10px' }}>
      <Box sx={smallLabelSx}>Preview</Box>
      <Box
        sx={{
          p: '10px',
          borderRadius: '14px',
          bgcolor: C.card,
          border: `1px solid ${C.cardBorder}`,
          display: 'flex',
          flexDirection: 'column',
          gap: '4px',
        }}
      >
        {shown.length === 0 && (
          <Box sx={{ p: '8px 10px', fontSize: 13, color: C.muted }}>Every page is hidden. Visitors open on Videos.</Box>
        )}
        {shown.map((p, i) => {
          const { Icon, title } = PAGES_BY_KEY[p.key]
          return (
            <Box
              key={p.key}
              sx={{
                display: 'flex',
                alignItems: 'center',
                gap: '10px',
                height: 38,
                px: '10px',
                borderRadius: '8px',
                fontSize: 14,
                fontWeight: 600,
                color: i === 0 ? '#fff' : '#CDD2D7',
                backgroundImage: i === 0 ? 'linear-gradient(140deg, #BC00E6DF, #FF3729D9)' : 'none',
              }}
            >
              <Icon sx={{ fontSize: 19 }} />
              {title}
            </Box>
          )
        })}
      </Box>
      <Box sx={{ fontSize: 12.5, lineHeight: 1.5, color: C.muted }}>
        Updates as you drag, so you can see the sidebar before you save.
      </Box>
    </Box>
  )
}

export default function SidebarPane({ draft, patch, setDraft }) {
  const ui = draft.ui_config || {}
  // Quick Share has a row only while it is on. Off, it keeps its place unseen.
  const quickOn = clean(draft.quick_share).enabled
  const allPages = React.useMemo(() => resolveSidebarPages(ui), [ui])
  const pages = React.useMemo(() => allPages.filter((p) => p.key !== 'quick' || quickOn), [allPages, quickOn])
  // Whether this server streams live comes from /api/config, not from the draft: it is
  // the server's, not a setting.
  const liveOn = getSetting('ui_config')?.live_streaming_enabled === true
  // SIDEBAR_PAGES sets the whole arrangement at once.
  const pagesLock = useSettingLock('ui_config.sidebar_pages')

  const setPages = (next) => {
    const unseen = allPages.filter((p) => !next.some((n) => n.key === p.key))
    setDraft((prev) => ({ ...prev, ui_config: { ...prev.ui_config, ...sidebarPagesPatch([...next, ...unseen]) } }))
  }

  return (
    <SettingsPage title="Sidebar" description="Choose which pages appear in the sidebar, and in what order.">
      <SettingsSection
        title="Pages"
        description="Drag to reorder, or use the eye to hide a page. The page at the top is the one your address opens on."
      >
        <Box sx={{ display: 'flex', gap: 3, flexWrap: 'wrap', alignItems: 'flex-start' }}>
          <Box sx={{ flex: '1 1 380px', minWidth: 0 }}>
            {pagesLock ? (
              <Box component="fieldset" disabled sx={{ border: 0, p: 0, m: 0, minWidth: 0 }}>
                <Box aria-disabled sx={{ pointerEvents: 'none', opacity: 0.6 }}>
                  <SidebarPagesEditor pages={pages} onChange={() => {}} />
                </Box>
                <LockNote lock={pagesLock} sx={{ px: '6px' }} />
              </Box>
            ) : (
              <SidebarPagesEditor pages={pages} onChange={setPages} />
            )}
          </Box>
          <SidebarPreview pages={pages} />
        </Box>
      </SettingsSection>

      <SettingsSection title="Browsing">
        <SettingsCard>
          <SwitchRow
            id="show-folder-dropdown"
            setting="ui_config.show_folder_dropdown"
            title="Folder filter on Videos and Images"
            description="Adds a folder picker to the toolbar on the Videos and Images pages, when there's more than one folder to pick from."
            checked={ui.show_folder_dropdown === true}
            onChange={(value) => patch('ui_config', 'show_folder_dropdown', value)}
          />
          {/* Left on, it hides Live on a server that no longer streams, so it can still be turned off there. */}
          {(liveOn || ui.live_only_while_streaming === true) && (
            <SwitchRow
              id="live-only-while-streaming"
              setting="ui_config.live_only_while_streaming"
              title="Show Live only while someone is streaming"
              description="Live drops out of the sidebar between streams. Its address keeps working, with the past streams."
              checked={ui.live_only_while_streaming === true}
              onChange={(value) => patch('ui_config', 'live_only_while_streaming', value)}
            />
          )}
        </SettingsCard>
      </SettingsSection>
    </SettingsPage>
  )
}
