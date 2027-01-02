import React from 'react'
import Box from '@mui/material/Box'
import { useSettingLock } from '../../common/settingLocks'
import { LockNote, SETTINGS_COLORS as C } from './SettingsUI'

/** A setting chosen from what its options look like. `options`: {value, label, description,
 * picture}, and `newRow` on one that starts a row. `setting`: as for SettingRow. */
export default function PictureChoices({ title, description, options, value, onChange, setting }) {
  const lock = useSettingLock(setting)
  const name = React.useId()

  return (
    <Box sx={{ p: { xs: '14px 16px', sm: '16px 20px' } }}>
      <Box id={name} sx={{ fontSize: 14, fontWeight: 600, lineHeight: 1.4 }}>
        {title}
      </Box>
      <Box sx={{ mt: '2px', fontSize: 13, lineHeight: 1.5, color: C.muted }}>{description}</Box>
      <Box
        role="radiogroup"
        aria-labelledby={name}
        sx={{
          mt: '14px',
          display: 'grid',
          gridTemplateColumns: {
            xs: 'repeat(2, minmax(0, 1fr))',
            sm: 'repeat(3, minmax(0, 1fr))',
          },
          gap: { xs: '8px', sm: '14px' },
        }}
      >
        {options.map((option) => {
          const on = option.value === value
          return (
            <Box
              key={option.value}
              component="label"
              sx={{
                gridColumnStart: option.newRow ? 1 : 'auto',
                position: 'relative',
                display: 'flex',
                flexDirection: 'column',
                gap: '10px',
                minWidth: 0,
                p: { xs: '6px', sm: '10px' },
                borderRadius: '14px',
                border: `1px solid ${on ? C.accent : C.cardBorder}`,
                boxShadow: on ? `inset 0 0 0 1px ${C.accent}` : 'none',
                opacity: lock && !on ? 0.45 : 1,
                cursor: lock ? 'default' : 'pointer',
                '&:has(:focus-visible)': {
                  outline: `2px solid ${C.link}`,
                  outlineOffset: 2,
                },
              }}
            >
              <Box
                component="input"
                type="radio"
                name={name}
                value={option.value}
                checked={on}
                disabled={Boolean(lock)}
                onChange={() => onChange(option.value)}
                aria-label={option.label}
                aria-describedby={`${name}-${option.value}`}
                sx={{
                  position: 'absolute',
                  opacity: 0,
                  width: 1,
                  height: 1,
                  m: 0,
                  cursor: 'inherit',
                }}
              />
              <Box aria-hidden="true" sx={{ borderRadius: '9px', overflow: 'hidden' }}>
                {option.picture}
              </Box>
              <Box sx={{ px: '2px', pb: '2px' }}>
                <Box sx={{ fontSize: 14, fontWeight: 600, lineHeight: 1.4 }}>{option.label}</Box>
                <Box
                  id={`${name}-${option.value}`}
                  sx={{
                    display: { xs: 'none', sm: 'block' },
                    mt: '2px',
                    fontSize: 13,
                    lineHeight: 1.45,
                    color: C.muted,
                  }}
                >
                  {option.description}
                </Box>
              </Box>
            </Box>
          )
        })}
      </Box>
      {lock && <LockNote lock={lock} sx={{ mt: '10px' }} />}
    </Box>
  )
}
