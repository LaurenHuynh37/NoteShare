// Thin fetch wrappers around the Flask API in NoteShare/app.py. Every
// request is a relative /api/... URL: in dev, Vite proxies it to Flask and
// strips the /api (see web/vite.config.ts), so the browser only ever talks
// to one origin.

import { supabase } from "./supabase";
import type { Me, Note, NoteFields, Share } from "./types";

export class ApiError extends Error {
  code: string;
  status: number;

  constructor(code: string, message: string, status: number) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  // getSession() hands back a fresh token, refreshing it first if it is
  // about to expire -- so every call carries a login that still works.
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session) {
    throw new ApiError("UNAUTHORIZED", "Log in to continue.", 401);
  }

  const response = await fetch(`/api${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${session.access_token}`,
      ...init.headers,
    },
  });

  // A successful DELETE has no body at all.
  if (response.status === 204) {
    return undefined as T;
  }

  // Errors from a route are JSON, but Flask answers an unknown URL, a wrong
  // method or a crash with an HTML page. Don't let that blow up the parse.
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }

  if (!response.ok) {
    const error = (body as { error?: { code?: string; message?: string } } | null)?.error;
    throw new ApiError(
      error?.code ?? "SERVER_ERROR",
      error?.message ?? "Something went wrong on the server. Try again in a moment.",
      response.status,
    );
  }
  // This cast is the one place the app trusts the server's JSON shape.
  return body as T;
}

const json = (method: string, data: unknown): RequestInit => ({
  method,
  body: JSON.stringify(data),
});

export const getMe = () => request<Me>("/me");

export const listNotes = async () => (await request<{ notes: Note[] }>("/notes")).notes;

export const listAllNotes = async () => (await request<{ notes: Note[] }>("/admin/notes")).notes;

export const getNote = (noteId: string) => request<Note>(`/notes/${noteId}`);

export const createNote = (fields: NoteFields) => request<Note>("/notes", json("POST", fields));

// Send only what changed; `url: null` clears the link.
export const updateNote = (noteId: string, changes: Partial<NoteFields>) =>
  request<Note>(`/notes/${noteId}`, json("PATCH", changes));

export const deleteNote = (noteId: string) =>
  request<void>(`/notes/${noteId}`, { method: "DELETE" });

export const listShares = async (noteId: string) =>
  (await request<{ shares: Share[] }>(`/notes/${noteId}/shares`)).shares;

export const shareNote = (noteId: string, email: string) =>
  request<Share & { noteId: string }>(`/notes/${noteId}/shares`, json("POST", { email }));

export const unshareNote = (noteId: string, userId: string) =>
  request<void>(`/notes/${noteId}/shares/${userId}`, { method: "DELETE" });
