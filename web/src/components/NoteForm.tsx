import { useId, useState } from "react";
import type { FormEvent } from "react";
import { createNote, getNote, updateNote } from "../api";
import { navigate } from "../route";
import { useLoad } from "../useLoad";
import type { Note, NoteFields } from "../types";
import { Link } from "./Link";
import { Notice } from "./Notice";

// The same limits the server enforces (NoteShare/notes.py). Checking here
// just saves a round trip; the server still has the last word.
const MAX_TITLE = 200;
const MAX_BODY = 10000;
const MAX_URL = 2000;

interface NoteFormProps {
  // Present when editing; absent when writing a new note.
  noteId?: string;
  notify: (message: string) => void;
}

export function NoteForm({ noteId, notify }: NoteFormProps) {
  if (!noteId) return <FormFields notify={notify} />;
  return <EditLoader noteId={noteId} notify={notify} />;
}

// Editing needs the current note first.
function EditLoader({ noteId, notify }: { noteId: string; notify: (message: string) => void }) {
  const { state, reload } = useLoad(() => getNote(noteId), noteId);

  if (state.status === "loading") return <p className="quiet">Opening the note.</p>;
  if (state.status === "failed") {
    return (
      <Notice
        tone="alert"
        title={state.error.status === 404 ? "Note not found" : "Couldn't open the note"}
        action={
          state.error.status === 404 ? (
            <Link to="/" className="button">
              Back to my notes
            </Link>
          ) : (
            <button className="button" onClick={reload}>
              Try again
            </button>
          )
        }
      >
        {state.error.status === 404
          ? "This note doesn't exist, or it wasn't passed to you."
          : state.error.message}
      </Notice>
    );
  }
  if (state.data.access !== "owner") {
    return (
      <Notice
        title="Only the owner can edit this note"
        action={
          <Link to={`/notes/${noteId}`} className="button">
            Back to the note
          </Link>
        }
      />
    );
  }
  return <FormFields existing={state.data} notify={notify} />;
}

function FormFields({ existing, notify }: { existing?: Note; notify: (message: string) => void }) {
  const [title, setTitle] = useState(existing?.title ?? "");
  const [body, setBody] = useState(existing?.body ?? "");
  const [url, setUrl] = useState(existing?.url ?? "");
  const [isPublic, setIsPublic] = useState(existing?.isPublic ?? false);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // Each field's label, counter and hint are separate elements joined by
  // these ids, so a screen reader announces the label ("Title") and then the
  // counter as a description -- not "Title 0 of 200" as one long name.
  const id = useId();

  const trimmedUrl = url.trim();
  const urlProblem =
    trimmedUrl && !/^https?:\/\//i.test(trimmedUrl) ? "Start the link with http:// or https://" : null;

  async function save(event: FormEvent) {
    event.preventDefault();
    if (urlProblem) return;
    setBusy(true);
    setProblem(null);

    const fields: NoteFields = {
      title: title.trim(),
      body,
      url: trimmedUrl || null,
      isPublic,
    };
    try {
      let saved: Note;
      if (existing) {
        // Send only what changed, the way PATCH expects.
        const changes: Partial<NoteFields> = {};
        if (fields.title !== existing.title) changes.title = fields.title;
        if (fields.body !== existing.body) changes.body = fields.body;
        if (fields.url !== existing.url) changes.url = fields.url;
        if (fields.isPublic !== existing.isPublic) changes.isPublic = fields.isPublic;
        saved = Object.keys(changes).length > 0 ? await updateNote(existing.id, changes) : existing;
      } else {
        saved = await createNote(fields);
      }
      notify("Note saved");
      navigate(`/notes/${saved.id}`);
    } catch (error) {
      // The server's message already says what to fix ("Title is required.").
      setProblem(error instanceof Error ? error.message : "Couldn't save the note.");
      setBusy(false);
    }
  }

  return (
    <main>
      <form className="paper-form" onSubmit={save}>
        <h1>{existing ? "Edit note" : "Write a note"}</h1>

        <div className="field">
          <label htmlFor={`${id}-title`}>Title</label>
          <input
            id={`${id}-title`}
            required
            maxLength={MAX_TITLE}
            value={title}
            aria-describedby={`${id}-title-count`}
            onChange={(event) => setTitle(event.target.value)}
          />
          <span id={`${id}-title-count`} className="count">
            {title.length} of {MAX_TITLE}
          </span>
        </div>

        <div className="field">
          <label htmlFor={`${id}-body`}>Note</label>
          <textarea
            id={`${id}-body`}
            rows={8}
            maxLength={MAX_BODY}
            value={body}
            aria-describedby={`${id}-body-count`}
            onChange={(event) => setBody(event.target.value)}
          />
          <span id={`${id}-body-count`} className="count">
            {body.length} of {MAX_BODY}
          </span>
        </div>

        <div className="field">
          <label htmlFor={`${id}-url`}>Link (optional)</label>
          <input
            id={`${id}-url`}
            inputMode="url"
            maxLength={MAX_URL}
            value={url}
            aria-invalid={urlProblem ? true : undefined}
            aria-describedby={urlProblem ? `${id}-url-problem` : undefined}
            onChange={(event) => setUrl(event.target.value)}
          />
          {urlProblem && (
            <span id={`${id}-url-problem`} className="form-error">
              {urlProblem}
            </span>
          )}
        </div>

        <div className="field check">
          <input
            id={`${id}-public`}
            type="checkbox"
            checked={isPublic}
            aria-describedby={`${id}-public-hint`}
            onChange={(event) => setIsPublic(event.target.checked)}
          />
          <label htmlFor={`${id}-public`}>Pin up for anyone</label>
          <span id={`${id}-public-hint`} className="hint">
            Anyone who is logged in can read it.
          </span>
        </div>

        {problem && (
          <p className="form-error" role="alert">
            {problem}
          </p>
        )}

        <div className="form-actions">
          <button type="submit" className="button" disabled={busy}>
            Save note
          </button>
          <Link to={existing ? `/notes/${existing.id}` : "/"} className="button-quiet">
            Cancel
          </Link>
        </div>
      </form>
    </main>
  );
}
