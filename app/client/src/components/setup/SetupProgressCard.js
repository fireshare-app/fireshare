import React from 'react'
import Box from '@mui/material/Box'
import LightTooltip from '../ui/LightTooltip'

/*
 * The sidebar's reminder of an unfinished setup wizard, from the "Sidebar states"
 * board of the design canvas. With the sidebar collapsed, a progress ring stands
 * in for the card.
 */

const cardButton = {
  height: 36,
  boxSizing: 'border-box',
  borderRadius: '8px',
  font: 'inherit',
  fontSize: 13,
  cursor: 'pointer',
  transition: 'background-color 0.15s, border-color 0.15s',
  '&:focus-visible': { outline: '2px solid rgb(var(--fs-accent))', outlineOffset: '2px' },
}

const RING_RADIUS = 20
const RING_LENGTH = 2 * Math.PI * RING_RADIUS

export default function SetupProgressCard({ open, doneCount, total, onContinue, onHide }) {
  const [confirming, setConfirming] = React.useState(false)
  const progress = total ? doneCount / total : 0

  if (!open) {
    const filled = RING_LENGTH * progress
    return (
      <LightTooltip arrow placement="right" title="Continue setup">
        <Box
          component="button"
          type="button"
          aria-label={`Continue setup, ${doneCount} of ${total} steps done`}
          onClick={onContinue}
          sx={{
            position: 'relative',
            width: 48,
            height: 48,
            margin: '12px auto 8px',
            padding: 0,
            border: 0,
            borderRadius: '50%',
            background: 'rgb(var(--fs-accent) / 0.102)',
            color: 'rgb(var(--fs-text))',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            cursor: 'pointer',
            flexShrink: 0,
            '&:hover': { background: 'rgb(var(--fs-accent) / 0.2)' },
            '&:focus-visible': { outline: '2px solid rgb(var(--fs-accent))', outlineOffset: '2px' },
          }}
        >
          <svg
            width="48"
            height="48"
            viewBox="0 0 48 48"
            aria-hidden="true"
            style={{ position: 'absolute', inset: 0, transform: 'rotate(-90deg)' }}
          >
            <circle cx="24" cy="24" r={RING_RADIUS} fill="none" stroke="#FFFFFF1F" strokeWidth="3" />
            {filled > 0 && (
              <circle
                cx="24"
                cy="24"
                r={RING_RADIUS}
                fill="none"
                stroke="#FFFFFF"
                strokeWidth="3"
                strokeLinecap="round"
                strokeDasharray={`${filled.toFixed(1)} ${RING_LENGTH.toFixed(1)}`}
              />
            )}
          </svg>
          <span style={{ fontSize: 12, fontWeight: 700 }}>
            {doneCount}/{total}
          </span>
        </Box>
      </LightTooltip>
    )
  }

  return (
    <Box
      component="section"
      aria-label="Setup progress"
      sx={{
        margin: '12px 12px 4px',
        flexShrink: 0,
        padding: '14px',
        border: '1px solid rgb(var(--fs-accent) / 0.349)',
        borderRadius: '10px',
        background: 'rgb(var(--fs-accent) / 0.102)',
        color: 'rgb(var(--fs-text))',
        whiteSpace: 'normal',
        lineHeight: 'normal',
        fontFamily: "Inter, 'IBM Plex Sans', system-ui, sans-serif",
      }}
    >
      {confirming ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
          <span style={{ fontSize: 14, fontWeight: 700 }}>Hide the setup guide?</span>
          <span style={{ fontSize: 12, lineHeight: 1.45, color: 'rgb(var(--fs-muted))' }}>
            It won't come back on its own. You can restart it from Settings.
          </span>
          <div style={{ display: 'flex', gap: '8px', marginTop: 4 }}>
            <Box
              component="button"
              type="button"
              onClick={() => setConfirming(false)}
              sx={{
                ...cardButton,
                flex: 1,
                border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.149)',
                background: 'transparent',
                color: 'rgb(var(--fs-text))',
                fontWeight: 600,
                '&:hover': { background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)', borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.251)' },
              }}
            >
              Keep it
            </Box>
            <Box
              component="button"
              type="button"
              onClick={onHide}
              sx={{
                ...cardButton,
                flex: 1,
                border: 0,
                background: 'rgb(var(--fs-text))',
                color: 'rgb(var(--fs-panel))',
                fontWeight: 700,
                '&:hover': { background: 'rgb(var(--fs-bright))' },
              }}
            >
              Hide
            </Box>
          </div>
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: '8px' }}>
            <span style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '2px' }}>
              <span style={{ fontSize: 14, fontWeight: 700 }}>Finish setting up</span>
              <span style={{ fontSize: 12, color: 'rgb(var(--fs-muted))' }}>
                {doneCount} of {total} steps done
              </span>
            </span>
            <Box
              component="button"
              type="button"
              aria-label="Dismiss the setup guide"
              onClick={() => setConfirming(true)}
              sx={{
                width: 36,
                height: 36,
                margin: '-9px -9px 0 0',
                border: 0,
                borderRadius: '8px',
                background: 'transparent',
                color: 'rgb(var(--fs-muted))',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                cursor: 'pointer',
                flexShrink: 0,
                '&:hover': { background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)', color: 'rgb(var(--fs-text))' },
                '&:focus-visible': { outline: '2px solid rgb(var(--fs-accent))' },
              }}
            >
              <svg
                width="15"
                height="15"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.2"
                strokeLinecap="round"
                aria-hidden="true"
              >
                <path d="M6 6l12 12M18 6L6 18" />
              </svg>
            </Box>
          </div>
          <div style={{ height: 4, borderRadius: 2, background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.102)', overflow: 'hidden' }}>
            <div
              style={{
                height: '100%',
                width: `${progress * 100}%`,
                background: '#FFFFFF',
                borderRadius: 2,
              }}
            />
          </div>
          <Box
            component="button"
            type="button"
            onClick={onContinue}
            sx={{
              ...cardButton,
              border: 0,
              background: 'rgb(var(--fs-button))',
              color: '#FFFFFF',
              fontWeight: 700,
              '&:hover': { background: 'rgb(var(--fs-accent-deep))' },
            }}
          >
            Continue setup
          </Box>
        </div>
      )}
    </Box>
  )
}
