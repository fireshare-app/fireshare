// Shared dark-theme style constants for dialogs and modals

export const labelSx = {
  fontSize: 12,
  color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))',
  mb: 1,
  textTransform: 'uppercase',
  letterSpacing: '0.08em',
}

export const inputSx = {
  '& .MuiOutlinedInput-root': {
    color: 'rgb(var(--fs-text))',
    bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
    borderRadius: '8px',
    '& fieldset': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.149)' },
    '&:hover fieldset': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.333)' },
    '&.Mui-focused fieldset': { borderColor: 'rgb(var(--fs-accent))' },
  },
}

export const rowBoxSx = {
  display: 'flex',
  alignItems: 'center',
  gap: 1.5,
  bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.149)',
  borderRadius: '8px',
  px: 1.5,
  py: 1,
}

export const dialogPaperSx = {
  bgcolor: 'rgb(var(--fs-panel))',
  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)',
  borderRadius: '12px',
  boxShadow: '0 16px 48px #00000099',
}

// A dialog that goes fullScreen on small viewports still gets the dark surface,
// but the rounded corners, border and drop shadow only make sense when the
// paper floats above the page — edge to edge they read as rendering artifacts.
export const fullScreenDialogPaperSx = {
  bgcolor: 'rgb(var(--fs-panel))',
  border: 'none',
  borderRadius: 0,
  boxShadow: 'none',
  backgroundImage: 'none',
}

export const dialogTitleSx = {
  fontWeight: 800,
  color: 'rgb(var(--fs-text))',
}

export const checkboxSx = {
  color: 'rgb(var(--fs-text) / max(0.2, var(--fs-least, 0)))',
  '&.Mui-checked': { color: 'rgb(var(--fs-accent))' },
  p: 0.5,
}

export const helperTextSx = {
  fontSize: 14,
  color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))',
}

export const timeInputStyle = {
  background: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.149)',
  borderRadius: 6,
  color: 'rgb(var(--fs-text))',
  fontSize: 13,
  padding: '4px 8px',
  colorScheme: 'var(--fs-scheme, dark)',
  flex: 1,
}

// The theme strips MuiSwitch's default padding to get a compact track, which
// also removes the space that normally sits between a switch and its label.
// A Checkbox keeps its own padding, so this is only needed for switches.
export const switchLabelSx = { ml: 1 }

// A small segmented switch inside a dialog.
export const toggleGroupSx = {
  bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.031)',
  borderRadius: '8px',
  '& .MuiToggleButton-root': {
    color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))',
    borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.122)',
    textTransform: 'none',
    fontSize: 13,
    py: 0.5,
    '&.Mui-selected': {
      color: 'rgb(var(--fs-text))',
      bgcolor: 'rgb(var(--fs-accent) / 0.2)',
      '&:hover': { bgcolor: 'rgb(var(--fs-accent) / 0.267)' },
    },
  },
}
