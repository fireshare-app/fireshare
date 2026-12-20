import React from 'react'
import Box from '@mui/material/Box'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import { SButton, SETTINGS_COLORS as C } from '../settings/SettingsUI'
import { dialogTitleSx } from '../../common/modalStyles'
import { useMobileFullScreenDialog } from '../../common/utils'

// The OBS settings that keep a stream's delay low, for Settings › Live streaming.
// The figures are from a stopwatch test: a 1080p60 stream from OBS with NVENC
// H.264, timed from the OBS scene to the room page. MediaMTX already serves 1 s
// segments in 200 ms parts (app/mediamtx/mediamtx.yml), so what is left is the
// encoder: every frame it holds back before sending is delay the viewer sees.

const VIDEO = [
  { name: 'Base (Canvas) Resolution', value: '1920x1080' },
  { name: 'Output (Scaled) Resolution', value: '1920x1080' },
  { name: 'FPS', value: '60' },
]

const OUTPUT = [
  { name: 'Output Mode', value: 'Advanced', why: 'Shows the encoder settings below.' },
  {
    name: 'Video Encoder',
    value: 'NVIDIA NVENC H.264',
    why: 'Or your GPU’s own H.264 encoder (AMD, Intel). Use H.264, not HEVC or AV1: every browser plays it.',
  },
  { name: 'Rate Control', value: 'CBR' },
  { name: 'Bitrate', value: '10000 Kbps', why: 'For 1080p60. Lower it if your upload can’t keep up.' },
  {
    name: 'Keyframe Interval',
    value: '1 s',
    key: true,
    why: 'The most important one. Each segment ends on a keyframe, so this sets how far behind viewers start.',
  },
  { name: 'Preset', value: 'P6: Slower', why: 'Doesn’t change the delay. Go lower if OBS reports encoding lag.' },
  { name: 'Tuning', value: 'Ultra Low Latency', key: true, why: 'Low Latency also works, about 0.7 s slower.' },
  { name: 'Multipass Mode', value: 'Single Pass', key: true, why: 'A second pass holds frames back.' },
  { name: 'Profile', value: 'high' },
  { name: 'Look-ahead', value: 'Off', key: true, why: 'Look-ahead keeps a queue of frames before encoding each one.' },
  { name: 'Adaptive Quantization', value: 'On', why: 'Doesn’t change the delay.' },
  { name: 'B-Frames', value: '0', key: true, why: 'A B-frame can’t be sent until the frame after it is encoded.' },
]

function Group({ title, where, rows }) {
  return (
    <Box sx={{ mt: '18px' }}>
      <Box sx={{ fontSize: 14, fontWeight: 700, color: C.text }}>{title}</Box>
      <Box sx={{ fontSize: 12.5, color: C.faint, mb: '8px' }}>{where}</Box>
      <Box sx={{ border: `1px solid ${C.cardBorder}`, borderRadius: '10px', bgcolor: C.card, overflow: 'hidden' }}>
        {rows.map((r, i) => (
          <Box
            key={r.name}
            sx={{
              display: 'grid',
              gridTemplateColumns: { xs: '1fr', sm: '190px 1fr' },
              gap: { xs: '2px', sm: '16px' },
              px: '14px',
              py: '10px',
              borderTop: i ? `1px solid ${C.rowBorder}` : 'none',
            }}
          >
            <Box sx={{ fontSize: 13.5, color: C.muted }}>{r.name}</Box>
            <Box>
              <Box sx={{ fontSize: 13.5, fontWeight: 600, color: r.key ? C.link : C.text }}>{r.value}</Box>
              {r.why && <Box sx={{ fontSize: 12.5, color: C.faint, lineHeight: 1.45, mt: '2px' }}>{r.why}</Box>}
            </Box>
          </Box>
        ))}
      </Box>
    </Box>
  )
}

export default function ObsSettingsDialog({ open, onClose }) {
  const dialogProps = useMobileFullScreenDialog()
  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth {...dialogProps}>
      <DialogTitle sx={dialogTitleSx}>Recommended OBS settings</DialogTitle>
      <DialogContent sx={{ pt: 0 }}>
        <Box sx={{ fontSize: 13.5, color: C.muted, lineHeight: 1.55 }}>
          With these, a 1080p 60 fps stream reached viewers about <b style={{ color: C.text }}>1.8 seconds</b> after OBS
          showed it, or about 2.5 seconds with the Low Latency tuning. The settings in blue matter most. A viewer on a
          slow connection may sit a little further behind.
        </Box>
        <Group title="Video" where="OBS › Settings › Video" rows={VIDEO} />
        <Group title="Streaming encoder" where="OBS › Settings › Output › Streaming" rows={OUTPUT} />
        <Box sx={{ fontSize: 12.5, color: C.faint, lineHeight: 1.5, mt: '14px' }}>
          Encoding on the CPU with x264? Use Keyframe Interval 1 s, CPU Usage Preset veryfast and Tune zerolatency,
          which also turns B-frames off.
        </Box>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2.5 }}>
        <SButton onClick={onClose}>Close</SButton>
      </DialogActions>
    </Dialog>
  )
}
