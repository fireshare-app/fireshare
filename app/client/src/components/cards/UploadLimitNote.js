import React from 'react'
import { Box, Typography } from '@mui/material'
import { bestForEditingLabel, maxUploadLabel } from '../../common/uploadLimits'

/**
 * At the foot of an upload dialog: the largest file the server takes and, for videos, the
 * largest that edits well on it. Nothing where neither is limited.
 */
export default function UploadLimitNote({ video = false }) {
  const limit = maxUploadLabel()
  const best = video ? bestForEditingLabel() : null
  if (!limit && !best) return null
  return (
    <Box sx={{ mr: 'auto', pr: 2, minWidth: 0 }}>
      {limit && <Typography sx={{ fontSize: 12, color: '#FFFFFF80' }}>Up to {limit} per file</Typography>}
      {best && <Typography sx={{ fontSize: 12, color: '#FFFFFF80' }}>Best for editing here: {best}</Typography>}
    </Box>
  )
}
