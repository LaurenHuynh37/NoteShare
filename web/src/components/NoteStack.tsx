import { useState } from "react";
import { listNotes } from "../api";
import { useLoad } from "../useLoad";
import type { Access, Note } from "../types";
import { FoldedNote } from "./FoldedNote";
import { Link } from "./Link";
import { Notice } from "./Notice";

// Each tab shows the notes with one kind of access. Notes a super-admin can
// only see because of their role ("admin") live on the admin desk instead.
const TABS: { access: Access; label: string }[] = [
  { access: "owner", label: "Mine" },
  { access: "shared", label: "Passed to me" },
  { access: "public", label: "Public" },
];

const EMPTY: Record<string, { title: string; text: string }> = {
  owner: { title: "No notes yet", text: "Write one, then pass it to someone or keep it to yourself." },
  shared: { title: "Nothing passed to you", text: "When someone shares a note with your email, it lands here." },
  public: { title: "Nothing pinned up", text: "Notes that people pin up for anyone to read show up here." },
};

export function NoteStack() {
  const [tab, setTab] = useState<Access>("owner");
  const { state, reload } = useLoad(listNotes, "notes");

  return (
    <main>
      <div className="stack-head">
        <div className="tabs" role="tablist" aria-label="Which notes">
          {TABS.map(({ access, label }) => (
            <button
              key={access}
              role="tab"
              aria-selected={tab === access}
              className="tab"
              onClick={() => setTab(access)}
            >
              {label}
            </button>
          ))}
        </div>
        <Link to="/notes/new" className="button">
          Write a note
        </Link>
      </div>

      {state.status === "loading" && <p className="quiet">Loading your notes.</p>}

      {state.status === "failed" && (
        <Notice
          tone="alert"
          title="Couldn't load your notes"
          action={
            <button className="button" onClick={reload}>
              Try again
            </button>
          }
        >
          {state.error.message}
        </Notice>
      )}

      {state.status === "ready" && (
        <NotesOfKind notes={state.data.filter((note) => note.access === tab)} tab={tab} />
      )}
    </main>
  );
}

function NotesOfKind({ notes, tab }: { notes: Note[]; tab: Access }) {
  if (notes.length === 0) {
    const empty = EMPTY[tab];
    return (
      <Notice
        title={empty.title}
        action={
          tab === "owner" ? (
            <Link to="/notes/new" className="button">
              Write a note
            </Link>
          ) : undefined
        }
      >
        {empty.text}
      </Notice>
    );
  }
  return (
    <ul className="pile" aria-live="polite">
      {notes.map((note) => (
        <FoldedNote key={note.id} note={note} />
      ))}
    </ul>
  );
}
