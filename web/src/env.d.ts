// These two constants are filled in by vite.config.ts at build time. They are
// the ONLY Supabase settings the browser ever receives (the public URL and
// the public anon key -- never the service key).
declare const __SUPABASE_URL__: string;
declare const __SUPABASE_ANON_KEY__: string;
