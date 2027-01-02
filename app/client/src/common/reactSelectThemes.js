import zIndex from '@mui/material/styles/zIndex'

export const folderSelectTheme = {
  control: (styles) => ({
    ...styles,
    backgroundColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
    borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.149)',
    borderRadius: '8px',
    boxShadow: 'none',
    '&:hover': {
      borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.333)',
    },
    color: 'rgb(var(--fs-text))',
    fontSize: 14,
    fontFamily: 'Inter, sans-serif',
  }),
  menuPortal: (styles) => ({
    ...styles,
    zIndex: 2000,
  }),
  menu: (styles) => ({
    ...styles,
    borderRadius: '8px',
    marginTop: 4,
    backgroundColor: 'rgb(var(--fs-panel))',
    border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)',
    boxShadow: '0 8px 24px #00000066',
    zIndex: zIndex.modal + 1,
  }),
  menuList: (styles) => ({
    ...styles,
    backgroundColor: 'transparent',
    padding: 4,
  }),
  valueContainer: (styles) => ({
    ...styles,
    paddingRight: 0,
  }),
  singleValue: (styles) => ({
    ...styles,
    color: 'rgb(var(--fs-text))',
    fontSize: 14,
    fontFamily: 'Inter, sans-serif',
  }),
  placeholder: (styles) => ({
    ...styles,
    color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))',
    fontSize: 14,
    fontFamily: 'Inter, sans-serif',
  }),
  dropdownIndicator: (styles) => ({
    ...styles,
    color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))',
    '&:hover': { color: 'rgb(var(--fs-text))' },
  }),
  indicatorSeparator: () => ({ display: 'none' }),
  option: (styles, { isFocused, isSelected }) => ({
    ...styles,
    backgroundColor: isSelected ? 'rgb(var(--fs-accent) / 0.149)' : isFocused ? 'rgb(var(--fs-tint, var(--fs-text)) / 0.102)' : 'transparent',
    borderRadius: '6px',
    color: isSelected ? 'rgb(var(--fs-text))' : 'rgb(var(--fs-text) / 0.8)',
    fontSize: 14,
    fontFamily: 'Inter, sans-serif',
    padding: '8px 10px',
    cursor: 'pointer',
    overflow: 'hidden',
    textOverflow: 'ellipsis',
    whiteSpace: 'nowrap',
    marginBottom: 2,
    '&:active': {
      backgroundColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.149)',
    },
  }),
}

export const sortSelectTheme = {
  control: (styles) => ({
    ...styles,
    backgroundColor: 'rgb(var(--fs-page))',
    borderColor: 'rgb(var(--fs-accent-strong))',
    borderRadius: 10,
    '&:hover': {
      borderColor: 'rgb(var(--fs-accent-strong))',
    },
    color: 'rgb(var(--fs-text))',
  }),
  menu: (styles) => ({
    ...styles,
    borderRadius: 0,
    marginTop: 0,
    backgroundColor: 'rgb(var(--fs-page))',
    '&:hover': {
      borderColor: 'rgb(var(--fs-accent-strong))',
    },
  }),
  menuPortal: (styles) => ({
    ...styles,
    zIndex: 2000,
  }),
  menuList: (styles) => ({
    ...styles,
    backgroundColor: 'rgb(var(--fs-page))',
    padding: 0,
  }),
  valueContainer: (styles) => ({
    ...styles,
    paddingRight: 0,
  }),
  singleValue: (styles) => ({
    ...styles,
    color: 'rgb(var(--fs-text))',
  }),
  option: (styles, { isFocused, isSelected }) => ({
    backgroundColor: 'rgb(var(--fs-raised-hover))',
    boxSizing: 'border-box',
    display: 'block',
    fontSize: 'inherit',
    label: 'option',
    padding: '8px 12px',
    userSelect: 'none',
    width: '100%',
    '&:hover': {
      backgroundColor: 'rgb(var(--fs-accent))',
    },
  }),
}
