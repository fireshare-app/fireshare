import React from 'react'
import { Box, useMediaQuery, useTheme } from '@mui/material'
import CloudUploadOutlinedIcon from '@mui/icons-material/CloudUploadOutlined'
import { SETTINGS_COLORS as C } from '../settings/SettingsUI'
import EmptyState from '../ui/EmptyState'
import { accepted, takes } from '../../common/quickShare'
import { plural, sizeLabel } from '../../common/trash'

const GLOW = 'radial-gradient(ellipse 60% 70% at 50% 0%, rgb(var(--fs-accent) / 0.08) 0%, rgb(var(--fs-accent) / 0) 70%)'
const frameSx = { borderRadius: '16px', background: `${GLOW}, var(--fs-shade, rgba(0,0,0,0.22))` }
/** The same panel where there is no page of ours behind it. */
export const embeddedPanelSx = {
  flex: '1 0 auto',
  display: 'flex',
  flexDirection: 'column',
  justifyContent: 'center',
  borderRadius: '16px',
  background: `${GLOW}, linear-gradient(var(--fs-shade, rgba(0,0,0,0.22)), var(--fs-shade, rgba(0,0,0,0.22))), rgb(var(--fs-page))`,
}

const limitsText = (info) =>
  [
    `Up to ${sizeLabel(info.max_bytes)}`,
    info.accept !== 'images' && info.max_minutes > 0 && `Videos up to ${plural(info.max_minutes, 'minute')}`,
    info.expire_days > 0 && `Deleted after ${plural(info.expire_days, 'day')}`,
  ]
    .filter(Boolean)
    .join(' · ')

/** Where a file is dropped or chosen. `embedded`, in another site's page, it fills its frame,
 * on the upload page's own colour. The class names are for the CSS those sites may give it
 * (docs/QuickShare.md): keep them. */
export default function DropCard({ embedded, info, over, onFile }) {
  const input = React.useRef(null)
  const phone = useMediaQuery(useTheme().breakpoints.down('sm'))
  const what = takes(info.accept)
  return (
    <Box
      className={`qs-panel qs-drop${over ? ' qs-over' : ''}`}
      sx={{
        // The fence. In another site's page it is drawn inside the panel: on the panel's edge
        // it is lost against whatever colour that page is.
        ...(embedded
          ? {
              ...embeddedPanelSx,
              p: '14px',
              '&::after': { content: '""', position: 'absolute', inset: 12, borderRadius: '10px', border: `2px dashed ${over ? C.accent : 'rgb(var(--fs-link) / 0.6)'}`, pointerEvents: 'none' },
            }
          : { ...frameSx, border: `1.5px dashed ${over ? C.accent : 'rgb(var(--fs-link) / 0.42)'}` }),
        ...(over && { backgroundColor: embedded ? 'rgb(var(--fs-raised))' : 'rgb(var(--fs-accent) / 0.1)' }),
        transition: 'border-color .15s, background-color .15s',
        position: 'relative',
        overflow: 'hidden',
      }}
    >
      <EmptyState
        framed={false}
        names="qs"
        icon={CloudUploadOutlinedIcon}
        title={over ? 'Drop it to upload' : phone ? `Pick a ${what}` : `Drop a ${what} here`}
        description={phone ? 'It uploads as soon as you choose it.' : 'Or paste one. It starts uploading straight away.'}
        primaryAction={{ label: 'Choose a file', onClick: () => input.current?.click() }}
        sx={embedded ? { py: 0, pt: 4, pb: 2.5 } : { pb: { xs: 3, sm: 4 } }}
      />
      <Box className="qs-limits" sx={{ px: 3, pb: embedded ? 2 : { xs: 4, sm: 5 }, textAlign: 'center', fontSize: 13, lineHeight: 1.5, color: C.faint }}>
        {limitsText(info)}
      </Box>
      <input
        ref={input}
        type="file"
        hidden
        data-testid="quick-share-file"
        accept={accepted(info.accept)}
        onChange={(e) => {
          onFile(e.target.files?.[0])
          e.target.value = ''
        }}
      />
    </Box>
  )
}
