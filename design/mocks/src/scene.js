// Original drawn "footage" for the mocks: two made-up games, so nothing here is anyone's artwork.
// scene(game, n) is an SVG data URI; n moves the camera and the action, like a frame number.
const rng = (seed) => {
  let s = (seed * 2654435761) >>> 0 || 1
  return () => ((s = (s ^ (s << 13)) >>> 0), (s = (s ^ (s >>> 17)) >>> 0), (s = (s ^ (s << 5)) >>> 0), s / 4294967296)
}
const ridge = (seed, base, amp, step, pan) => {
  const r = rng(seed)
  const hs = Array.from({ length: Math.ceil(2600 / step) }, () => r())
  let d = `M-40 720`
  for (let i = 0; i < hs.length; i++) d += ` L${(i * step - pan - 200).toFixed(0)} ${(base - hs[i] * amp - (i % 3 === 0 ? amp * 0.35 : 0)).toFixed(0)}`
  return `${d} L2600 720Z`
}
const cache = new Map()

const SKIES = [
  ['#1B1236', '#6A2350', '#D9553B', '#FFB15A', '#8A3247', '#4E1F38', '#241222', '#3A1A26'],
  ['#050B1F', '#12305A', '#2B6A86', '#8FD0C4', '#1F4A66', '#14304A', '#0A1A2C', '#12283A'],
  ['#2A2F5A', '#7A6C9E', '#E8A08A', '#FFE0B0', '#8E7AA0', '#54486E', '#2C2742', '#3D3450'],
]

function emberfall(n) {
  // The hundreds of n pick the time of day, so different videos don't look alike.
  const [k0, k1, k2, k3, far, near, tower, ground] = SKIES[Math.floor(n / 100) % 3]
  const r = rng(n * 7 + 3)
  const pan = (n * 41) % 420
  const sunX = 860 - ((n * 23) % 260)
  const towers = [180, 520, 1010, 1240].map((x, i) => {
    const h = 150 + ((i * 67) % 120)
    const px = x - pan * 0.55
    return `<path d="M${px} 520v-${h}l14-26 8 18 10-30 12 26 14-14v${h + 26}z" fill="${tower}"/><rect x="${px + 24}" y="${520 - h + 40}" width="6" height="12" fill="#FFB35C" opacity=".85"/><rect x="${px + 36}" y="${520 - h + 74}" width="5" height="10" fill="#FF8A3C" opacity=".7"/>`
  })
  const sparks = Array.from({ length: 46 }, () => `<circle cx="${(r() * 1280).toFixed(0)}" cy="${(r() * 620).toFixed(0)}" r="${(0.8 + r() * 2.4).toFixed(1)}" fill="${r() > 0.5 ? '#FFC36B' : '#FF7A3C'}" opacity="${(0.35 + r() * 0.6).toFixed(2)}"/>`)
  const fighter = (x, y, s, c) =>
    `<g transform="translate(${x} ${y}) scale(${s})" fill="${c}"><circle cx="0" cy="-62" r="9"/><path d="M-13-52h26l5 30-8 4 2 20 8 40h-13l-7-36-8 36h-13l7-42 1-18-9-6z"/><path d="M8-44l40-8 2 5-14 4-2 8-24 4z"/></g>`
  const ex = 700 + ((n * 37) % 190) - 60
  const flash = n % 3 === 1 ? `<g transform="translate(${ex + 60} 446)"><circle r="54" fill="url(#fl)"/><path d="M0-22 5-5 24 0 5 5 0 22-5 5-24 0-5-5z" fill="#FFF3D0"/></g>` : ''
  return `<defs><linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${k0}"/><stop offset=".38" stop-color="${k1}"/><stop offset=".66" stop-color="${k2}"/><stop offset=".85" stop-color="${k3}"/></linearGradient><radialGradient id="u"><stop offset="0" stop-color="#FFF0C2"/><stop offset=".25" stop-color="#FFC26B" stop-opacity=".9"/><stop offset="1" stop-color="#FF7A3C" stop-opacity="0"/></radialGradient><radialGradient id="fl"><stop offset="0" stop-color="#FFE9B0"/><stop offset="1" stop-color="#FF8A3C" stop-opacity="0"/></radialGradient><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${ground}"/><stop offset="1" stop-color="#0E0812"/></linearGradient></defs>
<rect width="1280" height="720" fill="url(#s)"/><circle cx="${sunX}" cy="380" r="260" fill="url(#u)"/><circle cx="${sunX}" cy="380" r="46" fill="#FFF3D3"/>
<path d="${ridge(5, 430, 150, 74, pan * 0.25)}" fill="${far}" opacity=".75"/><path d="${ridge(9, 480, 130, 58, pan * 0.4)}" fill="${near}"/>${towers.join('')}
<path d="M-40 540 Q320 486 640 512 T1320 500 V720H-40Z" fill="url(#g)"/><path d="M${430 - pan * 0.3} 720 L${600 - pan * 0.2} 512 L${640 - pan * 0.2} 512 L${860 - pan * 0.3} 720Z" fill="#6E2E2C" opacity=".55"/>
${fighter(ex, 540, 1.15, '#0F0911')}${fighter(ex + 250, 528, 0.8, '#1D0F1A')}${flash}
<path d="M820 720 900 604l38-14 214-66 12 10-96 46 60 34 40 106z" fill="#0B0710"/><path d="M928 592l226-68 8 7-222 74z" fill="#3B2030"/>${sparks.join('')}
<g fill="none" stroke="#fff" stroke-width="2.4" opacity=".9"><path d="M640 344v12M640 372v12M620 364h12M648 364h12"/></g>
<g font-family="Inter,Arial,sans-serif" font-weight="700" fill="#fff" transform="translate(150 -596)"><rect x="40" y="646" width="230" height="9" rx="4" fill="#ffffff33"/><rect x="40" y="646" width="${70 + ((n * 29) % 150)}" height="9" rx="4" fill="#fff"/><rect x="40" y="662" width="230" height="5" rx="2" fill="#ffffff22"/><rect x="40" y="662" width="${40 + ((n * 17) % 120)}" height="5" rx="2" fill="#66B2FF"/></g>
<g transform="translate(36 36)"><rect width="136" height="136" rx="12" fill="#120A18" opacity=".62"/><circle cx="68" cy="68" r="46" fill="none" stroke="#FFB35C" stroke-width="2" opacity=".8"/><path d="M68 58l8 20-8-5-8 5z" fill="#fff"/><circle cx="${42 + (n % 4) * 14}" cy="50" r="3.5" fill="#FF6A5C"/></g>`
}

function drift(n) {
  const r = rng(n * 11 + 5)
  const lean = ((n * 19) % 60) - 30
  const blocks = Array.from({ length: 26 }, (_, i) => {
    const h = 90 + r() * 230
    const x = i * 56 - ((n * 13) % 56) - 20
    const lit = Array.from({ length: 7 }, () => `<rect x="${(x + 6 + r() * 34).toFixed(0)}" y="${(400 - h + 10 + r() * (h - 30)).toFixed(0)}" width="5" height="4" fill="${r() > 0.5 ? '#7CF6FF' : '#FF7BD8'}" opacity=".7"/>`).join('')
    return `<rect x="${x.toFixed(0)}" y="${(400 - h).toFixed(0)}" width="50" height="${h.toFixed(0)}" fill="#0E1540"/>${lit}`
  })
  const lines = Array.from({ length: 9 }, (_, i) => {
    const t = ((i + (n % 5) / 5) / 9) ** 2.2
    return `<rect x="${640 - 3 - 16 * t + lean * t}" y="${402 + 318 * t}" width="${6 + 32 * t}" height="${3 + 30 * t}" fill="#E9FBFF" opacity=".85"/>`
  })
  const car = 560 + lean * 3
  return `<defs><linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#080A2B"/><stop offset=".6" stop-color="#3B1A78"/><stop offset="1" stop-color="#E0489A"/></linearGradient><linearGradient id="r" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2A1B5C"/><stop offset="1" stop-color="#0A0D24"/></linearGradient><linearGradient id="c" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#36D7E8"/><stop offset="1" stop-color="#125A86"/></linearGradient><radialGradient id="k"><stop offset="0" stop-color="#FF5C7A"/><stop offset="1" stop-color="#FF5C7A" stop-opacity="0"/></radialGradient></defs>
<rect width="1280" height="420" fill="url(#s)"/><circle cx="${640 + lean * 2}" cy="350" r="112" fill="#FFD08A" opacity=".9"/><g fill="#6B2A86" opacity=".55"><rect x="500" y="352" width="290" height="7"/><rect x="500" y="374" width="290" height="10"/></g>${blocks.join('')}
<rect y="400" width="1280" height="320" fill="#0B0F2E"/><path d="M610 400h60L1240 720H40Z" fill="url(#r)"/><path d="M610 400 40 720h26L616 400zM670 400l570 320h-26L664 400z" fill="#36D7E8"/>${lines.join('')}
<g transform="translate(${car} 520) rotate(${lean / 6})"><ellipse cx="90" cy="128" rx="150" ry="16" fill="#000" opacity=".55"/><path d="M-32 92q4-38 34-44l26-44q8-10 22-10h86q14 0 22 10l26 44q30 6 34 44l-6 28H-26z" fill="url(#c)"/><path d="M20 44l18-32q4-6 12-6h86q8 0 12 6l18 32z" fill="#0B1236"/><rect x="-22" y="62" width="50" height="11" rx="5" fill="#FF5C7A"/><rect x="158" y="62" width="50" height="11" rx="5" fill="#FF5C7A"/><circle cx="4" cy="68" r="46" fill="url(#k)"/><circle cx="184" cy="68" r="46" fill="url(#k)"/><rect x="-22" y="104" width="38" height="28" rx="6" fill="#050818"/><rect x="172" y="104" width="38" height="28" rx="6" fill="#050818"/><rect x="66" y="82" width="56" height="16" rx="3" fill="#E9FBFF" opacity=".85"/></g>
<g font-family="Inter,Arial,sans-serif" font-weight="800" fill="#fff"><text x="1226" y="92" font-size="62" text-anchor="end">${148 + ((n * 13) % 90)}</text><text x="1226" y="118" font-size="16" text-anchor="end" opacity=".65">KM/H</text><text x="44" y="72" font-size="34">${1 + (n % 3)}<tspan font-size="18" opacity=".6" dx="4">/ 8</tspan></text></g>`
}

export function scene(game, n = 0) {
  const key = `${game}-${n}`
  if (!cache.has(key)) {
    const body = game === 'drift' ? drift(n) : emberfall(n)
    cache.set(key, `data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720" preserveAspectRatio="xMidYMid slice" width="1280" height="720">${body}</svg>`)}`)
  }
  return cache.get(key)
}

const icon = (body) => `data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">${body}</svg>`)}`
export const GAMES = {
  ember: { name: 'Emberfall', icon_url: icon('<defs><linearGradient id="a" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#6A2350"/><stop offset="1" stop-color="#FF8A3C"/></linearGradient></defs><rect width="64" height="64" fill="url(#a)"/><path d="M33 9c3 11 15 15 15 29a16 16 0 0 1-32 0c0-8 5-11 7-18 3 3 4 6 4 9 5-5 7-12 6-20z" fill="#FFF0C2"/><path d="M32 34c1 5 7 7 7 13a7 7 0 0 1-14 0c0-5 5-7 7-13z" fill="#E0512F"/>') },
  drift: { name: 'Drift Protocol', icon_url: icon('<defs><linearGradient id="a" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#14104A"/><stop offset="1" stop-color="#E0489A"/></linearGradient></defs><rect width="64" height="64" fill="url(#a)"/><path d="M10 46 30 16h12L26 40h10l-4 8z" fill="#36D7E8"/><path d="M34 48 54 18h-9L30 40z" fill="#fff"/>') },
}

/** A made-up waveform: louder where the action is. */
export const wave = (seed, count) => {
  const r = rng(seed)
  return Array.from({ length: count }, (_, i) => {
    const x = i / count
    const swell = 0.35 + 0.3 * Math.sin(x * 9 + seed) ** 2 + 0.35 * Math.exp(-(((x - 0.62) * 7) ** 2))
    return Math.min(1, swell * (0.45 + r() * 0.65))
  })
}
