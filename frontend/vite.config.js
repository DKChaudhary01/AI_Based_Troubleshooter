import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { realpathSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const frontendRoot = realpathSync(fileURLToPath(new URL('.', import.meta.url)))

export default defineConfig({
  root: frontendRoot,
  plugins: [react()],
  // Tauri dev server config
  server: {
    port: 1420,
    strictPort: true,
  },
  // Tauri build config
  build: {
    // This app ships to modern desktop environments, so avoid legacy transforms
    // that currently break under the newer Vite 8 + esbuild toolchain.
    target: 'esnext',
    minify: !process.env.TAURI_DEBUG ? 'esbuild' : false,
    sourcemap: !!process.env.TAURI_DEBUG,
  },
})
