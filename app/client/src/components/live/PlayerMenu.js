import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import Drawer from '@mui/material/Drawer'
import useMediaQuery from '@mui/material/useMediaQuery'
import CheckIcon from '@mui/icons-material/Check'
import SettingsRoundedIcon from '@mui/icons-material/Settings'
import { ControlButton } from './PlayerChrome'
import LowerDelay from './LowerDelay'
import { LIVE_COLORS as C } from './liveUi'

const rate = (bitrate) => `${Number((bitrate / 1e6).toFixed(1))} Mb/s`

function QualityList({ rows, limited, onPick, sheet }) {
  return (
    <>
      <Box role="radiogroup" aria-label="Quality">
        {rows.map((row) => (
          <ButtonBase
            key={row.value}
            role="radio"
            aria-checked={row.picked}
            disabled={row.off}
            onClick={() => onPick(row.value)}
            sx={{
              width: '100%',
              height: sheet ? 48 : 38,
              px: '10px',
              gap: '10px',
              borderRadius: '8px',
              justifyContent: 'flex-start',
              fontFamily: 'inherit',
              fontSize: sheet ? 15 : 13.5,
              fontWeight: 600,
              opacity: row.off ? 0.42 : 1,
              '&:hover, &:focus-visible': { bgcolor: 'rgb(var(--fs-line) / 0.12)' },
            }}
          >
            <CheckIcon sx={{ fontSize: 18, color: C.link, opacity: row.picked ? 1 : 0 }} />
            {row.name}
            <Box component="span" sx={{ ml: 'auto', pl: '20px', fontSize: 12.5, fontWeight: 500, color: C.muted }}>
              {row.hint}
            </Box>
          </ButtonBase>
        ))}
      </Box>
      {limited && (
        <Box
          sx={{
            m: '6px 4px 4px',
            p: '9px 11px',
            borderRadius: '8px',
            bgcolor: 'rgba(255,220,72,0.08)',
            border: '1px solid rgba(255,220,72,0.3)',
            fontSize: 12.5,
            lineHeight: 1.45,
            color: 'var(--fs-warn, #FFE58A)',
          }}
        >
          The server is making as many sizes as it can right now. Try again in a few minutes.
        </Box>
      )}
    </>
  )
}

/**
 * The player's settings button: the sizes the stream can be watched in, and how far behind
 * live to stay. `quality` is useLiveQuality's; `lowerDelay` is {on, onChange}, or null where
 * there is no choice; `open` and `onOpen` are the player's, which keeps its controls up
 * meanwhile. On a phone it comes from the bottom.
 */
export default function PlayerMenu({ quality, lowerDelay, open, onOpen }) {
  const phone = useMediaQuery((theme) => theme.breakpoints.down('sm'))
  const ref = React.useRef(null)
  const { pick, playing, source, sizes } = quality
  const popped = open && !phone

  React.useEffect(() => {
    if (!popped) return undefined
    const onDown = (e) => !ref.current?.contains(e.target) && onOpen(false)
    // Before the page's own Escape, which would leave theater mode too.
    const onKey = (e) => {
      if (e.key !== 'Escape') return
      e.stopPropagation()
      onOpen(false)
    }
    document.addEventListener('pointerdown', onDown)
    document.addEventListener('keydown', onKey, true)
    return () => {
      document.removeEventListener('pointerdown', onDown)
      document.removeEventListener('keydown', onKey, true)
    }
  }, [popped, onOpen])

  if (!sizes.length && !lowerDelay) return null
  const none = sizes.every((s) => !s.available)
  // With no size to go to, Auto is the stream itself.
  const shown = pick === 'auto' && none && playing === null ? 'source' : pick
  const sourceName = source.height ? `${source.height}p` : ''
  const now = playing ? `${playing}p` : sourceName
  const rows = [
    { value: 'auto', name: 'Auto', hint: shown === 'auto' && now ? `Now ${now}` : 'Fits your connection', off: none },
    { value: 'source', name: 'Source', hint: sourceName && `${sourceName}${source.fps > 30 ? source.fps : ''}` },
    ...sizes.map((s) => ({ value: s.height, name: `${s.height}p`, hint: rate(s.bitrate), off: !s.available })),
  ].map((row) => ({ ...row, picked: row.value === shown }))
  const list = sizes.length > 0 && (
    <QualityList
      rows={rows}
      limited={sizes.some((s) => !s.available)}
      sheet={phone}
      onPick={(value) => {
        quality.choose(value)
        onOpen(false)
      }}
    />
  )
  const delay = lowerDelay && (
    <>
      {list && <Box sx={{ height: '1px', m: '6px 4px', bgcolor: C.border }} />}
      <LowerDelay on={lowerDelay.on} onChange={lowerDelay.onChange} sheet={phone} />
    </>
  )
  // Named for what is in it.
  const title = delay ? 'Settings' : 'Quality'
  return (
    <Box ref={ref} sx={{ position: 'relative' }}>
      <ControlButton
        label={title}
        onClick={() => onOpen(!open)}
        sx={open ? { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.10)' } : undefined}
      >
        <SettingsRoundedIcon sx={{ fontSize: '20px !important' }} />
      </ControlButton>
      {typeof pick === 'number' && playing === pick && (
        <Box
          sx={{
            position: 'absolute',
            top: 0,
            right: -5,
            px: '3px',
            borderRadius: '4px',
            bgcolor: 'rgb(var(--fs-accent))',
            color: '#fff',
            fontSize: 9,
            fontWeight: 800,
            lineHeight: '13px',
            pointerEvents: 'none',
          }}
        >
          {pick}
        </Box>
      )}
      {popped && (
        <Box
          role="dialog"
          aria-label={title}
          sx={{
            position: 'absolute',
            zIndex: 3,
            right: -40,
            bottom: 52,
            width: 264,
            p: '6px',
            borderRadius: '12px',
            bgcolor: 'rgb(var(--fs-raised))',
            border: '1px solid rgb(var(--fs-edge))',
            boxShadow: '0 18px 44px rgba(0,0,0,0.55)',
            color: 'rgb(var(--fs-text))',
          }}
        >
          {list && (
            <Box
              sx={{
                px: '10px',
                pt: '5px',
                pb: '5px',
                fontSize: 11.5,
                fontWeight: 700,
                letterSpacing: '0.06em',
                color: C.faint,
              }}
            >
              QUALITY
            </Box>
          )}
          {list}
          {delay}
        </Box>
      )}
      {phone && (
        <Drawer
          anchor="bottom"
          open={open}
          onClose={() => onOpen(false)}
          onClick={(e) => e.stopPropagation()}
          // In full screen only what is inside the player shows.
          container={() => document.fullscreenElement || document.body}
          PaperProps={{
            role: 'dialog',
            'aria-label': title,
            sx: {
              bgcolor: 'rgb(var(--fs-card))',
              backgroundImage: 'none',
              borderTop: `1px solid ${C.border}`,
              borderRadius: '16px 16px 0 0',
              p: '8px 16px 20px',
              color: 'rgb(var(--fs-text))',
            },
          }}
        >
          <Box
            sx={{ width: 36, height: 4, borderRadius: 2, bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.22)', mx: 'auto', mb: '12px' }}
          />
          <Box sx={{ fontSize: 16, fontWeight: 700, mb: '8px' }}>{list ? 'Quality' : title}</Box>
          {list}
          {delay}
        </Drawer>
      )}
    </Box>
  )
}
