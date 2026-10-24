// Who is logged in. Supabase tells us when someone signs in or out; once we
// know there is a user, we ask the API who they are (GET /me) to learn their
// email and role. The role only decides which screens to show -- the API
// enforces permissions no matter what this says.

import { useCallback, useEffect, useState } from "react";
import { ApiError, getMe } from "./api";
import { supabase } from "./supabase";
import type { Me } from "./types";

export type SessionState =
  | { status: "loading" }
  | { status: "signedOut" }
  | { status: "signedIn"; me: Me }
  | { status: "error"; message: string };

export function useSession() {
  // undefined = still finding out, null = nobody, string = a user's id.
  const [userId, setUserId] = useState<string | null | undefined>(undefined);
  const [attempt, setAttempt] = useState(0);
  // The /me answer is stored with the login it belongs to, so a stale one is
  // ignored (and the screen reads "loading") when someone else logs in.
  const request = `${userId}#${attempt}`;
  const [answer, setAnswer] = useState<{ request: string; result: SessionState } | null>(null);

  useEffect(() => {
    // Fires once straight away with whoever is already logged in, then on
    // every sign-in and sign-out. Quietly refreshing a token doesn't change
    // the user id, so it doesn't reload /me.
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, session) => {
      setUserId(session?.user.id ?? null);
    });
    return () => subscription.unsubscribe();
  }, []);

  useEffect(() => {
    if (!userId) return;
    let cancelled = false;
    getMe()
      .then((me) => {
        if (!cancelled) setAnswer({ request, result: { status: "signedIn", me } });
      })
      .catch((error: unknown) => {
        const message = error instanceof ApiError ? error.message : "Can't reach the server. Check that it's running.";
        if (!cancelled) setAnswer({ request, result: { status: "error", message } });
      });
    return () => {
      cancelled = true;
    };
  }, [userId, request]);

  let state: SessionState = { status: "loading" };
  if (userId === null) state = { status: "signedOut" };
  else if (userId !== undefined && answer?.request === request) state = answer.result;

  const retry = useCallback(() => setAttempt((count) => count + 1), []);
  const signOut = useCallback(() => supabase.auth.signOut(), []);

  return { state, retry, signOut };
}
