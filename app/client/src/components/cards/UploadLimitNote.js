import React from 'react'
import { Typography } from '@mui/material'
import { maxUploadLabel } from '../../common/uploadLimits'

/** The largest file the server takes, at the foot of an upload dialog. Nothing without a limit. */
export default function UploadLimitNote() {
  const limit = maxUploadLabel()
  if (!limit) return null
  return <Typography sx={{ mr: 'auto', fontSize: 12, color: '#FFFFFF80' }}>Up to {limit} per file</Typography>
}
