// Design mocks: `npm run start -- --config ../../design/mocks/vite.config.mjs` from app/client.
// The root stays app/client so the mocks use the app's own packages, components and styles.
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import fs from 'node:fs'
const appDir = fileURLToPath(new URL('../../app/client/', import.meta.url))
const here = fileURLToPath(new URL('./', import.meta.url))
const repo = fileURLToPath(new URL('../../', import.meta.url))
const require = createRequire(appDir + 'package.json')
const { defineConfig, transformWithEsbuild } = require('vite')
const react = require('@vitejs/plugin-react')
const slash = (p) => p.replace(/\\/g, '/')
const src = (p) => slash(appDir) + 'src/' + p

export default defineConfig({
  root: appDir,
  cacheDir: 'node_modules/.vite-mocks',
  publicDir: false,
  resolve: {
    alias: [
      { find: '@/lib/resolve-class-name', replacement: src('components/videojs/resolve-class-name.ts') },
      { find: /^@\/components\//, replacement: src('components/') },
      { find: /^@app\//, replacement: src('') },
    ],
    // Resolved from the root, so the mock files outside it find them too.
    dedupe: ['react', 'react-dom', 'react-router-dom', '@mui/material', '@mui/icons-material', '@emotion/react', '@emotion/cache', '@fontsource/inter'],
  },
  plugins: [
    {
      name: 'treat-js-files-as-jsx',
      async transform(code, id) {
        if (!slash(id).match(/src\/.*\.js$/) || id.includes('node_modules')) return null
        return transformWithEsbuild(code, id, { loader: 'jsx' })
      },
    },
    {
      name: 'mocks-page',
      configureServer(server) {
        server.middlewares.use(async (req, res, next) => {
          if ((req.url || '').split('?')[0] !== '/') return next()
          const html = fs.readFileSync(here + 'index.html', 'utf8').replace('./src/main.jsx', '/@fs/' + slash(here) + 'src/main.jsx')
          res.setHeader('Content-Type', 'text/html')
          res.end(await server.transformIndexHtml('/', html))
        })
      },
    },
    (react.default || react)(),
  ],
  server: { host: '127.0.0.1', port: 3100, strictPort: true, fs: { allow: [repo] } },
  optimizeDeps: {
    entries: [slash(here) + 'src/main.jsx'],
    include: ['react', 'react-dom', 'react-dom/client', 'react/jsx-dev-runtime', 'react-router-dom', '@mui/material', '@emotion/react', '@emotion/cache'],
    esbuildOptions: { loader: { '.js': 'jsx' } },
  },
  build: {
    outDir: here + 'dist',
    emptyOutDir: true,
    assetsInlineLimit: 1e9,
    cssCodeSplit: false,
    rollupOptions: { input: here + 'src/main.jsx', output: { entryFileNames: 'mocks.js', assetFileNames: 'mocks[extname]', inlineDynamicImports: true } },
  },
  define: { 'import.meta.env.VITE_VERSION': '"2.0.0"', 'import.meta.env.VITE_NAME': '"fireshare"' },
})
