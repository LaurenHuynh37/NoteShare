import { useState } from "react";
import type { FormEvent } from "react";
import { ApiError, shareNote, unshareNote } from "../api";
import type { Share } from "../types";

interface GuestListProps {
  noteId: string;
  shares: Share[];
  // Only the owner may pass a note on or take it back; a super-admin just reads.
  canChange: boolean;
  onChange: (shares: Share[]) => void;
  notify: (message: string) => void;
}

const byEmail = (a: Share, b: Share) => a.email.localeCompare(b.email);

// Turn the server's wording into what a person needs to do next.
function sayWhatWentWrong(error: unknown): string {
  if (error instanceof ApiError && error.message === "No user with that email.") {
    return "No one has signed up with that email yet. They need an account before you can pass them a note.";
  }
  return error instanceof Error ? error.message : "Something went wrong. Try again.";
}

export function GuestList({ noteId, shares, canChange, onChange, notify }: GuestListProps) {
  const [email, setEmail] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function passOn(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem(null);
    try {
      const share = await shareNote(noteId, email);
      // Passing it to the same person twice is harmless, so don't list them twice.
      const others = shares.filter((existing) => existing.userId !== share.userId);
      onChange([...others, { userId: share.userId, email: share.email }].sort(byEmail));
      notify(`Passed to ${share.email}`);
      setEmail("");
    } catch (error) {
      setProblem(sayWhatWentWrong(error));
    }
    setBusy(false);
  }

  async function takeBack(share: Share) {
    setProblem(null);
    try {
      await unshareNote(noteId, share.userId);
      onChange(shares.filter((existing) => existing.userId !== share.userId));
      notify(`Taken back from ${share.email}`);
    } catch (error) {
      setProblem(sayWhatWentWrong(error));
    }
  }

  return (
    <section className="guests" aria-labelledby="guests-heading">
      <h2 id="guests-heading">Who can read this</h2>

      {shares.length === 0 ? (
        <p className="quiet">No one yet.</p>
      ) : (
        <ul>
          {shares.map((share) => (
            <li key={share.userId}>
              <span>{share.email}</span>
              {canChange && (
                <button className="button-quiet" onClick={() => takeBack(share)}>
                  Take back
                </button>
              )}
            </li>
          ))}
        </ul>
      )}

      {canChange && (
        <form className="pass-form" onSubmit={passOn}>
          <label>
            Email of the person to pass it to
            <input
              type="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </label>
          <button type="submit" className="button" disabled={busy}>
            Pass to
          </button>
        </form>
      )}

      {problem && (
        <p className="form-error" role="alert">
          {problem}
        </p>
      )}
    </section>
  );
}
