// Also writes dist/fireshare-designs.html, one file that opens on its own with no server or internet.
// Turns `vite build`'s output into dist/index.html plus mocks.js, for sharing the mocks as a page.
import fs from 'node:fs'
const dir = new URL('./dist/', import.meta.url)
const css = fs.readFileSync(new URL('mocks.css', dir), 'utf8')
fs.writeFileSync(
  new URL('index.html', dir),
  `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Fireshare design mocks</title>
<meta name="claude:search" content="Interactive design mocks for new Fireshare features: clipping live streams and past streams, and new video editor tools (save as new, speed, frame, text, montage). Pick a screen, a state and a size on a dark page and see it at real width.">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>${css}</style>
</head>
<body>
<div id="root"></div>
<script type="module" src="mocks.js"></script>
</body>
</html>
`,
)

const js = fs.readFileSync(new URL('mocks.js', dir), 'utf8').replace(/<\/script/gi, '<\\/script').replace(/<!--/g, '<\\!--')
const page = fs.readFileSync(new URL('index.html', dir), 'utf8')
fs.writeFileSync(new URL('fireshare-designs.html', dir), page.replace('<script type="module" src="mocks.js"></script>', () => '<script type="module">' + js + '</script>'))
