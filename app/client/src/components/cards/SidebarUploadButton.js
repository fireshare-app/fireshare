import React from 'react'
import ButtonBase from '@mui/material/ButtonBase'
import LightTooltip from '../ui/LightTooltip'
import { maxUploadLabel } from '../../common/uploadLimits'

/*
 * One of the sidebar's two Upload buttons, Videos or Images: an outline button in
 * the Settings style. In the collapsed sidebar it is a 40px square that names
 * itself in a tooltip. The tooltip also gives the largest file the server takes, when
 * it has a limit.
 */
const SidebarUploadButton = React.forwardRef(function SidebarUploadButton({ icon, label, mini, sx, ...rest }, ref) {
  const name = `Upload ${label.toLowerCase()}`
  const limit = maxUploadLabel()
  const hint = limit ? `Up to ${limit} per file` : ''
  return (
    <LightTooltip arrow title={mini ? [name, hint].filter(Boolean).join('. ') : hint} placement="right">
      <ButtonBase
        ref={ref}
        aria-label={name}
        sx={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          gap: '8px',
          width: mini ? 40 : '100%',
          minWidth: 0,
          height: 40,
          borderRadius: '8px',
          border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.18)',
          color: 'rgb(var(--fs-text))',
          fontFamily: 'inherit',
          fontSize: 13,
          fontWeight: 600,
          lineHeight: 1,
          whiteSpace: 'nowrap',
          transition: 'background-color 0.15s, border-color 0.15s',
          '&:hover': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.07)', borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.3)' },
          '&.Mui-focusVisible': { outline: '2px solid rgb(var(--fs-link))', outlineOffset: 2 },
          ...sx,
        }}
        {...rest}
      >
        {icon}
        {!mini && label}
      </ButtonBase>
    </LightTooltip>
  )
})

export default SidebarUploadButton
