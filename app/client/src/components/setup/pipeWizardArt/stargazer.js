import Sketch from './sketch'
import { drawEmber, drawSmoke, frameTime, poseAt } from './timeline'

/*
 * The stargazer: a chubby, big-headed wizard in cartoon flats. Round spectacles,
 * a floppy hat bent over with a star dangling from its tip, striped stockings
 * and a short bent pipe he cups by the bowl. The stars on his robe twinkle, the
 * hat's star sways, and his spectacles catch the light now and then.
 */

const W = 52
const H = 45
const INK = '#0a0f26'

const flat = (ramp, extra = {}) => ({ ramp, outline: INK, dither: 0, edge: 1, ...extra })
const MATERIALS = {
  robe: flat(['#0f2a66', '#1d4aa8', '#2f6fd6', '#5a96f0']),
  hat: flat(['#0f2a66', '#1d4aa8', '#2f6fd6', '#5a96f0']),
  brim: flat(['#0b1d4a', '#132e6e', '#1d4aa8']),
  hem: flat(['#0b1d4a', '#132e6e']),
  skin: flat(['#c98462', '#f2bf98', '#ffe0c2']),
  nose: flat(['#c4625a', '#ef9a86', '#ffc0ae']),
  beard: flat(['#9aa3b8', '#dde2ec', '#ffffff']),
  gold: flat(['#c98d22', '#f0b93a', '#ffe48a']),
  wood: flat(['#4a2a14', '#7a4824', '#a8693a']),
  rim: flat(['#2a170a']),
  red: flat(['#9c2a24', '#d8443a']),
  white: flat(['#c9cfdd', '#ffffff']),
  boot: flat(['#2b1d40', '#4a3470', '#6e55a0']),
}

const EYE = [16, 18, 40]
const LID = [150, 90, 70]
const MOUTH = [59, 20, 38]
const GLINT = [255, 255, 255]
const RIM = [58, 38, 26]
const GLASS = [226, 240, 255]

const PIPE = { lips: [0, 0], halfway: [0, 2], lowered: [-1, 4] }
const EMBER_AT = [18, 19]
const ROBE_STARS = [
  [24, 32],
  [41, 30],
  [39, 34],
  [26, 35],
  [42, 34],
]

const inEllipse = (x, y, cx, cy, rx, ry) => ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1
const inCircle = (x, y, cx, cy, r) => (x - cx) ** 2 + (y - cy) ** 2 <= r * r
const shift = (points, dx, dy) => points.map(([x, y]) => [x + dx, y + dy])

const sk = new Sketch(W, H, MATERIALS)

function drawLeg(x, lift, side) {
  const len = 4 - (lift ? 1 : 0)
  sk.rect(x, 35, 3, len + 1, (px, py) => (py % 2 ? 'red' : 'white'), { group: `leg${side}`, light: [1, 0] })
  const yb = 36 + len
  const x0 = x + (lift === 2 ? -1 : 0)
  sk.ellipse(x0 + 0.6, yb + 1.2, 2.9, 1.7, 'boot', { group: `boot${side}`, light: [0.8, 0.8] })
}

// The lens rim around a 2x2 window; the eye looks out of its lower left.
function spectacle(x, y, b, pose, glinting) {
  for (const [dx, dy] of [
    [1, 0],
    [2, 0],
    [0, 1],
    [3, 1],
    [0, 2],
    [3, 2],
    [1, 3],
    [2, 3],
  ]) {
    sk.dot(x + dx, y + dy + b, RIM)
  }
  for (const [dx, dy] of [
    [1, 1],
    [2, 1],
    [1, 2],
    [2, 2],
  ]) {
    sk.dot(x + dx, y + dy + b, GLASS)
  }
  if (pose.eyesShut) {
    sk.dot(x + 1, y + 2 + b, LID)
    sk.dot(x + 2, y + 2 + b, LID)
  } else {
    sk.dot(x + 1, y + 2 + b, EYE)
    sk.dot(x + 1, y + 1 + b, EYE)
  }
  if (glinting) sk.dot(x + 2, y + b, GLINT)
}

function render(time, out) {
  const pose = poseAt(frameTime(time))
  const { t } = pose
  const b = pose.inhaling ? -1 : 0
  const [px, pyPose] = PIPE[pose.pipe]
  const py = pyPose + b
  sk.begin(out)

  drawLeg(28, pose.legs[0], 0)
  drawLeg(35, pose.legs[1], 1)
  sk.rect(25, 35, 17, 2, 'hem', { group: 'hem' })

  // Round little body and the arm resting on it
  sk.poly(
    [
      [27, 26.5 + b],
      [39, 26.5 + b],
      [42, 30],
      [43.5, 35.5],
      [22.5, 35.5],
      [24, 30],
    ],
    'robe',
    { group: 'robe' },
  )
  sk.ellipse(33, 34, 10.6, 2.2, 'robe', { group: 'robe', light: [0.9, 0.2] })
  sk.poly(
    [
      [38, 28 + b],
      [41.5, 28.5 + b],
      [43, 32],
      [42, 34],
      [38.5, 34],
    ],
    'robe',
    { group: 'restArm' },
  )
  sk.ellipse(38.4, 33.3, 1.9, 1.5, 'skin', { light: [0.6, 0.6] })

  // Head
  sk.ellipse(38.6, 21 + b, 2.8, 3.6, 'beard', { light: [0.5, 0.6] })
  sk.ellipse(32, 20.5 + b, 7.2, 5.6, 'skin', { light: [0.7, 0.4] })
  sk.fill(
    [22, 21 + b, 42, 36 + b],
    (x, y) =>
      inCircle(x, y, 27, 26.2 + b, 3.6) ||
      inCircle(x, y, 32, 27.5 + b, 4.4) ||
      inCircle(x, y, 37, 26.2 + b, 3.6) ||
      inCircle(x, y, 29.2, 30.4 + b, 3.2) ||
      inCircle(x, y, 34.6, 30.4 + b, 3.2) ||
      inCircle(x, y, 32, 32.8 + b, 2.4),
    'beard',
    { group: 'beard', light: [0.7, 0.4] },
  )
  sk.fill(
    [25, 21 + b, 38, 27 + b],
    (x, y) => inEllipse(x, y, 29.4, 24.3 + b, 2.9, 1.6) || inEllipse(x, y, 34.3, 24.3 + b, 2.9, 1.6),
    'beard',
    { group: 'stache', light: [0.4, 0.9], bias: 0.15 },
  )
  sk.ellipse(26.4, 22.2 + b, 2.1, 1.8, 'nose', { light: [0.6, 0.6] })

  // Hat: brim, then the floppy crown bent over to the right
  sk.ellipse(32, 16.2 + b, 10.5, 2.1, (x, y) => (y >= 16.4 + b ? 'brim' : 'hat'), { group: 'brim', light: [0.9, 0.3] })
  sk.tube(
    [
      [32.5, 16 + b, 7.2],
      [33.3, 11 + b, 5.2],
      [34.6, 6.8 + b, 3.6],
      [37, 3.6 + b, 2.6],
      [40.4, 2.6 + b, 1.9],
      [43.2, 4.2 + b, 1.4],
      [44.8, 7 + b, 1.1],
    ],
    'hat',
    { group: 'hat', clip: (x, y) => y < 16.6 + b, light: [1, 0.2] },
  )
  sk.tube(
    [
      [26, 14.4 + b, 0.9],
      [39, 14.4 + b, 0.9],
    ],
    'gold',
    { group: 'band', clip: (x, y) => x > 25.4 && x < 39.8, light: [1, 0] },
  )
  // The dangling star sways on its thread.
  const sway = Math.round(Math.sin(t / 520) * 0.8)
  sk.ellipse(45 + sway, 9.6 + b, 1.2, 1.2, 'gold', { group: 'tipStar', bias: 0.2 })

  // Brows above the spectacles
  sk.ellipse(28.8, 17.6 + b, 2.2, 0.9, 'beard', { group: 'brows', bias: 0.2 })
  sk.ellipse(34.6, 17.6 + b, 2.2, 0.9, 'beard', { group: 'brows', bias: 0.2 })

  // Pipe hand: sleeve, cuff, stem, bowl, and the fist cupping the bowl
  const lap = { clip: (x, y) => y < 35.6 }
  sk.poly(
    shift(
      [
        [17.2, 25.8],
        [21.6, 25.6],
        [23.8, 28],
        [24.8, 33.5],
        [21.5, 34.3],
        [18.5, 32.5],
        [17, 28.5],
      ],
      px,
      py,
    ),
    'robe',
    { group: 'pipeArm', light: [0.9, 0.3], ...lap },
  )
  sk.poly(
    shift(
      [
        [17, 25.2],
        [21.6, 25.2],
        [21.8, 26.6],
        [16.8, 26.6],
      ],
      px,
      py,
    ),
    'gold',
    { group: 'cuff', ...lap },
  )
  sk.tube(
    [
      [20.6 + px, 22.6 + py, 0.6],
      [24 + px, 23.8 + py, 0.6],
      [26.8 + px, 25 + py, 0.55],
    ],
    'wood',
    { group: 'pipe', tone: (x, y, u, v) => 0.9 - 0.6 * v },
  )
  sk.poly(
    shift(
      [
        [16.9, 19.6],
        [21.5, 19.6],
        [21.3, 22.6],
        [19.6, 23.9],
        [17.6, 23.1],
        [16.8, 21.4],
      ],
      px,
      py,
    ),
    'wood',
    { group: 'pipe', light: [1, 0.2] },
  )
  sk.ellipse(19.2 + px, 19.9 + py, 2.3, 0.7, 'rim', { group: 'pipe' })
  sk.ellipse(19.2 + px, 24.6 + py, 2.1, 1.6, 'skin', { group: 'fist', light: [0.6, 0.6] })

  sk.resolve()

  // Twinkling stars on the robe and hat
  ROBE_STARS.forEach(([x, y], i) => {
    const glow = Math.sin(t / 330 + i * 1.9)
    if (glow > -0.2) sk.dot(x, y, glow > 0.55 ? sk.color('gold', 2) : sk.color('gold', 0), ['robe'])
  })
  sk.dot(30, 9 + b, sk.color('gold', 2), ['hat'])
  sk.dot(36, 5 + b, sk.color('gold', 1), ['hat'])
  sk.dot(28, 12 + b, sk.color('gold', 1), ['hat'])
  sk.dot(45 + sway, 9 + b, sk.color('gold', 2), ['gold'])
  sk.line(44.8, 7.6 + b, 45 + sway, 8.4 + b, sk.color('gold', 0))


  // Face: cheek, spectacles, mouth
  sk.dot(37, 22 + b, sk.color('nose', 1), ['skin'])
  const glinting = (t >= 1500 && t < 1700) || (t >= 6200 && t < 6400)
  spectacle(27, 18, b, pose, glinting)
  spectacle(33, 18, b, pose, glinting)
  sk.dot(31, 19 + b, RIM)
  sk.dot(32, 19 + b, RIM)
  if (pose.mouthOpen) {
    sk.dot(29, 26 + b, MOUTH, ['beard'])
    sk.dot(30, 26 + b, MOUTH, ['beard'])
  }

  sk.outline(INK)

  const emberAt = (time2) => {
    const p = poseAt(time2)
    const [dx, dy] = PIPE[p.pipe]
    return [EMBER_AT[0] + dx, EMBER_AT[1] + dy + (p.inhaling ? -1 : 0)]
  }
  drawEmber(sk.plot, emberAt(t), t, pose.inhaling, 2)
  drawSmoke(sk.plot, t, { emberAt, mouth: [28, 26 + b] })
  return out
}

/*
 * Its canvas size in art pixels, the row from which he hangs over the edge he
 * sits on, how many CSS pixels wide each art pixel is drawn, and the function
 * that paints the frame `t` ms into the loop.
 */
export default {
  width: W,
  height: H,
  ledge: 36,
  scale: 3,
  render,
}
