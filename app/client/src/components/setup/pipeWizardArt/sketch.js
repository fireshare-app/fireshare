import { blend, hexToRgb } from './timeline'

/*
 * A tiny pixel renderer for the finer wizard styles. Instead of placing every
 * pixel, a style fills shapes (ellipses, polygons, tubes) with a material, and
 * the sketch shades them: lit from the upper left, stepping through the
 * material's ramp of colours, with an ordered dither between steps. Where one
 * shape sits on another it darkens the edge of the one behind, and it outlines
 * the whole figure, so the shapes read as drawn rather than stamped.
 *
 * A material is { ramp: [darkest … lightest], outline, dither: 0–1 }.
 */

const BAYER = [
  [0, 8, 2, 10],
  [12, 4, 14, 6],
  [3, 11, 1, 9],
  [15, 7, 13, 5],
].map((row) => row.map((v) => (v + 0.5) / 16))

const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v)

export default class Sketch {
  constructor(width, height, materials) {
    this.w = width
    this.h = height
    this.names = Object.keys(materials)
    this.materials = this.names.map((name) => {
      const m = materials[name]
      return {
        ramp: m.ramp.map(hexToRgb),
        outline: hexToRgb(m.outline || m.ramp[0]),
        dither: m.dither ?? 0.6,
        edge: m.edge ?? 2,
      }
    })
    const n = width * height
    this.mat = new Int16Array(n)
    this.tone = new Float32Array(n)
    this.layer = new Int16Array(n)
    this.group = new Int16Array(n)
    this.shade = new Int8Array(n)
    this.mask = new Uint8Array(n)
    this.groups = new Map()
  }

  begin(out) {
    this.out = out
    out.fill(0)
    this.mat.fill(-1)
    this.layer.fill(0)
    this.nextLayer = 1
  }

  id(name) {
    const i = this.names.indexOf(name)
    if (i < 0) throw new Error(`No material ${name}`)
    return i
  }

  groupId(name) {
    if (!this.groups.has(name)) this.groups.set(name, 1000 + this.groups.size)
    return this.groups.get(name)
  }

  /*
   * Fills every pixel whose centre passes `inside(x, y)` within the box.
   * `material` is a name or (x, y) => name. Options: light [x, y] weights for how
   * fast it darkens to the right and downward, bias to lift or sink the whole
   * shape, tone(x, y, u, v) to shade it some other way, clip(x, y) to cut it,
   * and group, so shapes in one group join without an edge.
   */
  fill([x0, y0, x1, y1], inside, material, opts = {}) {
    const { w, h, mask } = this
    x0 = Math.max(0, Math.floor(x0))
    y0 = Math.max(0, Math.floor(y0))
    x1 = Math.min(w - 1, Math.ceil(x1))
    y1 = Math.min(h - 1, Math.ceil(y1))
    if (x1 < x0 || y1 < y0) return
    const rowMin = new Int16Array(y1 - y0 + 1).fill(32767)
    const rowMax = new Int16Array(y1 - y0 + 1).fill(-1)
    const colMin = new Int16Array(x1 - x0 + 1).fill(32767)
    const colMax = new Int16Array(x1 - x0 + 1).fill(-1)
    for (let y = y0; y <= y1; y++) {
      for (let x = x0; x <= x1; x++) {
        const on = inside(x + 0.5, y + 0.5) && (!opts.clip || opts.clip(x + 0.5, y + 0.5)) ? 1 : 0
        mask[y * w + x] = on
        if (on) {
          const r = y - y0
          const c = x - x0
          if (x < rowMin[r]) rowMin[r] = x
          if (x > rowMax[r]) rowMax[r] = x
          if (y < colMin[c]) colMin[c] = y
          if (y > colMax[c]) colMax[c] = y
        }
      }
    }
    const [lx, ly] = opts.light || [0.9, 0.45]
    const bias = opts.bias || 0
    const layer = this.nextLayer++
    const group = opts.group ? this.groupId(opts.group) : layer
    for (let y = y0; y <= y1; y++) {
      for (let x = x0; x <= x1; x++) {
        const i = y * w + x
        if (!mask[i]) continue
        const r = y - y0
        const c = x - x0
        const u = rowMax[r] > rowMin[r] ? (x - rowMin[r]) / (rowMax[r] - rowMin[r]) : 0.5
        const v = colMax[c] > colMin[c] ? (y - colMin[c]) / (colMax[c] - colMin[c]) : 0.5
        const tone = opts.tone ? opts.tone(x, y, u, v) : 1.1 - lx * u - ly * v + bias
        const name = typeof material === 'function' ? material(x, y) : material
        this.mat[i] = this.id(name)
        this.tone[i] = clamp01(tone)
        this.layer[i] = layer
        this.group[i] = group
      }
    }
  }

  ellipse(cx, cy, rx, ry, material, opts) {
    this.fill(
      [cx - rx - 1, cy - ry - 1, cx + rx + 1, cy + ry + 1],
      (x, y) => ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1,
      material,
      opts,
    )
  }

  poly(points, material, opts) {
    const xs = points.map((p) => p[0])
    const ys = points.map((p) => p[1])
    this.fill([Math.min(...xs) - 1, Math.min(...ys) - 1, Math.max(...xs) + 1, Math.max(...ys) + 1], (x, y) => insidePoly(points, x, y), material, opts)
  }

  rect(x, y, width, height, material, opts) {
    this.fill([x, y, x + width, y + height], (px, py) => px >= x && px < x + width && py >= y && py < y + height, material, opts)
  }

  /** A bent, tapering tube through [x, y, radius] stations: hats, sleeves, pipe stems. */
  tube(stations, material, opts) {
    const samples = []
    for (let s = 0; s < stations.length - 1; s++) {
      const [ax, ay, ar] = stations[s]
      const [bx, by, br] = stations[s + 1]
      const steps = Math.ceil(Math.hypot(bx - ax, by - ay) * 4) + 1
      for (let k = 0; k <= steps; k++) {
        const f = k / steps
        samples.push([ax + (bx - ax) * f, ay + (by - ay) * f, ar + (br - ar) * f])
      }
    }
    const xs = samples.map((p) => p[0])
    const ys = samples.map((p) => p[1])
    const pad = Math.max(...samples.map((p) => p[2])) + 1
    this.fill(
      [Math.min(...xs) - pad, Math.min(...ys) - pad, Math.max(...xs) + pad, Math.max(...ys) + pad],
      (x, y) => samples.some(([sx, sy, sr]) => (x - sx) ** 2 + (y - sy) ** 2 <= sr * sr),
      material,
      opts,
    )
  }

  /** Turns the shaded shapes into colours, then darkens edges against shapes in front. */
  resolve() {
    const { w, h, out } = this
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const i = y * w + x
        const m = this.mat[i]
        if (m < 0) continue
        const { ramp, dither } = this.materials[m]
        const f = this.tone[i] * (ramp.length - 1)
        const step = Math.floor(f)
        const threshold = 0.5 + (BAYER[y & 3][x & 3] - 0.5) * dither
        this.shade[i] = Math.min(ramp.length - 1, f - step > threshold ? step + 1 : step)
      }
    }
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const i = y * w + x
        const m = this.mat[i]
        if (m < 0) continue
        const material = this.materials[m]
        let shade = this.shade[i]
        if (material.edge && this.behind(i, x, y)) shade = Math.max(0, shade - material.edge)
        const rgb = material.ramp[shade]
        out[i * 4] = rgb[0]
        out[i * 4 + 1] = rgb[1]
        out[i * 4 + 2] = rgb[2]
        out[i * 4 + 3] = 255
      }
    }
  }

  behind(i, x, y) {
    const { w, h } = this
    const near = [x > 0 ? i - 1 : -1, x < w - 1 ? i + 1 : -1, y > 0 ? i - w : -1, y < h - 1 ? i + w : -1]
    return near.some((j) => j >= 0 && this.mat[j] >= 0 && this.layer[j] > this.layer[i] && this.group[j] !== this.group[i])
  }

  /** The colour of step `shade` of a material's ramp; negative counts from the light end. */
  color(name, shade) {
    const { ramp } = this.materials[this.id(name)]
    return ramp[shade < 0 ? ramp.length + shade : shade]
  }

  /** Paints one pixel, only over the named materials when `on` is given. */
  dot(x, y, rgb, on) {
    x = Math.round(x)
    y = Math.round(y)
    if (x < 0 || x >= this.w || y < 0 || y >= this.h) return
    const i = y * this.w + x
    if (on) {
      const m = this.mat[i]
      if (m < 0 || !on.includes(this.names[m])) return
    } else if (this.mat[i] < 0) {
      this.mat[i] = this.materials.length
    }
    const o = this.out
    o[i * 4] = rgb[0]
    o[i * 4 + 1] = rgb[1]
    o[i * 4 + 2] = rgb[2]
    o[i * 4 + 3] = 255
  }

  line(x0, y0, x1, y1, rgb, on) {
    const steps = Math.max(Math.abs(x1 - x0), Math.abs(y1 - y0), 1)
    for (let k = 0; k <= steps; k++) this.dot(x0 + ((x1 - x0) * k) / steps, y0 + ((y1 - y0) * k) / steps, rgb, on)
  }

  /** Rings the figure with each neighbouring material's outline colour. */
  outline(fallback) {
    const { w, h, out, mat } = this
    const fall = hexToRgb(fallback)
    const marks = []
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const i = y * w + x
        if (mat[i] >= 0) continue
        const near = [x > 0 ? i - 1 : -1, x < w - 1 ? i + 1 : -1, y > 0 ? i - w : -1, y < h - 1 ? i + w : -1]
        const j = near.find((n) => n >= 0 && mat[n] >= 0)
        if (j !== undefined) marks.push([i, mat[j] < this.materials.length ? this.materials[mat[j]].outline : fall])
      }
    }
    for (const [i, rgb] of marks) {
      out[i * 4] = rgb[0]
      out[i * 4 + 1] = rgb[1]
      out[i * 4 + 2] = rgb[2]
      out[i * 4 + 3] = 255
    }
  }

  plot = (x, y, rgb, alpha) => blend(this.out, this.w, this.h, Math.round(x), Math.round(y), rgb, alpha)
}

function insidePoly(points, x, y) {
  let inside = false
  for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
    const [xi, yi] = points[i]
    const [xj, yj] = points[j]
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside
  }
  return inside
}
