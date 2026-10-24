// "Fetch this when the screen opens" as a hook, so every screen handles the
// three states -- loading, ready, failed -- the same way.

import { useCallback, useEffect, useEffectEvent, useState } from "react";
import { ApiError } from "./api";

export type Loaded<T> =
  | { status: "loading" }
  | { status: "ready"; data: T }
  | { status: "failed"; error: ApiError };

// `key` says which thing is being loaded (a note id, say). When it changes,
// the data is fetched again.
export function useLoad<T>(load: () => Promise<T>, key: string) {
  const [attempt, setAttempt] = useState(0);
  // The answer is stored with the request it belongs to. An answer for a
  // different key or attempt is simply ignored, so the hook reads "loading"
  // the moment the key changes -- no need to reset anything by hand.
  const request = `${key}#${attempt}`;
  const [answer, setAnswer] = useState<{ request: string; result: Loaded<T> } | null>(null);

  // useEffectEvent lets the effect call the latest `load` without re-running
  // every time the caller builds a new inline function.
  const runLoad = useEffectEvent(load);

  useEffect(() => {
    // `cancelled` stops an old answer overwriting a newer one if the person
    // moves to another screen before the first request comes back.
    let cancelled = false;
    runLoad()
      .then((data) => {
        if (!cancelled) setAnswer({ request, result: { status: "ready", data } });
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        const failure =
          error instanceof ApiError
            ? error
            : new ApiError("NETWORK", "Can't reach the server. Check that it's running and try again.", 0);
        setAnswer({ request, result: { status: "failed", error: failure } });
      });
    return () => {
      cancelled = true;
    };
  }, [request]);

  const reload = useCallback(() => setAttempt((count) => count + 1), []);
  const state: Loaded<T> = answer?.request === request ? answer.result : { status: "loading" };
  return { state, reload };
}
