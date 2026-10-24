import { useEffect, useState } from "react";
import { deleteNote, getNote, listShares } from "../api";
import { formatDate, openedLine } from "../handwriting";
import { navigate } from "../route";
import { useLoad } from "../useLoad";
import type { Share } from "../types";
import { GuestList } from "./GuestList";
import { Link } from "./Link";
import { Notice } from "./Notice";

interface NoteSheetProps {
  noteId: string;
  notify: (message: string) => void;
}

// A note opened up flat: the permalink screen, /notes/<id>.
export function NoteSheet({ noteId, notify }: NoteSheetProps) {
  const { state, reload } = useLoad(() => getNote(noteId), noteId);
  // The guest list is stored with the note it belongs to, so opening a
  // different note reads as "not loaded yet" without resetting anything.
  const [guests, setGuests] = useState<{ noteId: string; list: Share[] } | null>(null);
  const shares = guests?.noteId === noteId ? guests.list : null;
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const note = state.status === "ready" ? state.data : null;
  // The guest list is only for the owner and super-admins; for anyone else
  // the server would answer 403, so don't even ask.
  const mayReadGuests = note !== null && (note.access === "owner" || note.access === "admin");

  useEffect(() => {
    if (!mayReadGuests) return;
    let cancelled = false;
    listShares(noteId)
      .then((list) => {
        if (!cancelled) setGuests({ noteId, list });
      })
      .catch((error: Error) => {
        if (!cancelled) setProblem(error.message);
      });
    return () => {
      cancelled = true;
    };
  }, [noteId, mayReadGuests]);

  async function remove() {
    try {
      await deleteNote(noteId);
      notify("Note deleted");
      navigate("/");
    } catch (error) {
      setConfirmingDelete(false);
      setProblem(error instanceof Error ? error.message : "Couldn't delete the note.");
    }
  }

  if (state.status === "loading") return <p className="quiet">Opening the note.</p>;

  if (state.status === "failed") {
    // The server answers 404 both for a missing note and one that was never
    // passed to you, so we can't tell them apart either -- and that is on
    // purpose, so nobody can use this screen to find out which notes exist.
    if (state.error.status === 404) {
      return (
        <Notice
          title="Note not found"
          action={
            <Link to="/" className="button">
              Back to my notes
            </Link>
          }
        >
          This note doesn't exist, or it wasn't passed to you.
        </Notice>
      );
    }
    return (
      <Notice
        tone="alert"
        title="Couldn't open the note"
        action={
          <button className="button" onClick={reload}>
            Try again
          </button>
        }
      >
        {state.error.message}
      </Notice>
    );
  }

  const open = state.data;
  const isOwner = open.access === "owner";
  const line = openedLine(open, shares);

  return (
    <main>
      <article className="sheet">
        <header className="sheet-head">
          <h1>{open.title}</h1>
          {line && <p className="handwriting">{line}</p>}
        </header>

        {open.body && <p className="sheet-body">{open.body}</p>}

        {open.url && (
          <p className="sheet-link">
            <a href={open.url} target="_blank" rel="noopener noreferrer">
              {open.url}
            </a>
          </p>
        )}

        <p className="sheet-date">
          Written {formatDate(open.createdAt)}
          {open.updatedAt !== open.createdAt && `, changed ${formatDate(open.updatedAt)}`}
        </p>
      </article>

      {isOwner && (
        <div className="sheet-actions">
          <Link to={`/notes/${open.id}/edit`} className="button">
            Edit
          </Link>
          {confirmingDelete ? (
            <span className="confirm" role="alertdialog" aria-label="Confirm delete">
              Delete this note? Everyone you passed it to loses it too.
              <button className="button button-danger" onClick={remove}>
                Delete note
              </button>
              <button className="button-quiet" onClick={() => setConfirmingDelete(false)}>
                Keep it
              </button>
            </span>
          ) : (
            <button className="button-quiet button-danger-text" onClick={() => setConfirmingDelete(true)}>
              Delete
            </button>
          )}
        </div>
      )}

      {problem && (
        <p className="form-error" role="alert">
          {problem}
        </p>
      )}

      {mayReadGuests && shares !== null && (
        <GuestList
          noteId={open.id}
          shares={shares}
          canChange={isOwner}
          onChange={(list) => setGuests({ noteId: open.id, list })}
          notify={notify}
        />
      )}
    </main>
  );
}
