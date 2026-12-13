/*
 * The wizard's timing and his smoke: one 8-second loop of puffing, drawing hard
 * on the pipe, blowing a cloud and three rings, and swinging his legs; plus the
 * ember and a few pixel helpers. The art draws him for a pose and says where his
 * pipe and mouth are.
 */

export const FRAME_MS = 100
export const LOOP_MS = 8000

const BLINKS = [900, 7000]
const INHALE = [2600, 3400]
const HALFWAY = [
  [3400, 3500],
  [5500, 5600],
]
const LOWERED = [3500, 5500]
const MOUTH_OPEN = [3600, 5100]
const EXHALE = [3600, 3850]
const RINGS_AT = [3950, 4450, 4950]
// Each ring takes its own line up and to the left, so they don't stack.
const RING_PATHS = [
  [-18, -10],
  [-15, -14],
  [-20, -7],
]
// How far each foot is lifted, step by step; the right leg runs half a cycle behind.
const LEG_SWING = [0, 0, 1, 2, 2, 1, 0, 0]
const LEG_STEP_MS = 200

const within = (t, [a, b]) => t >= a && t < b

/** Snaps `t` to the frame it falls in and wraps it into the loop. */
export function frameTime(t) {
  return (((Math.floor(t / FRAME_MS) * FRAME_MS) % LOOP_MS) + LOOP_MS) % LOOP_MS
}

/** Where he is in the loop at `t` (already snapped with frameTime). */
export function poseAt(t) {
  const inhaling = within(t, INHALE)
  const step = Math.floor(t / LEG_STEP_MS)
  return {
    t,
    inhaling,
    pipe: within(t, LOWERED) ? 'lowered' : HALFWAY.some((span) => within(t, span)) ? 'halfway' : 'lips',
    eyesShut: inhaling || BLINKS.some((b) => t >= b && t < b + 150),
    mouthOpen: within(t, MOUTH_OPEN),
    legs: [LEG_SWING[step % LEG_SWING.length], LEG_SWING[(step + 4) % LEG_SWING.length]],
  }
}

/** A small seeded hash, so anything random looks the same every loop. */
export function noise(n) {
  const x = Math.sin(n * 127.1 + 311.7) * 43758.5453
  return x - Math.floor(x)
}

export function hexToRgb(hex) {
  return [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)]
}

/** Blends one pixel over what is already in an RGBA buffer `w` pixels wide. */
export function blend(out, w, h, x, y, rgb, alpha = 1) {
  if (x < 0 || x >= w || y < 0 || y >= h || alpha <= 0) return
  const i = (y * w + x) * 4
  const under = out[i + 3] / 255
  const a = Math.min(1, alpha)
  const total = a + under * (1 - a)
  for (let c = 0; c < 3; c++) {
    out[i + c] = total ? (rgb[c] * a + out[i + c] * under * (1 - a)) / total : 0
  }
  out[i + 3] = total * 255
}

const EMBER = { dim: [200, 64, 30], lit: [255, 122, 46], hot: [255, 214, 122] }

/** The glowing top of the bowl, `width` pixels wide; bright while he draws on it. */
export function drawEmber(plot, [x, y], t, hot, width = 2) {
  const flicker = noise(Math.floor(t / 200))
  for (let i = 0; i < width; i++) {
    if (hot) {
      plot(x + i, y, EMBER.hot)
      plot(x + i, y - 1, EMBER.lit, i === 0 ? 0.6 : 0.35)
    } else {
      const bright = noise(i * 7.3 + flicker) > 0.6
      plot(x + i, y, bright ? EMBER.hot : (flicker + i * 0.4) % 1 > 0.5 ? EMBER.lit : EMBER.dim)
    }
  }
}

const SMOKE = [232, 237, 245]

/*
 * The smoke. `emberAt(t)` says where the bowl's glowing top was at any time in
 * the loop, and `mouth` where his lips are.
 */
export function drawSmoke(plot, t, { emberAt, mouth }) {
  drawWisps(plot, t, emberAt)
  drawExhale(plot, t, mouth)
  drawRings(plot, t, mouth)
}

// A ribbon of smoke curls up off the bowl, from wherever the bowl was when each
// bit left it. The bowl goes quiet from the time he draws on the pipe until it is
// back at his lips, so the rings have the air to themselves.
function drawWisps(plot, t, emberAt) {
  const every = 100
  const life = 2400
  for (let n = 0; n < LOOP_MS / every; n++) {
    const born = n * every
    if (within(born, [INHALE[0], LOWERED[1]])) continue
    const age = (t - born + LOOP_MS) % LOOP_MS
    if (age >= life) continue
    const p = age / life
    // Break the ribbon up as it rises.
    if (noise(n + 0.37) < p * 0.55) continue
    const [ex, ey] = emberAt(born)
    const rise = Math.floor(age / 120)
    const sway = Math.round(Math.min(1.5, rise / 5) * Math.sin(rise * 0.55 - t / 320))
    const drift = -Math.floor(rise / 6)
    plot(ex + sway + drift, ey - 1 - rise, SMOKE, 0.8 * (1 - p))
  }
}

// The breath he blows out: a short burst that billows up and to the left, ahead
// of the rings, and thins out.
function drawExhale(plot, t, [mx, my]) {
  const life = 1100
  for (let born = EXHALE[0], n = 0; born < EXHALE[1]; born += 25, n++) {
    const age = t - born
    if (age < 0 || age >= life) continue
    const p = age / life
    const ease = 1 - Math.pow(1 - p, 3)
    const spread = (noise(n + 0.21) - 0.5) * 6
    const reach = 10 + 6 * noise(n)
    const x = Math.round(mx - ease * reach + spread * 0.4 * ease)
    const y = Math.round(my - ease * (reach * 0.6) + spread * ease)
    const alpha = 0.6 * (1 - p)
    plot(x, y, SMOKE, alpha)
    if (p > 0.3) plot(x - 1, y, SMOKE, alpha * 0.5)
  }
}

// The rings grow as they drift: three, four, then five pixels across.
const RINGS = [
  ['.c.', 'c.c', '.c.'],
  ['.cc.', 'c..c', 'c..c', '.cc.'],
  ['.ccc.', 'c...c', 'c...c', 'c...c', '.ccc.'],
]

function drawRings(plot, t, [mx, my]) {
  const life = 1700
  RINGS_AT.forEach((born, i) => {
    const age = t - born
    if (age < 0 || age >= life) return
    const p = age / life
    const ease = 1 - (1 - p) * (1 - p)
    const shape = RINGS[p < 0.1 ? 0 : p < 0.4 ? 1 : 2]
    const [dx, dy] = RING_PATHS[i]
    const cx = Math.round(mx + ease * dx)
    const cy = Math.round(my + ease * dy - p * 2)
    const left = cx - Math.floor(shape[0].length / 2)
    const top = cy - Math.floor(shape.length / 2)
    const alpha = 0.95 * Math.pow(1 - p, 0.7)
    shape.forEach((row, r) => {
      for (let c = 0; c < row.length; c++) if (row[c] === 'c') plot(left + c, top + r, SMOKE, alpha)
    })
  })
}
