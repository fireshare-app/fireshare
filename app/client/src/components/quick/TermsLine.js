import React from 'react'
import { Box } from '@mui/material'
import { SETTINGS_COLORS as C } from '../settings/SettingsUI'

const TermsLink = ({ href, children }) => (
  <Box
    component="a"
    href={href}
    target="_blank"
    rel="noopener noreferrer"
    sx={{ color: 'inherit', textUnderlineOffset: '2px', '&:hover': { textDecoration: 'none' } }}
  >
    {children}
  </Box>
)

/** What people agree to by uploading, by the upload box. Nothing without a link to it (Settings →
 * Quick Share → Terms). */
export default function TermsLine({ info, sx }) {
  const links = [
    info.terms_url && (
      <TermsLink key="terms" href={info.terms_url}>
        Terms
      </TermsLink>
    ),
    info.privacy_url && (
      <TermsLink key="privacy" href={info.privacy_url}>
        Privacy Policy
      </TermsLink>
    ),
  ].filter(Boolean)
  if (!links.length) return null
  return (
    <Box className="qs-terms" sx={{ textAlign: 'center', fontSize: 13, lineHeight: 1.5, color: C.faint, ...sx }}>
      By uploading you agree to the {links[0]}
      {links[1] && <> and {links[1]}</>}.
    </Box>
  )
}
