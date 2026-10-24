// One Supabase client for the whole app. It handles sign-up, log-in and
// keeping the login fresh; everything to do with notes goes through the
// Flask API instead (see api.ts).

import { createClient } from "@supabase/supabase-js";

export const supabase = createClient(__SUPABASE_URL__, __SUPABASE_ANON_KEY__);
