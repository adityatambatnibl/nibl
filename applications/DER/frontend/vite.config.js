// DER frontend - an independent application served at /der/.
// Dev: http://localhost:5178/der/ (normally opened through the portal at http://localhost:5173).
import process from 'node:process'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const BACKEND = process.env.DER_BACKEND_URL ?? 'http://127.0.0.1:8004'
const PORTAL_BACKEND = process.env.PORTAL_BACKEND_URL ?? 'http://127.0.0.1:8010'

export default defineConfig({
  base: '/der/',
  plugins: [react()],
  server: {
    host: '127.0.0.1',   // fixed IPv4 address: the portal proxy targets 127.0.0.1
    port: 5178,
    strictPort: true,
    proxy: {
      '/der/api': { target: BACKEND, changeOrigin: true, rewrite: (p) => p.replace(/^\/der\/api/, '/api') },
      '/portal-api': { target: PORTAL_BACKEND, changeOrigin: true },
    },
  },
})
