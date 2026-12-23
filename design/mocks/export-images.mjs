// Saves every screen as a PNG: node export-images.mjs <fireshare-designs.html> <output folder> [part/parts]
// Give parts (1/4, 2/4, …) to share the work between several runs at once.
// Drives its own headless copy of Edge (or the browser in BROWSER) with a throwaway profile.
import { spawn } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { pathToFileURL } from 'node:url'

const [page, out] = process.argv.slice(2, 4).map((p) => path.resolve(p))
const [part, parts] = (process.argv[4] || '1/1').split('/').map(Number)
const exe = process.env.BROWSER || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
const SIZES = { desktop: [1440, 900, 2], narrow: [1100, 800, 2], phone: [375, 812, 3] }
const FOLDER = { desktop: 'desktop', narrow: 'desktop-1100', phone: 'phone' }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const slug = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')

const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'mocks-'))
const browser = spawn(exe, ['--headless=new', '--remote-debugging-port=0', '--user-data-dir=' + profile, '--no-first-run', '--hide-scrollbars', '--disable-gpu', '--disable-extensions', '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows', 'about:blank'], { stdio: 'ignore' })
let port
for (let i = 0; i < 100 && !port; i++) {
  await sleep(100)
  try { port = fs.readFileSync(path.join(profile, 'DevToolsActivePort'), 'utf8').split('\n')[0] } catch {}
}
const tab = (await (await fetch('http://127.0.0.1:' + port + '/json')).json()).find((t) => t.type === 'page')
const ws = new WebSocket(tab.webSocketDebuggerUrl)
await new Promise((r) => (ws.onopen = r))
let id = 0
const waiting = new Map()
ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id) { waiting.get(m.id)(m); waiting.delete(m.id) } }
const send = (method, params = {}) => new Promise((ok, no) => { waiting.set(++id, (m) => (m.error ? no(new Error(m.error.message)) : ok(m.result))); ws.send(JSON.stringify({ id, method, params })); setTimeout(() => no(new Error(method + ' took too long')), 8000) })
const run = async (expression) => (await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })).result.value

try {
  await send('Page.enable')
  await send('Page.navigate', { url: pathToFileURL(page).href })
  for (let i = 0; i < 100 && !(await run('!!window.mocks')); i++) await sleep(100)
  const screens = await run('window.mocks')
  const all = screens.flatMap((s) => s.sizes.flatMap((size) => s.states.map(([state, label]) => [s, size, state, label])))
  const only = process.env.SET
  const mine = all.filter(([s]) => !only || s.set.startsWith(only)).filter((_, i) => i % parts === part - 1)
  const shoot = async ([s, size, state, label]) => {
    const [width, h, deviceScaleFactor] = SIZES[size]
    await send('Emulation.setDeviceMetricsOverride', { width, height: s.height?.[size] || h, deviceScaleFactor, mobile: false })
    await run('location.hash=' + JSON.stringify('#' + [s.id, state, size, 'bare'].join('--')))
    await sleep(250)
    for (let i = 0; i < 40 && !(await run("!!document.querySelector('iframe')?.contentDocument?.getElementById('root')?.children.length")); i++) await sleep(50)
    await sleep(450)
    const dir = path.join(out, slug(s.set), FOLDER[size])
    fs.mkdirSync(dir, { recursive: true })
    const { data } = await send('Page.captureScreenshot', { format: 'png' })
    fs.writeFileSync(path.join(dir, slug(s.title) + '--' + slug(label) + '.png'), Buffer.from(data, 'base64'))
  }
  let n = 0
  for (const one of mine) {
    for (let t = 1; ; t++) {
      try { await shoot(one); n++; break } catch (e) { console.log(one[0].id, one[1], one[2], e.message); if (t === 3) throw e }
    }
  }
  console.log(n + ' images saved')
} finally {
  await send('Browser.close').catch(() => {})
  await sleep(500)
  try { fs.rmSync(profile, { recursive: true, force: true }) } catch {}
}
process.exit(0)
