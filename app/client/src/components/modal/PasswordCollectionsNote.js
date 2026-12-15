import * as React from 'react'
import { Typography } from '@mui/material'
import { helperTextSx } from '../../common/modalStyles'

const quoted = (titles) => {
  const q = titles.map((t) => `“${t}”`)
  return q.length < 2 ? q.join('') : `${q.slice(0, -1).join(', ')} and ${q[q.length - 1]}`
}

/**
 * Under a video's password: the password-protected collections whose own
 * password opens the video too (the details' `password_collections`), so the
 * owner knows changing this password doesn't shut those visitors out.
 */
const PasswordCollectionsNote = ({ collections }) => {
  if (!collections?.length) return null
  const titles = quoted(collections.map((c) => c.title))
  const text =
    collections.length === 1
      ? `The password of the collection ${titles} opens it too.`
      : `The passwords of the collections ${titles} open it too.`
  return <Typography sx={{ ...helperTextSx, fontSize: 12, mt: 0.75 }}>{text}</Typography>
}

export default PasswordCollectionsNote
