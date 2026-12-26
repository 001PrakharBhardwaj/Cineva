import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

// The website demo is one plain script, not a module: browsers refuse to run modules from a file opened by
// double-click, so this way the demo also works when the website is opened straight from its folder.
const classicScript: Plugin = {
  name: 'classic-script',
  transformIndexHtml: (html) => html.replace(/<script type="module" crossorigin/g, '<script defer'),
}

// "npm run build:demo" makes the website demo: the same pages with sample projects, which make nothing.
export default defineConfig(({ mode }) => {
  const demo = mode === 'demo'
  return {
    plugins: demo ? [react(), classicScript] : [react()],
    server: { host: '127.0.0.1', proxy: { '/api': 'http://127.0.0.1:8000' } },
    define: demo ? { 'import.meta.env.VITE_DEMO': JSON.stringify('1') } : {},
    build: demo
      ? { outDir: 'dist-demo', modulePreload: false, rollupOptions: { output: { format: 'iife' } } }
      : { outDir: 'dist' },
  }
})
