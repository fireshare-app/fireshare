import { fileURLToPath } from 'node:url'
import { defineConfig, transformWithEsbuild } from 'vite'
import react from '@vitejs/plugin-react'

const src = (path) => fileURLToPath(new URL(`./src/${path}`, import.meta.url))

export default defineConfig({
  resolve: {
    // The Video.js skin source in src/components/videojs comes from the Video.js shadcn
    // registry and imports through these aliases. They are kept so an updated copy of it
    // drops in unchanged. The repo ignores lib/ folders, so its class name helper sits at
    // the top of that folder instead.
    alias: [
      { find: '@/lib/resolve-class-name', replacement: src('components/videojs/resolve-class-name.ts') },
      { find: /^@\/components\//, replacement: `${src('components')}/` },
    ],
  },
  plugins: [
    {
      name: 'treat-js-files-as-jsx',
      async transform(code, id) {
        if (!id.match(/src\/.*\.js$/)) return null
        return transformWithEsbuild(code, id, { loader: 'jsx' })
      },
    },
    react(),
  ],
  build: {
    outDir: 'build',
  },
  server: {
    host: '0.0.0.0',
    port: 3000,
    proxy: {
      '/api': 'http://127.0.0.1:3001',
      '^/w/': 'http://127.0.0.1:3001',
      '^/s/': 'http://127.0.0.1:3001',
      '^/i/': 'http://127.0.0.1:3001',
      // Profile share links render Open Graph metadata server-side, same as /w/ and /i/.
      '^/u/': 'http://127.0.0.1:3001',
      // Quick Share links and their files.
      '^/q/': 'http://127.0.0.1:3001',
      // The live chat, which nginx hands to the live service.
      '/_chat/': { target: 'ws://127.0.0.1:5005', ws: true },
    },
  },
  optimizeDeps: {
    esbuildOptions: {
      loader: {
        '.js': 'jsx',
      },
    },
  },
  define: {
    'import.meta.env.VITE_VERSION': JSON.stringify(process.env.npm_package_version),
    'import.meta.env.VITE_NAME': JSON.stringify(process.env.npm_package_name),
  },
})
