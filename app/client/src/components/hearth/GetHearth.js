import React from 'react'
import Box from '@mui/material/Box'
import DownloadIcon from '@mui/icons-material/Download'
import { SButton, settingsLinkSx, SETTINGS_COLORS as C } from '../settings/SettingsUI'
import { CopyButton } from '../quick/quickUi'
import { hearthDownloads, onPhone, serverAddress } from '../../common/hearth'

const titleSx = { m: 0, fontSize: 15, fontWeight: 600, color: 'rgb(var(--fs-text))', lineHeight: 1.4 }
const hintSx = { m: 0, mt: '3px', fontSize: 14, lineHeight: 1.5, color: C.muted }

/** How to get Hearth, the desktop app, and to this server with it. On a phone, only what to
 * take to a computer. */
export default function GetHearth({ main = true }) {
  const [first, ...others] = hearthDownloads()
  const phone = onPhone()
  const address = serverAddress()
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: '20px', textAlign: 'left' }}>
      <Box>
        <Box component="h2" sx={titleSx}>
          {phone ? 'Hearth is for computers' : '1. Get Hearth'}
        </Box>
        <Box component="p" sx={hintSx}>
          {phone ? 'Open this page on one with Windows, Mac or Linux.' : 'It’s the desktop app for Fireshare servers.'}
        </Box>
        {!phone && (
          <>
            <SButton
              component="a"
              href={first.url}
              rel="noreferrer"
              variant={main ? 'primary' : 'outline'}
              startIcon={<DownloadIcon />}
              sx={{
                width: '100%',
                height: 48,
                mt: '14px',
                fontSize: 15,
                borderRadius: '12px',
                '& svg': { width: 20, height: 20 },
              }}
            >
              Get Hearth for {first.name}
            </SButton>
            <Box sx={{ mt: '10px', textAlign: 'center', fontSize: 13, color: C.faint, '& a': settingsLinkSx }}>
              Also for{' '}
              {others.map(({ system, name, url }, n) => (
                <React.Fragment key={system}>
                  {n > 0 && ' and '}
                  <a href={url} rel="noreferrer">
                    {name}
                  </a>
                </React.Fragment>
              ))}
            </Box>
          </>
        )}
      </Box>
      <Box>
        <Box component="h2" sx={titleSx}>
          {phone ? 'This server’s address' : '2. Add this server'}
        </Box>
        <Box component="p" sx={hintSx}>
          {phone ? 'Type it into Hearth, and sign in there.' : 'Type this address into Hearth, and sign in there.'}
        </Box>
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: 1,
            mt: '12px',
            p: '5px 5px 5px 14px',
            border: `1px solid ${C.cardBorder}`,
            borderRadius: '12px',
          }}
        >
          <Box
            component="code"
            sx={{
              flex: 1,
              minWidth: 0,
              fontFamily: 'Consolas, Menlo, Monaco, monospace',
              fontSize: 13.5,
              color: C.soft,
              overflowWrap: 'anywhere',
            }}
          >
            {address}
          </Box>
          <CopyButton url={address} label="Copy" what="address" />
        </Box>
      </Box>
    </Box>
  )
}
