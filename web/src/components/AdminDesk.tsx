import { listAllNotes } from "../api";
import { formatDate } from "../handwriting";
import { useLoad } from "../useLoad";
import { Link } from "./Link";
import { Notice } from "./Notice";

// Every note in the system, for a super-admin. Open one to read it and see
// who it was passed to. Super-admins can read everything here but can't
// change other people's notes -- the API refuses.
export function AdminDesk() {
  const { state, reload } = useLoad(listAllNotes, "admin");

  if (state.status === "loading") return <p className="quiet">Loading every note.</p>;
  if (state.status === "failed") {
    return (
      <Notice
        tone="alert"
        title="Couldn't load the notes"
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

  const notes = state.data;
  return (
    <main>
      <h1>Every note</h1>
      {notes.length === 0 ? (
        <Notice title="No notes yet">Nobody has written a note.</Notice>
      ) : (
        <ul className="ledger">
          {notes.map((note) => (
            <li key={note.id}>
              <Link to={`/notes/${note.id}`}>{note.title}</Link>
              <span>
                {note.ownerEmail ?? "unknown"}, {note.isPublic ? "pinned up for anyone" : "private"},{" "}
                {formatDate(note.createdAt)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
