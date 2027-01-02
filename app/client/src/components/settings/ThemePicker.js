import React from 'react'
import Box from '@mui/material/Box'
import { THEMES, themeOf, themeVariables } from '../../common/themes'
import PictureChoices from './PictureChoices'

const bar = (width, color, height = 4) => <Box sx={{ width, height, borderRadius: 99, bgcolor: color }} />

/** A small Fireshare in a theme's own colours. */
const ThemePicture = ({ theme, look = theme.picture || {} }) => (
  <Box
    style={themeVariables(theme)}
    sx={{
      display: 'grid',
      gridTemplateColumns: '27% minmax(0, 1fr)',
      aspectRatio: '16 / 9',
      background: look.page || 'rgb(var(--fs-page))',
      boxShadow: 'inset 0 0 0 1px rgb(var(--fs-line) / 0.14)',
      borderRadius: 'inherit',
    }}
  >
    <Box
      sx={{
        display: 'flex',
        flexDirection: 'column',
        gap: '7px',
        p: '10px 8px',
        bgcolor: 'rgb(var(--fs-card))',
        borderRight: '1px solid rgb(var(--fs-line) / 0.14)',
        ...look.box,
        borderRadius: 0,
      }}
    >
      <Box sx={{ height: 9, borderRadius: '3px', background: look.chosen || 'linear-gradient(140deg, #BC00E6DF, #FF3729D9)' }} />
      {bar('80%', 'rgb(var(--fs-muted))')}
      {bar('62%', 'rgb(var(--fs-muted))')}
      {bar('72%', 'rgb(var(--fs-muted))')}
    </Box>
    <Box sx={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', p: '10px' }}>
      <Box
        sx={{
          display: 'flex',
          flexDirection: 'column',
          gap: '7px',
          p: '10px',
          borderRadius: '7px',
          bgcolor: 'rgb(var(--fs-card))',
          border: '1px solid rgb(var(--fs-line) / 0.14)',
          ...look.box,
        }}
      >
        {look.title ? (
          <Box sx={{ height: 9, m: '-6px -6px 0', background: look.title }} />
        ) : (
          bar('58%', 'rgb(var(--fs-text))', 5)
        )}
        {bar('86%', 'rgb(var(--fs-faint))')}
        <Box sx={{ display: 'flex', alignItems: 'center', gap: '6px', mt: '3px' }}>
          <Box sx={{ width: 34, height: 12, borderRadius: '4px', bgcolor: 'rgb(var(--fs-primary))' }} />
          <Box sx={{ width: 24, height: 12, borderRadius: '4px', bgcolor: 'rgb(var(--fs-selected))' }} />
          {bar(22, 'rgb(var(--fs-link))')}
        </Box>
      </Box>
    </Box>
  </Box>
)

const OPTIONS = THEMES.map((theme) => ({ ...theme, picture: <ThemePicture theme={theme} /> }))

/** The colours of Fireshare. `setting`: as for SettingRow. */
export default function ThemePicker({ value, onChange, setting }) {
  return (
    <PictureChoices
      title="Theme"
      description="The colors of Fireshare, for everyone."
      options={OPTIONS}
      value={themeOf(value).value}
      onChange={onChange}
      setting={setting}
    />
  )
}
