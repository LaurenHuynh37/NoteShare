// The shapes of the JSON that NoteShare's Flask API (../app.py) sends back.
// See HANDOFF.md section 6 for the full contract.

// Why the logged-in person can see a note -- the first that applies, so a
// note that is both shared and public reads as "shared".
export type Access = "owner" | "shared" | "public" | "admin";

export interface Note {
  id: string;
  ownerId: string;
  ownerEmail: string | null;
  title: string;
  body: string;
  url: string | null;
  isPublic: boolean;
  access: Access;
  createdAt: string;
  updatedAt: string;
}

// What the form sends when writing or changing a note.
export interface NoteFields {
  title: string;
  body: string;
  url: string | null;
  isPublic: boolean;
}

export interface Share {
  userId: string;
  email: string;
}

export interface Me {
  id: string;
  email: string;
  role: "user" | "superAdmin";
}
