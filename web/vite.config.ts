import { fileURLToPath } from 'node:url'
import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

// The Supabase settings live in the one .env file at the repo root, shared
// with the Flask API. Vite would normally only look inside web/. On Render
// there is no .env file: loadEnv also reads real environment variables.
const repoRoot = fileURLToPath(new URL('..', import.meta.url))

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, repoRoot, '')

  const url = env.Supabase_URL
  const anonKey = env.Supabase_Anon_Key
  if (!url || !anonKey) {
    throw new Error('Add Supabase_URL and Supabase_Anon_Key to the .env file at the repo root.')
  }

  return {
    plugins: [react()],

    // Hand the browser ONLY these two public values. Do NOT use
    // `envPrefix: 'Supabase_'` instead: that would also bundle
    // Supabase_Service_Key -- the master key -- into the JavaScript that
    // every visitor downloads. The anon key is safe to ship: it grants
    // nothing without a user's login, and Row Level Security does the rest.
    define: {
      __SUPABASE_URL__: JSON.stringify(url),
      __SUPABASE_ANON_KEY__: JSON.stringify(anonKey),
    },

    server: {
      host: '127.0.0.1',
      port: 5173,
      proxy: {
        // Anything starting with /api goes to the Flask server (with the
        // /api stripped off), so the browser only ever talks to one origin
        // and there's no CORS to configure. It has to be under /api rather
        // than /notes because /notes/<id> is also a page in this app: a
        // refresh on that page must load the app, not Flask's JSON.
        // Target 127.0.0.1, NOT "localhost": on macOS, "localhost" can
        // resolve to the IPv6 address ::1, while Flask's dev server only
        // listens on IPv4 -- that mismatch shows up as a confusing
        // connection-refused error that has nothing to do with Flask
        // actually being down.
        '/api': {
          target: 'http://127.0.0.1:5001',
          rewrite: (path) => path.replace(/^\/api/, ''),
        },
      },
    },
  }
})
