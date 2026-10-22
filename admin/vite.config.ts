import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // Le port doit rester 5173 : c'est l'origine autorisée dans ALLOWED_ORIGINS de l'API.
    // strictPort : si le port est pris, Vite s'arrête au lieu d'en choisir un autre (refusé par CORS).
    port: 5173,
    strictPort: true,
  },
})
