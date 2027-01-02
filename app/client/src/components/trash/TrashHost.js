import React from 'react'
import { useNavigate } from 'react-router-dom'
import { Box, ButtonBase, Dialog, IconButton, Snackbar } from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import RestoreIcon from '@mui/icons-material/Restore'
import CloudUploadOutlinedIcon from '@mui/icons-material/CloudUploadOutlined'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import DeleteForeverOutlinedIcon from '@mui/icons-material/DeleteForeverOutlined'
import Alert from '../alert/Alert'
import { SButton, SETTINGS_COLORS as C } from '../settings/SettingsUI'
import { dialogPaperSx } from '../../common/modalStyles'
import { closeFound, closeToast, plural, restoreMedia, useTrashState } from '../../common/trash'
import { getUrl } from '../../common/utils'

const actionSx = {
  px: '10px',
  height: 30,
  borderRadius: '6px',
  fontFamily: 'inherit',
  fontSize: 14,
  fontWeight: 700,
  whiteSpace: 'nowrap',
  flexShrink: 0,
  color: 'inherit',
  bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.16)',
  '&:hover, &.Mui-focusVisible': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.28)' },
}

function Toast({ toast }) {
  const navigate = useNavigate()
  // Kept while it slides away, so it doesn't empty on its way out.
  const [shown, setShown] = React.useState(toast)
  if (toast && toast !== shown) setShown(toast)
  if (!shown) return null
  const { action } = shown
  return (
    <Snackbar
      key={shown.key}
      open={Boolean(toast)}
      autoHideDuration={action ? 9000 : 5000}
      onClose={(_, reason) => reason !== 'clickaway' && closeToast()}
      anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
      sx={{ '&.MuiSnackbar-root': { bottom: { xs: 12, sm: 24 }, left: { xs: 12, sm: '50%' }, right: { xs: 12, sm: 'auto' } } }}
    >
      <Alert
        severity={shown.severity}
        sx={{ width: '100%', alignItems: 'center' }}
        action={
          <Box sx={{ display: 'flex', alignItems: 'center', gap: '2px' }}>
            {action && (
              <ButtonBase
                sx={actionSx}
                onClick={() => {
                  closeToast()
                  if (action.to) navigate(action.to)
                  else action.onClick()
                }}
              >
                {action.label}
              </ButtonBase>
            )}
            <IconButton size="small" color="inherit" aria-label="Close" onClick={closeToast}>
              <CloseIcon sx={{ fontSize: 18 }} />
            </IconButton>
          </Box>
        }
      >
        {shown.message}
      </Alert>
    </Snackbar>
  )
}

function Confirm({ confirm }) {
  const [shown, setShown] = React.useState(confirm)
  if (confirm && confirm !== shown) setShown(confirm)
  if (!shown) return null
  return (
    <Dialog
      open={Boolean(confirm)}
      onClose={() => shown.resolve(false)}
      role="alertdialog"
      aria-labelledby="for-good-title"
      aria-describedby="for-good-body"
      PaperProps={{ sx: { ...dialogPaperSx, backgroundImage: 'none', width: 420, maxWidth: '100%', m: 2, p: { xs: 3, sm: 4 }, color: 'rgb(var(--fs-text))' } }}
    >
      <Box component="h2" id="for-good-title" sx={{ m: 0, fontSize: 20, fontWeight: 800, lineHeight: 1.35 }}>
        {shown.title}
      </Box>
      <Box id="for-good-body" sx={{ fontSize: 14, color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))', lineHeight: 1.6, mt: 1.5, mb: 3.5 }}>
        {shown.body}
      </Box>
      <Box sx={{ display: 'flex', gap: 1.5 }}>
        <SButton autoFocus sx={{ flex: 1 }} onClick={() => shown.resolve(false)}>
          Cancel
        </SButton>
        <SButton
          sx={{ flex: 1, bgcolor: '#EF5350', borderColor: '#EF5350', color: '#fff', '&:hover': { bgcolor: '#C62828', borderColor: '#C62828' } }}
          startIcon={shown.trash ? <DeleteOutlineIcon sx={{ fontSize: 18 }} /> : <DeleteForeverOutlinedIcon sx={{ fontSize: 18 }} />}
          onClick={() => shown.resolve(true)}
        >
          {shown.action}
        </SButton>
      </Box>
    </Dialog>
  )
}

/** Files someone uploaded that are in the trash: restoring them saves a second copy. */
function Found({ found }) {
  const [shown, setShown] = React.useState(found)
  const [busy, setBusy] = React.useState(false)
  if (found && found !== shown) setShown(found)
  if (!shown) return null
  const { items, others } = shown
  const many = items.length > 1
  const title = many ? `${items.length} of these are in the trash` : `This ${items[0].type} is in the trash`
  const restore = async () => {
    setBusy(true)
    await restoreMedia(items, { uploaded: true })
    setBusy(false)
    closeFound()
  }
  return (
    <Dialog
      open={Boolean(found)}
      onClose={closeFound}
      aria-labelledby="found-title"
      PaperProps={{ sx: { ...dialogPaperSx, backgroundImage: 'none', width: 480, maxWidth: '100%', m: 2, p: { xs: '20px 16px', sm: '24px' }, color: 'rgb(var(--fs-text))' } }}
    >
      <Box sx={{ width: 44, height: 44, flexShrink: 0, borderRadius: '12px', display: 'grid', placeItems: 'center', bgcolor: 'rgb(var(--fs-accent) / 0.12)', color: C.link, mb: '14px' }}>
        <CloudUploadOutlinedIcon />
      </Box>
      <Box component="h2" id="found-title" sx={{ m: 0, fontSize: 19, fontWeight: 800, letterSpacing: '-0.01em' }}>
        {title}
      </Box>
      <Box sx={{ fontSize: 14, color: C.muted, lineHeight: 1.55, mt: '6px', mb: '16px' }}>
        {many
          ? 'Restoring brings each back with its link, comments and views.'
          : `It’s the same file. Restoring it brings back its link${items[0].type === 'video' ? ', comments' : ''} and views, with nothing to upload.`}
        {others > 0 && ` The other ${others === 1 ? 'file was' : `${others} files were`} uploaded.`}
      </Box>
      <Box sx={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
        {items.map((item) => (
          <Box
            key={item.id}
            sx={{ display: 'flex', alignItems: 'center', gap: '12px', p: '10px', borderRadius: '10px', border: `1px solid ${C.rowBorder}`, bgcolor: 'rgb(var(--fs-card))' }}
          >
            <Box
              component="img"
              src={`${getUrl()}${item.poster_url}`}
              alt=""
              sx={{ width: 104, aspectRatio: '16 / 9', objectFit: 'cover', borderRadius: '6px', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)', flexShrink: 0 }}
            />
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Box sx={{ fontSize: 14, fontWeight: 700, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{item.title}</Box>
              <Box sx={{ fontSize: 12.5, color: C.muted, mt: '2px' }}>{plural(item.days_left, 'day')} left in the trash</Box>
            </Box>
          </Box>
        ))}
      </Box>
      <Box sx={{ display: 'flex', justifyContent: 'flex-end', gap: '10px', mt: '20px' }}>
        <SButton variant="ghost" onClick={closeFound} disabled={busy}>
          {many ? 'Leave them there' : 'Leave it there'}
        </SButton>
        <SButton variant="primary" onClick={restore} disabled={busy} startIcon={<RestoreIcon sx={{ fontSize: 18 }} />}>
          {many ? `Restore all ${items.length}` : 'Restore'}
        </SButton>
      </Box>
    </Dialog>
  )
}

/** The trash's messages and questions, for the whole app (see common/trash.js). */
export default function TrashHost() {
  const { toast, confirm, found } = useTrashState()
  return (
    <>
      <Found found={found} />
      <Confirm confirm={confirm} />
      <Toast toast={toast} />
    </>
  )
}
