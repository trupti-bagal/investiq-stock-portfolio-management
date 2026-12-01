import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// VITE_API_TARGET is local-only. Production browsers use VITE_API_URL, which is
// embedded into the built bundle; see .env.example and docs/05_deployment_guide.md.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_')
  const target = env.VITE_API_TARGET || 'http://127.0.0.1:5000'
  const proxy = {
    '/api': {
      target,
      changeOrigin: true,
      secure: false,
    },
  }

  return {
    plugins: [react()],
    server: { port: 5173, proxy },
    preview: { port: 4173, proxy },
  }
})
