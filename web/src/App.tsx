import { useCallback, useEffect, useRef, useState } from "react";
import { useRoute } from "./route";
import { useSession } from "./useSession";
import type { Me } from "./types";
import { AdminDesk } from "./components/AdminDesk";
import { Link } from "./components/Link";
import { NoteForm } from "./components/NoteForm";
import { NoteSheet } from "./components/NoteSheet";
import { NoteStack } from "./components/NoteStack";
import { Notice } from "./components/Notice";
import { SignIn } from "./components/SignIn";

export default function App() {
  const { state, retry, signOut } = useSession();

  if (state.status === "loading") {
    return <p className="app-loading">Loading.</p>;
  }
  if (state.status === "signedOut") {
    return <SignIn />;
  }
  if (state.status === "error") {
    return (
      <div className="app">
        <Notice
          tone="alert"
          title="Couldn't load your account"
          action={
            <button className="button" onClick={retry}>
              Try again
            </button>
          }
        >
          {state.message}
        </Notice>
        <button className="button-quiet" onClick={signOut}>
          Log out
        </button>
      </div>
    );
  }
  return <Desk me={state.me} signOut={signOut} />;
}

// Everything you see once you're logged in.
function Desk({ me, signOut }: { me: Me; signOut: () => void }) {
  const route = useRoute();
  const [toast, setToast] = useState<string | null>(null);
  const toastTimer = useRef<number | undefined>(undefined);

  // One short message at a time, which fades after a few seconds. Actions
  // reuse their own verb: "Pass to" gives "Passed to ...".
  const notify = useCallback((message: string) => {
    setToast(message);
    window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 4000);
  }, []);
  useEffect(() => () => window.clearTimeout(toastTimer.current), []);

  return (
    <div className="app">
      <header className="bar">
        <Link to="/" className="brand">
          NoteShare
        </Link>
        <nav aria-label="Account">
          {me.role === "superAdmin" && <Link to="/admin">Every note</Link>}
          <span className="who">{me.email}</span>
          <button className="button-quiet" onClick={signOut}>
            Log out
          </button>
        </nav>
      </header>

      {route.name === "home" && <NoteStack />}
      {route.name === "new" && <NoteForm notify={notify} />}
      {route.name === "note" && <NoteSheet noteId={route.id} notify={notify} />}
      {route.name === "edit" && <NoteForm noteId={route.id} notify={notify} />}
      {route.name === "admin" &&
        (me.role === "superAdmin" ? (
          <AdminDesk />
        ) : (
          <Notice
            title="Only super-admins can see every note"
            action={
              <Link to="/" className="button">
                Back to my notes
              </Link>
            }
          />
        ))}
      {route.name === "missing" && (
        <Notice
          title="Page not found"
          action={
            <Link to="/" className="button">
              Back to my notes
            </Link>
          }
        />
      )}

      <div className="toast" role="status" aria-live="polite">
        {toast}
      </div>
    </div>
  );
}
