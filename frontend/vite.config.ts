import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The production build is written straight into the Python package so one process serves everything.
export default defineConfig({
  plugins: [react()],
  build: { outDir: '../backend/priorscope/static', emptyOutDir: true, sourcemap: false },
  server: { port: 5173, proxy: { '/api': 'http://127.0.0.1:8765' } },
})
