import { defineConfig, type ProxyOptions } from 'vite'
import react from '@vitejs/plugin-react'

const proxy: Record<string, string | ProxyOptions> = {
  '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false },
  '/ws': { target: 'ws://127.0.0.1:8000', ws: true },
  '/health': 'http://127.0.0.1:8000',
}

export default defineConfig({
  plugins: [react()],
  server: { proxy },
  preview: { proxy },
})
