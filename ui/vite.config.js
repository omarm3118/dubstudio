import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
const engine = { target: 'http://127.0.0.1:8765' }
export default defineConfig({ plugins: [react()], build: { outDir: 'dist', emptyOutDir: true, chunkSizeWarningLimit: 900 }, server: { port: 5180, proxy: { '/api': engine, '/files': engine, '/events': engine, '/fonts': engine } } })
