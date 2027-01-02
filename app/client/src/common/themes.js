/*
 * The colours of the interface. Each theme gives every name below a colour, and index.js puts the
 * chosen one on the page as CSS variables, so a stylesheet or an `sx` says what a colour is for:
 *
 *   rgb(var(--fs-card))          or see-through:          rgb(var(--fs-line) / 0.08)
 *
 * From the darkest:
 *
 *   text          what is read first
 *   void          laid over things to darken them       track         the groove of a switch or a bar
 *   well          behind pictures and videos            outline       a border that is seen
 *   panel         panels and dialogs                    edge          a border that stands out
 *   card          cards, menus and the sidebar          line-dim      a border that is grayed out
 *   page          the page itself                       line          hairlines and tints, see-through
 *   inset         a box in a panel
 *   lift          a glow, or a box that stands out      dim, faint, muted, soft, bright
 *   raised        buttons, and the chosen row           text, from hardly there to nearly white
 *   raised-hover  the same under the pointer
 *   selected      the chosen one of a few buttons
 *
 * and for what can be clicked or is chosen, from the darkest: accent-deepest, accent-deep,
 * button-hover, button, primary, accent-strong, accent, link, sky, pale, ice.
 *
 * A `light` theme turns that order around. Pictures and videos stay on dark in it, with MEDIA_THEME's
 * colours, by the class `on-media`. Its `status` is for red, yellow and green words, which are pale
 * everywhere else: var(--fs-bad, #FF99A2).
 *
 * A theme with more than colours has a stylesheet too, themes/<value>.css, under [data-theme].
 *
 * Red, green and yellow mean something and the logo's gradient is the logo's, so those are the same
 * in every theme and written where they are used. So are colours that are data, like a tag's.
 */
export const THEMES = [
  {
    value: 'navy',
    label: 'Navy',
    description: 'Deep blue, as Fireshare has always been.',
    colors: {
      text: '#FFFFFF',
      void: '#000A14',
      well: '#020D1A',
      panel: '#041223',
      card: '#0A1929',
      page: '#001E3C',
      inset: '#0B2138',
      lift: '#0E2A4A',
      raised: '#132F4C',
      'raised-hover': '#173A5E',
      selected: '#1E4976',
      track: '#2D3843',
      outline: '#1E4976',
      edge: '#265D97',
      'line-dim': '#3E5060',
      line: '#C2E0FF',
      dim: '#6F7E8C',
      faint: '#8A9BAD',
      muted: '#B2BAC2',
      soft: '#CDD2D7',
      bright: '#E7EBF0',
      'accent-deepest': '#004C99',
      'accent-deep': '#0059B2',
      'button-hover': '#1976D2',
      button: '#0072E5',
      primary: '#007FFF',
      'accent-strong': '#2684FF',
      accent: '#3399FF',
      link: '#66B2FF',
      sky: '#7FBFFF',
      pale: '#99CCF3',
      ice: '#CFE6FF',
    },
  },
  {
    value: 'slate',
    label: 'Slate',
    description: 'Dark gray with a hint of blue.',
    colors: {
      text: '#FFFFFF',
      void: '#05080E',
      well: '#070B11',
      panel: '#11151B',
      card: '#15191F',
      page: '#0C1016',
      inset: '#1C2027',
      lift: '#21262D',
      raised: '#24292F',
      'raised-hover': '#2E3239',
      selected: '#25456B',
      track: '#2C3138',
      outline: '#3A3F46',
      edge: '#4C5158',
      'line-dim': '#3F444C',
      line: '#D7DDE5',
      dim: '#777C84',
      faint: '#9499A1',
      muted: '#B4B9C1',
      soft: '#CED2D7',
      bright: '#E7EBF0',
      'accent-deepest': '#004C99',
      'accent-deep': '#0059B2',
      'button-hover': '#1976D2',
      button: '#0072E5',
      primary: '#007FFF',
      'accent-strong': '#2684FF',
      accent: '#3399FF',
      link: '#66B2FF',
      sky: '#7FBFFF',
      pale: '#99CCF3',
      ice: '#CFE6FF',
    },
  },
  {
    value: 'carbon',
    label: 'Carbon',
    description: 'Almost black, with no tint.',
    colors: {
      text: '#FFFFFF',
      void: '#030404',
      well: '#050506',
      panel: '#0C0D0E',
      card: '#101112',
      page: '#060708',
      inset: '#18191A',
      lift: '#1E1F20',
      raised: '#212223',
      'raised-hover': '#2B2C2D',
      selected: '#25456B',
      track: '#292A2C',
      outline: '#373839',
      edge: '#4A4B4C',
      'line-dim': '#3D3E3F',
      line: '#DBDCDE',
      dim: '#7B7C7E',
      faint: '#98999B',
      muted: '#B8B9BB',
      soft: '#D0D1D3',
      bright: '#E9EBEC',
      'accent-deepest': '#004C99',
      'accent-deep': '#0059B2',
      'button-hover': '#1976D2',
      button: '#0072E5',
      primary: '#007FFF',
      'accent-strong': '#2684FF',
      accent: '#3399FF',
      link: '#66B2FF',
      sky: '#7FBFFF',
      pale: '#99CCF3',
      ice: '#CFE6FF',
    },
  },
  {
    value: 'ember',
    label: 'Ember',
    description: 'Warm charcoal and orange.',
    colors: {
      text: '#FFFFFF',
      void: '#0A0605',
      well: '#0C0907',
      panel: '#171311',
      card: '#1B1714',
      page: '#110D0B',
      inset: '#221E1C',
      lift: '#282422',
      raised: '#2B2724',
      'raised-hover': '#35302E',
      selected: '#64361E',
      track: '#332F2C',
      outline: '#423D3A',
      edge: '#544F4D',
      'line-dim': '#484340',
      line: '#E0DBD8',
      dim: '#807B78',
      faint: '#9D9895',
      muted: '#BDB8B5',
      soft: '#D6D0CD',
      bright: '#EFE9E6',
      'accent-deepest': '#803400',
      'accent-deep': '#943F01',
      'button-hover': '#BA530F',
      button: '#BD5100',
      primary: '#D25C02',
      'accent-strong': '#D95F00',
      accent: '#E57230',
      link: '#ED9366',
      sky: '#F1A57F',
      pale: '#ECB89E',
      ice: '#FADCCE',
    },
  },
  {
    value: 'dusk',
    label: 'Dusk',
    description: 'Violet gray and violet.',
    colors: {
      text: '#FFFFFF',
      void: '#080611',
      well: '#0B0914',
      panel: '#15131F',
      card: '#191723',
      page: '#100E19',
      inset: '#201E2A',
      lift: '#262431',
      raised: '#292734',
      'raised-hover': '#33313E',
      selected: '#453B68',
      track: '#312F3D',
      outline: '#3F3D4B',
      edge: '#514F5D',
      'line-dim': '#454351',
      line: '#DCDAEA',
      dim: '#7C7A88',
      faint: '#9997A6',
      muted: '#B9B7C2',
      soft: '#D1D0D7',
      bright: '#EAEAF0',
      'accent-deepest': '#543993',
      'accent-deep': '#6243AB',
      'button-hover': '#7C5ECB',
      button: '#7E56DC',
      primary: '#8D60F5',
      'accent-strong': '#9168F5',
      accent: '#9D7DF8',
      link: '#B19CFA',
      sky: '#BCACFB',
      pale: '#C6BCF3',
      ice: '#E4DFFE',
    },
  },
  {
    value: 'win98',
    label: 'Windows 98',
    description: 'Gray, beveled and teal.',
    light: true,
    status: { bad: '#A00000', warn: '#633C00', good: '#004A00' },
    picture: {
      page: '#008080',
      box: { borderRadius: 0, boxShadow: 'inset -1px -1px #0a0a0a, inset 1px 1px #fff, inset -2px -2px #808080' },
      chosen: '#000080',
      title: 'linear-gradient(90deg, #000080, #1084d0)',
    },
    colors: {
      text: '#000000',
      void: '#C0C0C0',
      well: '#FFFFFF',
      panel: '#C0C0C0',
      card: '#C0C0C0',
      page: '#C0C0C0',
      inset: '#CCCCCC',
      lift: '#DFDFDF',
      raised: '#C0C0C0',
      'raised-hover': '#D0D0D0',
      selected: '#DFDFDF',
      track: '#808080',
      outline: '#808080',
      edge: '#606060',
      'line-dim': '#A0A0A0',
      line: '#000000',
      dim: '#4A4A4A',
      faint: '#3C3C3C',
      muted: '#303030',
      soft: '#1A1A1A',
      bright: '#000000',
      'accent-deepest': '#000050',
      'accent-deep': '#000060',
      'button-hover': '#1010A0',
      button: '#000080',
      primary: '#000080',
      'accent-strong': '#000080',
      accent: '#000080',
      link: '#0000C0',
      sky: '#000080',
      pale: '#000080',
      ice: '#000060',
    },
  },
  {
    value: 'solarized',
    label: 'Solarized Light',
    description: 'Cream paper and soft ink.',
    light: true,
    status: { bad: '#B82422', warn: '#755600', good: '#4F5C00' },
    tint: '#5C4B1F',
    colors: {
      text: '#073642',
      void: '#FDF6E3',
      well: '#FFFBF0',
      panel: '#FDF6E3',
      card: '#EEE8D5',
      page: '#FDF6E3',
      inset: '#EEE8D5',
      lift: '#E6DFCA',
      raised: '#E0D9C4',
      'raised-hover': '#D6CEB8',
      selected: '#FFFBF0',
      track: '#B9B5A3',
      outline: '#CFC8B4',
      edge: '#B5AE9A',
      'line-dim': '#CFC8B4',
      line: '#586E75',
      dim: '#5F757D',
      faint: '#4A6068',
      muted: '#47606A',
      soft: '#3F5A63',
      bright: '#0B3C49',
      'accent-deepest': '#164F75',
      'accent-deep': '#185C8E',
      'button-hover': '#185C8E',
      button: '#1C6CA6',
      primary: '#1C6CA6',
      'accent-strong': '#1C6CA6',
      accent: '#1C6CA6',
      link: '#1A6296',
      sky: '#1A6296',
      pale: '#1A5C89',
      ice: '#164F75',
    },
  },
]

/** The theme for a value of ui_config.theme, or the first for one this version does not know. */
export const themeOf = (value) => THEMES.find((theme) => theme.value === value) || THEMES[0]

const channels = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)).join(' ')

/** A theme's colours as CSS variables, for the page or for one element to have them as its own. */
export const themeVariables = (theme) => ({
  ...Object.fromEntries(Object.entries(theme.colors).map(([name, hex]) => [`--fs-${name}`, channels(hex)])),
  '--fs-bad': theme.status?.bad ?? 'initial',
  '--fs-warn': theme.status?.warn ?? 'initial',
  '--fs-good': theme.status?.good ?? 'initial',
  // What hairlines and see-through boxes are a tint of, where that is not the color of text.
  '--fs-tint': theme.tint ? channels(theme.tint) : 'initial',
  // The number on a clip in the editor, whose own color is the same in every theme.
  '--fs-on-data': theme.light ? '#001A33' : 'initial',
  // Words drawn in the color of lines, which is too weak for them on light.
  '--fs-quiet': theme.light ? channels(theme.colors.faint) : 'initial',
  '--fs-ink': theme.light ? 'rgb(var(--fs-text))' : 'initial',
  '--fs-shade': theme.light ? 'rgb(var(--fs-text) / 0.07)' : 'initial',
  '--fs-scheme': theme.light ? 'light' : 'dark',
  // See-through text is harder to read on light: it is never fainter than this there.
  '--fs-least': theme.light ? '0.74' : '0',
})

// What is drawn over a picture or a video, or around one.
const MEDIA = '.on-media, .mm .left, .media-skin, .dc, .ed .e-stage'

/** For a light theme, the rule that keeps everything on a picture in a dark theme's colours. */
export const mediaStyle = (theme) =>
  theme.light
    ? `${MEDIA}{color:#fff;${Object.entries(themeVariables(themeOf('slate')))
        .map(([name, value]) => `${name}:${value}`)
        .join(';')}}`
    : ''
