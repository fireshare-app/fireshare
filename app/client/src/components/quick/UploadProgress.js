import React from 'react'
import { Link as RouterLink } from 'react-router-dom'
import { Box } from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import OpenInNewIcon from '@mui/icons-material/OpenInNew'
import { SButton, SETTINGS_COLORS as C } from '../settings/SettingsUI'
import { clock, quickShareUrl, withoutScheme } from '../../common/quickShare'
import { plural, sizeLabel } from '../../common/trash'
import { embeddedPanelSx } from './DropCard'
import { CopyButton, Thumb } from './quickUi'

const timeLeft = ({ startedAt, sent, file }) => {
  const seconds = (Date.now() - startedAt) / 1000
  if (!startedAt || seconds < 2 || !sent) return null
  const left = Math.ceil(((file.size - sent) * seconds) / sent)
  if (left < 60) return `about ${plural(Math.max(1, left), 'second')} left`
  return `about ${plural(Math.ceil(left / 60), 'minute')} left`
}

/** The upload's card: how far it is, its link, and what to do when it is done. `embedded`, in
 * another site's page, it is only the link. */
export default function UploadProgress({ embedded, upload, onCancel, onAnother, onDelete }) {
  const { phase, file, share, sent, preview, kind } = upload
  const ready = phase === 'ready'
  const url = share && quickShareUrl(share.code)
  const percent = Math.round((sent / file.size) * 100)
  const status = {
    starting: 'Starting…',
    uploading: [`${sizeLabel(sent)} of ${sizeLabel(file.size)}`, timeLeft(upload)].filter(Boolean).join(' · '),
    processing: 'Almost done. Getting it ready to open…',
    ready: [file.name, share?.duration && clock(share.duration), sizeLabel(share?.size)].filter(Boolean).join(' · '),
  }[phase]
  const date = share?.expires_at && new Date(share.expires_at).toLocaleDateString(undefined, { month: 'long', day: 'numeric' })
  return (
    <Box sx={{ ...(embedded ? embeddedPanelSx : { bgcolor: C.card, border: `1px solid ${C.cardBorder}`, borderRadius: '16px' }), p: { xs: '18px', sm: '24px' } }}>
      <Box sx={{ display: 'flex', gap: 2, alignItems: 'center' }}>
        <Thumb src={preview} kind={kind} video={kind === 'video'} sx={{ width: 112, borderRadius: '8px' }} />
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Box component="h2" aria-live="polite" sx={{ m: 0, fontSize: { xs: 16, sm: 18 }, fontWeight: 600, lineHeight: 1.4, overflowWrap: 'anywhere' }}>
            {ready ? 'Your link is ready' : `Uploading ${file.name}`}
          </Box>
          <Box sx={{ mt: '4px', fontSize: 13, lineHeight: 1.5, color: C.muted, overflowWrap: 'anywhere' }}>{status}</Box>
        </Box>
        {(phase === 'starting' || phase === 'uploading') && (
          <SButton variant="ghost" onClick={onCancel} sx={{ display: { xs: 'none', sm: 'inline-flex' } }}>
            Cancel
          </SButton>
        )}
      </Box>
      {!ready && (
        <Box
          role="progressbar"
          aria-label="Upload"
          aria-valuenow={percent}
          aria-valuemin={0}
          aria-valuemax={100}
          sx={{ mt: '18px', height: 6, borderRadius: 3, bgcolor: 'rgba(194,224,255,0.12)', overflow: 'hidden' }}
        >
          <Box sx={{ width: `${percent}%`, height: '100%', bgcolor: C.accent, transition: 'width .3s' }} />
        </Box>
      )}
      {url && (
        <>
          <Box sx={{ mt: '20px', display: 'flex', flexDirection: { xs: 'column', sm: 'row' }, gap: '10px' }}>
            <Box
              component="input"
              readOnly
              aria-label="Link"
              value={withoutScheme(url)}
              onFocus={(e) => e.target.select()}
              sx={{
                flex: { sm: 1 },
                minWidth: 0,
                height: 44,
                px: '14px',
                boxSizing: 'border-box',
                borderRadius: '9px',
                border: '1px solid rgba(255,255,255,0.16)',
                bgcolor: 'rgba(255,255,255,0.04)',
                color: '#fff',
                fontFamily: 'inherit',
                fontSize: 16,
                fontWeight: 600,
                textOverflow: 'ellipsis',
              }}
            />
            <CopyButton url={url} variant="primary" sx={{ height: 44, minWidth: 124 }} />
          </Box>
          <Box sx={{ mt: '12px', fontSize: 13, lineHeight: 1.5, color: C.muted }}>
            {ready
              ? ['Anyone with the link can open it.', date ? `It’s deleted on ${date}.` : !embedded && 'It stays until you delete it.'].filter(Boolean).join(' ')
              : 'You can share the link already. It opens as soon as the upload finishes, so keep this tab open.'}
          </Box>
        </>
      )}
      {ready && !embedded && (
        <Box sx={{ mt: '18px', display: 'flex', flexWrap: 'wrap', gap: '10px' }}>
          <SButton component={RouterLink} to={`/quick/${share.code}`} startIcon={<OpenInNewIcon />}>
            Open
          </SButton>
          <SButton onClick={onAnother} startIcon={<AddIcon />}>
            Upload another
          </SButton>
          <Box sx={{ flex: 1 }} />
          <SButton variant="danger" onClick={onDelete}>
            Delete
          </SButton>
        </Box>
      )}
      {!ready && phase !== 'processing' && (
        <SButton onClick={onCancel} sx={{ display: { xs: 'flex', sm: 'none' }, mt: '16px', width: '100%', height: 44 }}>
          Cancel
        </SButton>
      )}
    </Box>
  )
}
