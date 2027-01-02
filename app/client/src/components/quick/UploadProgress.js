import React from 'react'
import { Link as RouterLink } from 'react-router-dom'
import { Box } from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import EditOutlinedIcon from '@mui/icons-material/EditOutlined'
import OpenInNewIcon from '@mui/icons-material/OpenInNew'
import { SButton, SETTINGS_COLORS as C } from '../settings/SettingsUI'
import { clock, quickShareUrl, withoutScheme } from '../../common/quickShare'
import { plural, sizeLabel } from '../../common/trash'
import { embeddedPanelSx } from './DropCard'
import { CopyButton, Thumb } from './quickUi'
import TitleInput from './TitleInput'

const timeLeft = ({ startedAt, sent, file }) => {
  const seconds = (Date.now() - startedAt) / 1000
  if (!startedAt || seconds < 2 || !sent) return null
  const left = Math.ceil(((file.size - sent) * seconds) / sent)
  if (left < 60) return `about ${plural(Math.max(1, left), 'second')} left`
  return `about ${plural(Math.ceil(left / 60), 'minute')} left`
}

const headingSx = { m: 0, fontSize: { xs: 16, sm: 18 }, fontWeight: 600, lineHeight: 1.4, overflowWrap: 'anywhere' }

/** The title, where the heading would be: it reads as one until it is pointed at or clicked. */
function HeadingInput(props) {
  return (
    // Moved left by its own padding, so the words line up with the line below.
    <Box sx={{ position: 'relative', ml: '-9px', '&:focus-within svg': { display: 'none' } }}>
      <TitleInput
        placeholder="Title"
        onFocus={(e) => e.target.select()}
        sx={{
          display: 'block',
          height: 36,
          pl: '8px',
          pr: '32px',
          fontSize: headingSx.fontSize,
          fontWeight: 600,
          textOverflow: 'ellipsis',
          '&:not(:focus):not(:hover)': { borderColor: 'transparent', bgcolor: 'transparent' },
        }}
        {...props}
      />
      <EditOutlinedIcon aria-hidden sx={{ position: 'absolute', right: 9, top: 10, fontSize: 16, color: C.muted, pointerEvents: 'none' }} />
    </Box>
  )
}

/** The upload's card: how far it is, its link, and what to do when it is done. `embedded`, in
 * another site's page, it is only the link. The class names are for the CSS those sites may
 * give it (docs/QuickShare.md): keep them. */
export default function UploadProgress({ embedded, upload, onCancel, onAnother, onDelete, onRenamed }) {
  const { phase, file, share, sent, preview, kind } = upload
  const ready = phase === 'ready'
  const url = ready && quickShareUrl(share.code)
  const percent = Math.round((sent / file.size) * 100)
  const about = [share?.duration && clock(share.duration), sizeLabel(share?.size)]
  const status = {
    starting: 'Starting…',
    uploading: [`${embedded ? '' : 'Uploading '}${sizeLabel(sent)} of ${sizeLabel(file.size)}`, timeLeft(upload)].filter(Boolean).join(' · '),
    processing: `${embedded ? 'Almost done' : 'Processing'}. ${kind === 'video' ? 'Making it quick to play…' : 'Getting it ready to open…'}`,
    ready: [embedded ? file.name : 'Your link is ready', ...about].filter(Boolean).join(' · '),
  }[phase]
  const date = share?.expires_at && new Date(share.expires_at).toLocaleDateString(undefined, { month: 'long', day: 'numeric' })
  return (
    <Box className={`qs-panel qs-upload qs-${phase}`} sx={{ ...(embedded ? embeddedPanelSx : { bgcolor: C.card, border: `1px solid ${C.cardBorder}`, borderRadius: '16px' }), p: { xs: '18px', sm: '24px' } }}>
      <Box className="qs-head" sx={{ display: 'flex', gap: 2, alignItems: 'center' }}>
        <Thumb className="qs-thumb" src={preview} kind={kind} video={kind === 'video'} sx={{ width: 112, borderRadius: '8px' }} />
        <Box className="qs-text" sx={{ flex: 1, minWidth: 0 }}>
          {embedded ? (
            <Box component="h2" className="qs-title" aria-live="polite" sx={headingSx}>
              {ready ? 'Your link is ready' : `${phase === 'processing' ? 'Processing' : 'Uploading'} ${file.name}`}
            </Box>
          ) : share ? (
            <HeadingInput share={share} autoFocus={!ready} onSaved={onRenamed} />
          ) : (
            <Box component="h2" sx={{ ...headingSx, height: 36, lineHeight: '36px', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {file.name.replace(/\.[^.]*$/, '')}
            </Box>
          )}
          <Box className="qs-status" aria-live={ready ? 'polite' : undefined} sx={{ mt: embedded ? '4px' : '2px', fontSize: 13, lineHeight: 1.5, color: C.muted, overflowWrap: 'anywhere' }}>
            {status}
          </Box>
        </Box>
        {onCancel && (phase === 'starting' || phase === 'uploading') && (
          <SButton className="qs-cancel" variant="ghost" onClick={onCancel} sx={{ display: { xs: 'none', sm: 'inline-flex' } }}>
            Cancel
          </SButton>
        )}
      </Box>
      {!ready && (
        <Box
          role="progressbar"
          className="qs-progress"
          aria-label="Upload"
          aria-valuenow={percent}
          aria-valuemin={0}
          aria-valuemax={100}
          sx={{
            ...(phase === 'processing' && {
              '@keyframes working': { '50%': { opacity: 0.45 } },
              '@media (prefers-reduced-motion: no-preference)': { animation: 'working 1.6s ease-in-out infinite' },
            }),
            mt: '18px',
            height: 6,
            borderRadius: 3,
            bgcolor: 'rgb(var(--fs-line) / 0.12)',
            overflow: 'hidden',
          }}
        >
          <Box className="qs-bar" sx={{ width: `${percent}%`, height: '100%', bgcolor: C.accent, transition: 'width .3s' }} />
        </Box>
      )}
      {!ready && (
        <Box className="qs-hint" sx={{ mt: '12px', fontSize: 13, lineHeight: 1.5, color: C.muted }}>Keep this tab open. You get the link when it’s done.</Box>
      )}
      {ready && (
        <>
          <Box className="qs-share" sx={{ mt: '20px', display: 'flex', flexDirection: { xs: 'column', sm: 'row' }, gap: '10px' }}>
            <Box
              component="input"
              className="qs-link"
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
                border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.16)',
                bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.04)',
                color: 'rgb(var(--fs-text))',
                fontFamily: 'inherit',
                fontSize: 16,
                fontWeight: 600,
                textOverflow: 'ellipsis',
              }}
            />
            <CopyButton className="qs-copy" url={url} variant="primary" sx={{ height: 44, minWidth: 124 }} />
          </Box>
          <Box className="qs-hint" sx={{ mt: '12px', fontSize: 13, lineHeight: 1.5, color: C.muted }}>
            {['Anyone with the link can open it.', date ? `It’s deleted on ${date}.` : !embedded && 'It stays until you delete it.'].filter(Boolean).join(' ')}
          </Box>
        </>
      )}
      {ready && embedded && (
        <SButton className="qs-another" onClick={onAnother} startIcon={<AddIcon />} sx={{ mt: '18px', alignSelf: 'flex-start' }}>
          Upload another
        </SButton>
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
      {onCancel && !ready && phase !== 'processing' && (
        <SButton className="qs-cancel" onClick={onCancel} sx={{ display: { xs: 'flex', sm: 'none' }, mt: '16px', width: '100%', height: 44 }}>
          Cancel
        </SButton>
      )}
    </Box>
  )
}
