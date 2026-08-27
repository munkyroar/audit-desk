import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Portal talks to the same backend. In dev it proxies /api to the API server;
// in production the portal is served on its own origin and ALLOWED_ORIGINS must
// include it so the session cookie works cross-origin.
export default defineConfig({
  plugins: [react()],
  build: { outDir: 'dist' },
  server: { port: 5174, proxy: { '/api': 'http://localhost:8000' } },
})
