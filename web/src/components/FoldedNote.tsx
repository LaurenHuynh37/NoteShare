import type { CSSProperties } from "react";
import { foldLine, tiltFor } from "../handwriting";
import type { Note } from "../types";
import { Link } from "./Link";

// One note in the pile. The handwriting on the fold says who it is from.
export function FoldedNote({ note }: { note: Note }) {
  const style = { "--tilt": `${tiltFor(note.id)}deg` } as CSSProperties;
  return (
    <li className="folded" style={style}>
      <Link to={`/notes/${note.id}`}>
        <span className="folded-title">{note.title}</span>
        <span className="handwriting">{foldLine(note)}</span>
      </Link>
    </li>
  );
}
