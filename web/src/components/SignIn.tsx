import { useState } from "react";
import type { FormEvent } from "react";
import { supabase } from "../supabase";

type Mode = "login" | "signup";

export function SignIn() {
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setMessage(null);

    const credentials = { email: email.trim(), password };
    if (mode === "login") {
      const { error } = await supabase.auth.signInWithPassword(credentials);
      if (error) {
        setFailed(true);
        setMessage(error.message);
      }
      // On success there is nothing to do here: useSession hears about the
      // new login and the app swaps this screen for the notes.
    } else {
      const { data, error } = await supabase.auth.signUp(credentials);
      if (error) {
        setFailed(true);
        setMessage(error.message);
      } else if (!data.session) {
        // Supabase can be set to make new accounts confirm their email first.
        setFailed(false);
        setMessage("Almost there. Open the email we sent you, confirm your address, then log in.");
        setMode("login");
      }
    }
    setBusy(false);
  }

  const signingUp = mode === "signup";

  return (
    <main className="signin">
      <h1>NoteShare</h1>
      <p className="signin-lede">Write notes, then pass them to the people who should read them.</p>

      <form className="paper-form" onSubmit={submit}>
        <h2>{signingUp ? "Create an account" : "Log in"}</h2>

        <label>
          Email
          <input
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </label>
        <label>
          Password
          <input
            type="password"
            autoComplete={signingUp ? "new-password" : "current-password"}
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>

        {message && (
          <p className={failed ? "form-error" : "form-info"} role={failed ? "alert" : "status"}>
            {message}
          </p>
        )}

        <div className="form-actions">
          <button type="submit" className="button" disabled={busy}>
            {signingUp ? "Create account" : "Log in"}
          </button>
          <button
            type="button"
            className="button-quiet"
            onClick={() => {
              setMode(signingUp ? "login" : "signup");
              setMessage(null);
            }}
          >
            {signingUp ? "I already have an account" : "Create an account"}
          </button>
        </div>
      </form>
    </main>
  );
}
