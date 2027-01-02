import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import { SButton, IconTile, SETTINGS_COLORS as C } from './SettingsUI'
import { ChevronRightIcon, CompassIcon } from './settingsIcons'

// The Settings menu: pages in labelled groups. On a desktop it sits beside the
// page; on a phone (and a narrow window) it is a screen of its own, a list you
// tap into, with each page's back button returning to it.

function SetupGuideCard({ onRestart }) {
  return (
    <Box
      sx={{
        display: 'flex',
        flexDirection: 'column',
        gap: 1.5,
        p: '14px',
        border: `1px solid ${C.cardBorder}`,
        borderRadius: '12px',
      }}
    >
      <Box sx={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
        <IconTile size={32}>
          <CompassIcon size={18} />
        </IconTile>
        <Box>
          <Box sx={{ fontSize: 13.5, fontWeight: 600 }}>Setup guide</Box>
          <Box sx={{ fontSize: 12.5, color: C.muted }}>Walk through setup again</Box>
        </Box>
      </Box>
      <SButton size="sm" onClick={onRestart} sx={{ alignSelf: 'flex-start' }}>
        Restart setup
      </SButton>
    </Box>
  )
}

const groupLabelSx = {
  fontSize: 11,
  fontWeight: 700,
  letterSpacing: '0.09em',
  textTransform: 'uppercase',
  color: C.faint,
  lineHeight: 1.4,
}

/** waiting: how many things on a page wait for an answer, by the page's key. */
export function SettingsNav({ groups, active, dirtyKeys, waiting = {}, onSelect, onRestartSetup }) {
  return (
    <Box component="nav" aria-label="Settings" sx={{ display: 'flex', flexDirection: 'column', gap: '22px' }}>
      <Box sx={{ px: '12px', fontSize: 20, fontWeight: 700, letterSpacing: '-0.01em', lineHeight: 1.4 }}>Settings</Box>
      {groups.map((group) => (
        <Box key={group.label} sx={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
          <Box sx={{ ...groupLabelSx, px: '12px', pb: '6px' }}>{group.label}</Box>
          {group.items.map((item) => {
            const on = item.key === active
            const dirty = dirtyKeys?.has(item.key)
            const Icon = item.icon
            return (
              <ButtonBase
                key={item.key}
                aria-current={on ? 'page' : undefined}
                onClick={() => onSelect(item.key)}
                sx={{
                  position: 'relative',
                  justifyContent: 'flex-start',
                  gap: '12px',
                  height: 40,
                  px: '12px',
                  borderRadius: '9px',
                  fontFamily: 'inherit',
                  fontSize: 14,
                  fontWeight: on ? 600 : 500,
                  color: on ? 'rgb(var(--fs-text))' : 'rgb(var(--fs-soft))',
                  bgcolor: on ? 'rgb(var(--fs-line) / 0.1)' : 'transparent',
                  transition: 'background-color 0.15s, color 0.15s',
                  '& > svg': { color: on ? 'rgb(var(--fs-text))' : C.faint },
                  '&:hover': {
                    bgcolor: on ? 'rgb(var(--fs-line) / 0.1)' : 'rgb(var(--fs-line) / 0.06)',
                    color: 'rgb(var(--fs-text))',
                  },
                  '&.Mui-focusVisible': { outline: `2px solid ${C.link}`, outlineOffset: -2 },
                  ...(on && {
                    '&::before': {
                      content: '""',
                      position: 'absolute',
                      left: 0,
                      top: 10,
                      bottom: 10,
                      width: 3,
                      borderRadius: '2px',
                      background: 'linear-gradient(180deg, #BC00E6, #FF3729)',
                    },
                  }),
                }}
              >
                <Icon size={18} />
                {item.label}
                {waiting[item.key] > 0 && (
                  <Box
                    component="span"
                    aria-label={`${waiting[item.key]} waiting`}
                    sx={{
                      ml: 'auto',
                      minWidth: 20,
                      px: '6px',
                      borderRadius: '10px',
                      bgcolor: C.warn,
                      color: 'rgb(var(--fs-card))',
                      fontSize: 11.5,
                      fontWeight: 700,
                      lineHeight: '20px',
                      textAlign: 'center',
                    }}
                  >
                    {waiting[item.key]}
                  </Box>
                )}
                {dirty && (
                  <Box
                    component="span"
                    aria-label="Unsaved changes"
                    sx={{ ml: 'auto', width: 7, height: 7, borderRadius: '50%', bgcolor: C.warn }}
                  />
                )}
              </ButtonBase>
            )
          })}
        </Box>
      ))}
      {onRestartSetup && <SetupGuideCard onRestart={onRestartSetup} />}
    </Box>
  )
}

/** The phone's settings screen: a grouped list of pages, each with a short status where one helps. */
export function SettingsMenuList({ groups, dirtyKeys, onSelect, onRestartSetup }) {
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <Box
        component="h1"
        sx={{ m: 0, px: '4px', fontSize: 30, fontWeight: 700, letterSpacing: '-0.015em', lineHeight: 1.4 }}
      >
        Settings
      </Box>
      {groups.map((group) => (
        <Box key={group.label}>
          <Box sx={{ ...groupLabelSx, px: '6px', pb: '7px' }}>{group.label}</Box>
          <Box className="fs-box" sx={{ bgcolor: C.card, border: `1px solid ${C.cardBorder}`, borderRadius: '14px', overflow: 'hidden' }}>
            {group.items.map((item, index) => {
              const Icon = item.icon
              return (
                <ButtonBase
                  key={item.key}
                  onClick={() => onSelect(item.key)}
                  sx={{
                    width: '100%',
                    justifyContent: 'flex-start',
                    gap: '12px',
                    height: 50,
                    px: '14px',
                    borderTop: index ? `1px solid ${C.rowBorder}` : 0,
                    fontFamily: 'inherit',
                    fontSize: 15,
                    fontWeight: 500,
                    color: 'rgb(var(--fs-text))',
                    textAlign: 'left',
                    '&:hover, &.Mui-focusVisible': { bgcolor: 'rgb(var(--fs-line) / 0.05)' },
                  }}
                >
                  <IconTile size={30}>
                    <Icon size={16} />
                  </IconTile>
                  {item.label}
                  <Box component="span" sx={{ ml: 'auto', display: 'flex', alignItems: 'center', gap: '8px' }}>
                    {dirtyKeys?.has(item.key) && (
                      <Box
                        component="span"
                        aria-label="Unsaved changes"
                        sx={{ width: 7, height: 7, borderRadius: '50%', bgcolor: C.warn }}
                      />
                    )}
                    {item.value && (
                      <Box
                        component="span"
                        sx={{ fontSize: 13.5, color: item.valueTone === 'warn' ? C.warn : C.muted }}
                      >
                        {item.value}
                      </Box>
                    )}
                    <ChevronRightIcon size={16} sx={{ color: 'rgb(var(--fs-dim))' }} />
                  </Box>
                </ButtonBase>
              )
            })}
          </Box>
        </Box>
      ))}
      {onRestartSetup && <SetupGuideCard onRestart={onRestartSetup} />}
    </Box>
  )
}
