// IT Support (Ticketing) frontend - an independent application served at /ticketing/.
// Dev: http://localhost:5177/ticketing/ (normally opened through the portal at http://localhost:5173).
import process from 'node:process'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const BACKEND = process.env.TICKETING_BACKEND_URL ?? 'http://127.0.0.1:8003'
const PORTAL_BACKEND = process.env.PORTAL_BACKEND_URL ?? 'http://127.0.0.1:8010'

export default defineConfig({
  base: '/ticketing/',
  plugins: [react()],
  define: {
    global: 'window', // SockJS compatibility in Vite
  },
  server: {
    host: '127.0.0.1',   // fixed IPv4 address: the portal proxy targets 127.0.0.1
    port: 5177,
    strictPort: true,
    proxy: {
      '/ticketing/api': { target: BACKEND, changeOrigin: true, rewrite: (p) => p.replace(/^\/ticketing\/api/, '/api') },
      '/ticketing/ws-ticketing': { target: BACKEND, changeOrigin: true, ws: true, rewrite: (p) => p.replace(/^\/ticketing/, '') },
      '/portal-api': { target: PORTAL_BACKEND, changeOrigin: true },
    },
  },
})
