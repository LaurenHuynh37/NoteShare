// The handwritten line on a note: who it is from, or who it was passed to.
// This is the permission model made visible -- the one place the app speaks
// in the voice of a person writing on paper.

import type { Note, Share } from "./types";

// On the folded note in the list. We don't know who an owner's notes were
// passed to without asking for each guest list, so an owned note only says
// whether it is pinned up for everyone.
export function foldLine(note: Note): string {
  const from = note.ownerEmail ?? "someone";
  switch (note.access) {
    case "owner":
      return note.isPublic ? "Pinned up for anyone" : "From me";
    case "shared":
      return `From ${from}`;
    case "public":
      return `From ${from}, for anyone`;
    case "admin":
      return `From ${from} (admin view)`;
  }
}

// On the opened note. `shares` is the guest list, if the viewer may see it.
export function openedLine(note: Note, shares: Share[] | null): string {
  if (note.access !== "owner") return foldLine(note);
  if (note.isPublic) return "To: anyone signed in";
  if (shares === null) return "";
  if (shares.length === 0) return "Kept to myself";
  return `To: ${shares.map((share) => share.email).join(", ")}`;
}

// A small, steady tilt for each note, worked out from its id so a note
// doesn't wobble to a new angle every time the list redraws.
export function tiltFor(id: string): number {
  let sum = 0;
  for (const character of id) sum += character.charCodeAt(0);
  return ((sum % 13) - 6) / 10; // -0.6 to +0.6 degrees
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}
