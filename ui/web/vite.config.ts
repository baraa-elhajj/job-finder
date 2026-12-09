import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The Python server (job-finder-ui) answers /api and serves the built page.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: '../job_finder_ui/static',
    emptyOutDir: true,
  },
  server: {
    proxy: { '/api': 'http://127.0.0.1:8765' },
  },
})
