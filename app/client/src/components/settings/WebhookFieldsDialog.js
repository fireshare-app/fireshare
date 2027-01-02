import React from 'react'
import Box from '@mui/material/Box'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import { copyToClipboard, useMobileFullScreenDialog } from '../../common/utils'
import { dialogTitleSx } from '../../common/modalStyles'
import { SButton, SETTINGS_COLORS as C } from './SettingsUI'

// The [[fields]] a custom webhook's JSON payload can hold. The server fills them in
// (cli.py _generic_webhook_values); keep the two lists the same.
export const WEBHOOK_FIELDS = [
  { name: 'video_url', what: 'A link to the video', sample: `${window.location.origin}/w/c415d34530d15b28` },
  { name: 'video_title', what: 'The video’s title', sample: 'That "impossible" flank' },
  { name: 'video_description', what: 'The video’s description', sample: 'Two squads, one grenade.' },
  {
    name: 'uploader_name',
    what: 'Who uploaded it: their display name, or username. A video found by a library scan is credited to the admin',
    sample: 'Shane',
  },
  { name: 'game_name', what: 'The video’s game, or its games separated by commas', sample: 'Apex Legends' },
  { name: 'tags', what: 'The video’s tags, separated by commas', sample: 'Clutch, Funny' },
]

export const WEBHOOK_EXAMPLE = {
  title: '[[video_title]]',
  message: '[[uploader_name]] uploaded a new [[game_name]] clip: [[video_url]]',
  tags: '[[tags]]',
}

/** The payload as Fireshare sends it: each [[field]] replaced, its value JSON-escaped
 * so quotes can't break the payload, unknown ones left as they are. */
export function fillWebhookFields(payload) {
  const values = Object.fromEntries(WEBHOOK_FIELDS.map((f) => [f.name, JSON.stringify(f.sample).slice(1, -1)]))
  const text = JSON.stringify(payload).replace(/\[\[(\w+)\]\]/g, (m, name) => values[name] ?? m)
  return JSON.parse(text)
}

const codeSx = {
  m: 0,
  p: '12px 14px',
  borderRadius: '10px',
  border: `1px solid ${C.rowBorder}`,
  bgcolor: 'rgb(var(--fs-panel))',
  fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
  fontSize: 12.5,
  lineHeight: 1.6,
  color: 'rgb(var(--fs-bright))',
  whiteSpace: 'pre-wrap',
  overflowWrap: 'anywhere',
}

const headSx = { fontSize: 12, fontWeight: 700, letterSpacing: '0.04em', textTransform: 'uppercase', color: C.muted }

export default function WebhookFieldsDialog({ open, onClose, onUseExample, canUse, onAlert }) {
  const dialogProps = useMobileFullScreenDialog()
  const copy = async (name) => {
    try {
      await copyToClipboard(`[[${name}]]`)
      onAlert?.({ open: true, type: 'info', message: `Copied [[${name}]].` })
    } catch {
      onAlert?.({ open: true, type: 'error', message: 'Could not copy. Select it and copy it.' })
    }
  }
  const example = JSON.stringify(WEBHOOK_EXAMPLE, null, 2)
  const sent = JSON.stringify(fillWebhookFields(WEBHOOK_EXAMPLE), null, 2)

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth {...dialogProps}>
      <DialogTitle sx={{ ...dialogTitleSx, pb: 1 }}>Fireshare fields</DialogTitle>
      <DialogContent
        sx={{ display: 'flex', flexDirection: 'column', gap: '20px', pt: '4px !important', '& > *': { flexShrink: 0 } }}
      >
        <Box sx={{ fontSize: 14, lineHeight: 1.55, color: C.muted }}>
          Put any of these inside a string in your JSON payload. When a new video is announced, Fireshare replaces each
          one with that video’s value. One the video doesn’t have, such as a game, becomes an empty string. Click a
          field to copy it.
        </Box>

        <Box sx={{ border: `1px solid ${C.rowBorder}`, borderRadius: '12px', overflow: 'hidden', flexShrink: 0 }}>
          {WEBHOOK_FIELDS.map((f, i) => (
            <Box
              key={f.name}
              sx={{
                display: 'grid',
                gridTemplateColumns: { xs: '1fr', sm: '190px 1fr' },
                gap: { xs: '6px', sm: '14px' },
                alignItems: 'start',
                px: '14px',
                py: '12px',
                borderTop: i ? `1px solid ${C.rowBorder}` : 'none',
              }}
            >
              <Box
                component="button"
                type="button"
                onClick={() => copy(f.name)}
                title={`Copy [[${f.name}]]`}
                sx={{
                  justifySelf: 'start',
                  p: '3px 8px',
                  border: `1px solid ${C.rowBorder}`,
                  borderRadius: '6px',
                  bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.05)',
                  color: 'rgb(var(--fs-text))',
                  cursor: 'pointer',
                  fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
                  fontSize: 12.5,
                  '&:hover': { bgcolor: 'rgb(var(--fs-line) / 0.12)' },
                }}
              >
                [[{f.name}]]
              </Box>
              <Box sx={{ minWidth: 0 }}>
                <Box sx={{ fontSize: 13.5, lineHeight: 1.5 }}>{f.what}</Box>
                <Box sx={{ fontSize: 12.5, color: C.muted, mt: '2px', overflowWrap: 'anywhere' }}>e.g. {f.sample}</Box>
              </Box>
            </Box>
          ))}
        </Box>

        <Box sx={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
          <Box sx={headSx}>Example payload</Box>
          <Box component="pre" sx={codeSx}>
            {example}
          </Box>
        </Box>
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
          <Box sx={headSx}>What Fireshare sends for it</Box>
          <Box component="pre" sx={codeSx}>
            {sent}
          </Box>
          <Box sx={{ fontSize: 12.5, color: C.muted, lineHeight: 1.5 }}>
            Quotes and other special characters in a value are escaped, so they can’t break your JSON. Send test fills
            the fields with sample values.
          </Box>
        </Box>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2.5, gap: 1 }}>
        {canUse && (
          <SButton variant="ghost" onClick={() => onUseExample(example)}>
            Use this example
          </SButton>
        )}
        <SButton variant="primary" onClick={onClose}>
          Done
        </SButton>
      </DialogActions>
    </Dialog>
  )
}
