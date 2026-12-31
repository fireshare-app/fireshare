// Hearth, the desktop app, as the setup wizard and Settings → Hearth describe it.
//
// The public config's `hearth` says what ENABLE_HEARTH is: 'on', 'unset' while nobody has
// decided, when both say how to turn it on, or 'off', when neither mentions it.

// GitHub sends these on to the newest release that is published, so nothing here changes with
// a new one. The names are given by tools/release.ps1 in the hearth repository.
const NEWEST = 'https://github.com/fireshare-app/hearth/releases/latest/download'
export const HEARTH_DOWNLOADS = [
  { system: 'windows', name: 'Windows', url: `${NEWEST}/Hearth-Windows-x64.exe` },
  { system: 'mac', name: 'Mac', url: `${NEWEST}/Hearth-macOS.dmg` },
  { system: 'linux', name: 'Linux', url: `${NEWEST}/Hearth-Linux-x64.tar.gz` },
]

/** The downloads, the one for the system this browser runs on first. */
export const hearthDownloads = (userAgent = navigator.userAgent) => {
  const here = /Macintosh/.test(userAgent) ? 'mac' : /Linux|X11/.test(userAgent) && !/Android/.test(userAgent) ? 'linux' : 'windows'
  return [...HEARTH_DOWNLOADS].sort((a, b) => (b.system === here) - (a.system === here))
}

/** Hearth is for computers. An iPad says it's a Mac, but no Mac has a touch screen. */
export const onPhone = ({ userAgent, maxTouchPoints } = navigator) =>
  /Android|iPhone|iPad|iPod/.test(userAgent) || (/Macintosh/.test(userAgent) && maxTouchPoints > 1)

/** What to type into Hearth to add this server. */
export const serverAddress = () => window.location.origin

/** A permanent invite's address, by its end. */
export const inviteUrl = (link) => `${window.location.origin}/join#${link}`

export const HEARTH_DOCS = 'https://github.com/fireshare-app/fireshare/blob/main/docs/Hearth.md'

/** What voice and screen sharing need open, on the container and in the router. */
export const HEARTH_PORTS = [
  { port: '7882', protocol: 'UDP', use: 'Voice and shared screens' },
  { port: '7881', protocol: 'TCP', use: 'The same, for people whose network blocks UDP' },
]

/** What turns Hearth on, for docker-compose.yml. */
export const HEARTH_COMPOSE = `    ports:
      - "7882:7882/udp"
      - "7881:7881"
    environment:
      - ENABLE_HEARTH=true`

export const HEARTH_RESTART = 'docker compose up -d'

/** Whether text is an IP address, as HEARTH_PUBLIC_IP takes it. */
export const isIpAddress = (text) => {
  const value = text.trim()
  if (/^\d{1,3}(\.\d{1,3}){3}$/.test(value)) return value.split('.').every((n) => Number(n) <= 255 && !/^0\d/.test(n))
  if (!/^[0-9a-f:.]+$/i.test(value) || !value.includes(':')) return false
  try {
    return Boolean(new URL(`http://[${value}]/`))
  } catch {
    return false
  }
}
