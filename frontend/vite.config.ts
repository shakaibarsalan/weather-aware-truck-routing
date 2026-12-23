import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
  // MapLibre alone is about 1 MB; splitting it off keeps the rest small and cacheable.
  build: { chunkSizeWarningLimit: 1200 },
})
