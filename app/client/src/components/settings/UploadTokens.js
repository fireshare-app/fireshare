import React from 'react'
import {
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  Stack,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import { UserService } from '../../services'
import SnackbarAlert from '../alert/SnackbarAlert'
import { dialogPaperSx, dialogTitleSx, inputSx, helperTextSx, rowBoxSx } from '../../common/modalStyles'
import {
  SettingsPage,
  SettingsSection,
  SettingsCard,
  SettingRow,
  IconTile,
  IconBtn,
  Pill,
  SButton,
  monoSx,
  parseUtc,
  relativeTime,
  shortDate,
  SETTINGS_COLORS as C,
} from './SettingsUI'
import { CloudUploadIcon, ExternalLinkIcon, PlusIcon, RefreshIcon, TerminalIcon, TrashIcon } from './settingsIcons'

const NAME_MAX = 64
const DOCS_URL = 'https://github.com/fireshare-app/fireshare/blob/main/docs/UploadTokens.md'
const FIRESYNC_URL = 'https://github.com/fireshare-app/firesync/releases'

// Matches the links on the Settings pages.
const docsLinkStyle = { color: 'rgb(var(--fs-link))', textDecoration: 'none', fontWeight: 500 }

const AGO = /^(Just now|Yesterday|An hour ago|\d+ (minutes|hours) ago)$/

/** "Created Oct 3 · used 2 hours ago" */
const tokenUsage = (token) => {
  const created = parseUtc(token.created_at)
  const used = relativeTime(token.last_used_at)
  const usedText = !used
    ? 'never used'
    : AGO.test(used)
      ? `used ${used.charAt(0).toLowerCase()}${used.slice(1)}`
      : `used ${used}`
  return `${created ? `Created ${shortDate(created)}` : 'Created'} · ${usedText}`
}

const errorMessage = (err, fallback) => err.response?.data?.error || fallback

const UploadTokens = () => {
  const [tokens, setTokens] = React.useState(null)
  const [maxTokens, setMaxTokens] = React.useState(20)
  const [createOpen, setCreateOpen] = React.useState(false)
  const [name, setName] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [alert, setAlert] = React.useState({ open: false })
  // The one moment the raw token exists on the client. Held only in component
  // state so it is gone the moment the dialog closes or the page is left.
  const [revealed, setRevealed] = React.useState(null)
  const [confirmAction, setConfirmAction] = React.useState(null)

  const load = React.useCallback(async () => {
    try {
      const { data } = await UserService.listUploadTokens()
      setTokens(data.tokens || [])
      if (data.max_tokens) setMaxTokens(data.max_tokens)
    } catch (err) {
      setTokens([])
      setAlert({ open: true, type: 'error', message: 'Failed to load upload tokens.' })
    }
  }, [])

  React.useEffect(() => {
    load()
  }, [load])

  const copy = async (value) => {
    try {
      await navigator.clipboard.writeText(value)
      setAlert({ open: true, type: 'success', message: 'Token copied to the clipboard.' })
    } catch {
      setAlert({ open: true, type: 'error', message: 'Could not copy — select the token and copy it manually.' })
    }
  }

  const handleCreate = async () => {
    setBusy(true)
    try {
      const { data } = await UserService.createUploadToken(name.trim() || 'Upload token')
      setCreateOpen(false)
      setName('')
      setRevealed({ ...data.token, isNew: true })
      await load()
    } catch (err) {
      setAlert({ open: true, type: 'error', message: errorMessage(err, 'Could not create the token.') })
    }
    setBusy(false)
  }

  const handleRegenerate = async (token) => {
    setBusy(true)
    try {
      const { data } = await UserService.regenerateUploadToken(token.id)
      setConfirmAction(null)
      setRevealed({ ...data.token, isNew: false })
      await load()
    } catch (err) {
      setAlert({ open: true, type: 'error', message: errorMessage(err, 'Could not regenerate the token.') })
    }
    setBusy(false)
  }

  const handleDelete = async (token) => {
    setBusy(true)
    try {
      await UserService.deleteUploadToken(token.id)
      setConfirmAction(null)
      setAlert({ open: true, type: 'success', message: `"${token.name}" was deleted.` })
      await load()
    } catch (err) {
      setAlert({ open: true, type: 'error', message: errorMessage(err, 'Could not delete the token.') })
    }
    setBusy(false)
  }

  const atLimit = tokens !== null && tokens.length >= maxTokens

  const startCreate = () => {
    setName('')
    setCreateOpen(true)
  }

  return (
    <SettingsPage
      title="Upload tokens"
      description={
        <>
          Let a script or another app upload to your account without your password.{' '}
          <a href={DOCS_URL} target="_blank" rel="noopener noreferrer">
            Read the docs
          </a>
        </>
      }
      action={
        <Tooltip title={atLimit ? `You can have at most ${maxTokens} tokens.` : ''}>
          <span>
            <SButton
              variant="primary"
              startIcon={<PlusIcon />}
              disabled={atLimit || tokens === null}
              onClick={startCreate}
            >
              Create token
            </SButton>
          </span>
        </Tooltip>
      }
    >
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert({ ...alert, open })}>
        {alert.message}
      </SnackbarAlert>

      {/* A token is only half of what someone wanting automatic uploads needs, and
          writing the other half yourself is the assumed default until told
          otherwise. Said here because this is the page they are on when the
          question occurs to them. */}
      <SettingsCard
        sx={{ display: 'flex', gap: 2, alignItems: 'flex-start', flexWrap: 'wrap', p: { xs: '16px', sm: '20px' } }}
      >
        <IconTile size={44}>
          <CloudUploadIcon size={22} />
        </IconTile>
        <Box sx={{ flex: '1 1 300px', minWidth: 0 }}>
          <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
            <Box component="span" sx={{ fontSize: 15, fontWeight: 600 }}>
              Firesync
            </Box>
            <Pill tone="off" dot={false}>
              Windows · Linux
            </Pill>
          </Box>
          <Box sx={{ fontSize: 13, lineHeight: 1.55, color: C.muted, mt: '4px' }}>
            Rather not write the script yourself? Firesync watches folders on your computer and uploads new clips and
            screenshots here on its own, with a rule per folder for where they land. It signs in with a token from this
            page.
          </Box>
        </Box>
        <SButton
          component="a"
          href={FIRESYNC_URL}
          target="_blank"
          rel="noopener noreferrer"
          endIcon={<ExternalLinkIcon />}
        >
          Download
        </SButton>
      </SettingsCard>

      <SettingsSection title="Your tokens" aside={tokens ? `${tokens.length} of ${maxTokens}` : null}>
        <SettingsCard>
          {tokens === null ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}>
              <CircularProgress size={24} />
            </Box>
          ) : tokens.length === 0 ? (
            <Box sx={{ p: '28px 20px', textAlign: 'center' }}>
              <Box sx={{ fontSize: 14, fontWeight: 600 }}>No tokens yet</Box>
              <Box sx={{ mt: '4px', fontSize: 13, color: C.muted }}>
                Create one for each script or machine that uploads, so you can cut one off without touching the rest.
              </Box>
            </Box>
          ) : (
            tokens.map((token) => (
              <SettingRow
                key={token.id}
                icon={
                  <IconTile sx={{ display: { xs: 'none', sm: 'grid' } }}>
                    <TerminalIcon size={20} />
                  </IconTile>
                }
                title={
                  <Box component="span" sx={{ overflowWrap: 'anywhere' }}>
                    {token.name}
                  </Box>
                }
                description={
                  <Box component="span" sx={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
                    <Box component="span" sx={{ ...monoSx, color: 'rgb(var(--fs-soft))' }}>
                      {token.prefix}…
                    </Box>
                    <Box component="span" sx={{ fontSize: 12.5 }}>
                      {tokenUsage(token)}
                    </Box>
                  </Box>
                }
              >
                <Box sx={{ display: 'flex', gap: '4px', flexShrink: 0 }}>
                  <SButton
                    size="sm"
                    variant="ghost"
                    startIcon={<RefreshIcon />}
                    onClick={() => setConfirmAction({ type: 'regenerate', token })}
                    aria-label={`Regenerate ${token.name}`}
                  >
                    <Box component="span" sx={{ display: { xs: 'none', sm: 'inline' } }}>
                      Regenerate
                    </Box>
                  </SButton>
                  <IconBtn
                    tone="danger"
                    aria-label={`Delete ${token.name}`}
                    onClick={() => setConfirmAction({ type: 'delete', token })}
                  >
                    <TrashIcon />
                  </IconBtn>
                </Box>
              </SettingRow>
            ))
          )}
        </SettingsCard>
        <Box sx={{ fontSize: 12.5, color: C.muted, px: { xs: '6px', sm: 0 } }}>
          A token is shown once, when you create or regenerate it. Delete one to cut off whatever uses it.
        </Box>
      </SettingsSection>

      {/* Create */}
      <Dialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        PaperProps={{ sx: dialogPaperSx }}
        maxWidth="xs"
        fullWidth
      >
        <DialogTitle sx={dialogTitleSx}>Create an upload token</DialogTitle>
        <DialogContent>
          <Typography sx={helperTextSx}>
            Name it after the tool or machine that will use it, so you know which one to revoke later.
          </Typography>
          <TextField
            fullWidth
            size="small"
            autoFocus
            label="Name"
            placeholder="Capture PC"
            value={name}
            inputProps={{ maxLength: NAME_MAX }}
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !busy) {
                e.preventDefault()
                handleCreate()
              }
            }}
            sx={{ ...inputSx, mt: 2 }}
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setCreateOpen(false)} sx={{ textTransform: 'none' }}>
            Cancel
          </Button>
          <Button variant="contained" disabled={busy} onClick={handleCreate} sx={{ textTransform: 'none' }}>
            {busy ? <CircularProgress size={20} /> : 'Create'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Reveal-once secret */}
      <Dialog
        open={Boolean(revealed)}
        onClose={() => setRevealed(null)}
        PaperProps={{ sx: dialogPaperSx }}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle sx={dialogTitleSx}>
          {revealed?.isNew ? 'Your new upload token' : 'Your regenerated upload token'}
        </DialogTitle>
        <DialogContent>
          <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1 }}>
            <Chip label="Shown once" color="warning" size="small" sx={{ fontWeight: 700 }} />
            <Typography sx={{ ...helperTextSx, fontSize: 13 }}>
              Copy it now — you won't be able to see it again.
            </Typography>
          </Stack>

          <Box
            sx={{
              ...rowBoxSx,
              alignItems: 'center',
              bgcolor: 'var(--fs-shade, #00000059)',
            }}
          >
            <Typography
              sx={{
                fontFamily: 'monospace',
                fontSize: 13,
                color: 'rgb(var(--fs-text))',
                wordBreak: 'break-all',
                flexGrow: 1,
              }}
            >
              {revealed?.secret}
            </Typography>
            <Tooltip title="Copy">
              <IconButton size="small" onClick={() => copy(revealed?.secret)} sx={{ color: 'rgb(var(--fs-link))' }}>
                <ContentCopyIcon fontSize="small" />
              </IconButton>
            </Tooltip>
          </Box>

          <Typography sx={{ ...helperTextSx, fontSize: 13, mt: 2.5, mb: 1 }}>
            Send it as a bearer token to upload a video or an image:
          </Typography>
          <Box
            component="pre"
            sx={{
              ...rowBoxSx,
              display: 'block',
              bgcolor: 'var(--fs-shade, #00000059)',
              fontFamily: 'monospace',
              fontSize: 12,
              color: 'rgb(var(--fs-text) / 0.851)',
              overflowX: 'auto',
              m: 0,
              whiteSpace: 'pre',
            }}
          >
            {`curl -X POST ${window.location.origin}/api/upload/token \\
  -H "Authorization: Bearer ${revealed?.secret || ''}" \\
  -F "file=@clip.mp4" \\
  -F "title=My clip" \\
  -F "folder=uploads"`}
          </Box>
          <Typography sx={{ ...helperTextSx, fontSize: 13, mt: 2 }}>
            Titles, folders, games and tags can all be set on the upload —{' '}
            <a href={DOCS_URL} target="_blank" rel="noopener noreferrer" style={docsLinkStyle}>
              see the documentation
            </a>
            .
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button variant="contained" onClick={() => setRevealed(null)} sx={{ textTransform: 'none' }}>
            Done
          </Button>
        </DialogActions>
      </Dialog>

      {/* Regenerate / delete confirmation */}
      <Dialog
        open={Boolean(confirmAction)}
        onClose={() => setConfirmAction(null)}
        PaperProps={{ sx: dialogPaperSx }}
        maxWidth="xs"
        fullWidth
      >
        <DialogTitle sx={dialogTitleSx}>
          {confirmAction?.type === 'delete' ? 'Delete this token?' : 'Regenerate this token?'}
        </DialogTitle>
        <DialogContent>
          <Typography sx={helperTextSx}>
            {confirmAction?.type === 'delete'
              ? `Anything using "${confirmAction?.token?.name}" will stop being able to upload immediately. This cannot be undone.`
              : `"${confirmAction?.token?.name}" gets a new secret and the old one stops working immediately. You will need to update whatever uses it.`}
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirmAction(null)} sx={{ textTransform: 'none' }}>
            Cancel
          </Button>
          <Button
            variant="contained"
            color={confirmAction?.type === 'delete' ? 'error' : 'primary'}
            disabled={busy}
            onClick={() =>
              confirmAction?.type === 'delete'
                ? handleDelete(confirmAction.token)
                : handleRegenerate(confirmAction.token)
            }
            sx={{ textTransform: 'none' }}
          >
            {busy ? <CircularProgress size={20} /> : confirmAction?.type === 'delete' ? 'Delete' : 'Regenerate'}
          </Button>
        </DialogActions>
      </Dialog>
    </SettingsPage>
  )
}

export default UploadTokens
