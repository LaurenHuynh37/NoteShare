"""The only file that talks to Supabase.

It does what it's told and nothing more: no permission checks live here.
notes.py decides who may do what; this file just reads and writes rows.
tests/fake_repository.py has the same methods backed by plain dicts, and
tests/test_repository.py fails if the two ever stop matching.

It is also the only place that knows the database uses snake_case columns
(owner_id, is_public) -- everything it hands back is camelCase, the
convention the rest of this repo (and the JSON API) uses.

Every request gets its own repository, signed in as the person making the
request (see makeRepository). So every query below runs through Row Level
Security as that user: the database enforces its own rules even if a bug in
notes.py let a request through. The server never holds the service key.

Credentials come from the .env file at the repo root:
    Supabase_URL        your project URL
    Supabase_Anon_Key   the public / publishable key. Safe to hold because it
                        grants nothing on its own; the user's token does.
"""

import os
import uuid
from datetime import datetime, timezone

from dotenv import load_dotenv
from supabase import AuthError, create_client


def isUuid(value):
    """True if `value` looks like a UUID. Postgres raises an error when a
    uuid column is compared with anything else, so ids are checked first --
    a junk id can't match a real row anyway, so callers just get "nothing"."""
    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


def noteFromRow(row):
    """A notes-table row -> the camelCase dict the rest of the app uses."""
    return {
        "id": row["id"],
        "ownerId": row["owner_id"],
        "title": row["title"],
        "body": row["body"],
        "url": row["url"],
        "isPublic": row["is_public"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def rowFromFields(fields):
    """camelCase note fields -> snake_case columns, ready to insert or update."""
    columnNames = {"title": "title", "body": "body", "url": "url", "isPublic": "is_public"}
    return {columnNames[name]: value for name, value in fields.items()}


class SupabaseRepository:
    def __init__(self, client):
        self.client = client

    # ---------- profiles and login ----------

    def getUserIdFromToken(self, token):
        """The user a login token belongs to, or None if it isn't valid.

        Supabase checks the token's signature and expiry for us. Only auth
        errors mean "bad token" -- a network failure is left to raise, so an
        outage shows up as a server error instead of logging everyone out."""
        try:
            response = self.client.auth.get_user(token)
        except AuthError:
            return None
        return response.user.id if response and response.user else None

    def getProfilesByIds(self, userIds):
        """The {"id", "email"} of these users, fetched in ONE query rather
        than one per user. Malformed ids are dropped -- Postgres raises on a
        non-UUID, and one couldn't match a real profile anyway.

        Row Level Security lets a user read only their own profile, so this
        goes through the user_emails() database function, which also limits
        the answer to people the caller is connected to through a note."""
        validIds = [userId for userId in userIds if isUuid(userId)]
        if not validIds:
            return []
        response = self.client.rpc("user_emails", {"user_ids": validIds}).execute()
        return [{"id": row["id"], "email": row["email"]} for row in response.data]

    def getProfileByEmail(self, email):
        """The {"id", "email"} of the account with this email, or None.
        Goes through find_user_by_email(), which never reveals a role."""
        response = self.client.rpc("find_user_by_email", {"lookup_email": email}).execute()
        if not response.data:
            return None
        row = response.data[0]
        return {"id": row["id"], "email": row["email"]}

    def getProfile(self, userId):
        """A profile by user id. auth.py uses this to load a logged-in
        user's role from the database."""
        if not isUuid(userId):
            return None
        response = self.client.table("profiles").select("*").eq("id", userId).execute()
        if not response.data:
            return None
        row = response.data[0]
        return {"id": row["id"], "email": row["email"], "role": row["role"]}

    # ---------- notes ----------

    def createNote(self, ownerId, fields):
        row = {"owner_id": ownerId, **rowFromFields(fields)}
        response = self.client.table("notes").insert(row).execute()
        return noteFromRow(response.data[0])

    def getNote(self, noteId):
        if not isUuid(noteId):
            return None
        response = self.client.table("notes").select("*").eq("id", noteId).execute()
        return noteFromRow(response.data[0]) if response.data else None

    def listAllNotes(self):
        response = self.client.table("notes").select("*").order("created_at", desc=True).execute()
        return [noteFromRow(row) for row in response.data]

    def updateNote(self, noteId, fields):
        row = {**rowFromFields(fields), "updated_at": datetime.now(timezone.utc).isoformat()}
        response = self.client.table("notes").update(row).eq("id", noteId).execute()
        return noteFromRow(response.data[0])

    def deleteNote(self, noteId):
        # note_shares rows go too, via "on delete cascade" in schema.sql.
        if isUuid(noteId):
            self.client.table("notes").delete().eq("id", noteId).execute()

    # ---------- shares ----------

    def getShares(self, noteId):
        """The user ids this note has been shared with."""
        if not isUuid(noteId):
            return []
        response = self.client.table("note_shares").select("user_id").eq("note_id", noteId).execute()
        return sorted(row["user_id"] for row in response.data)

    def getSharedNoteIds(self, userId):
        """The ids of every note that has been shared with this user."""
        if not isUuid(userId):
            return set()
        response = self.client.table("note_shares").select("note_id").eq("user_id", userId).execute()
        return {row["note_id"] for row in response.data}

    def addShare(self, noteId, userId):
        # ignore_duplicates: sharing twice with the same person is harmless.
        self.client.table("note_shares").upsert(
            {"note_id": noteId, "user_id": userId},
            on_conflict="note_id,user_id",
            ignore_duplicates=True,
        ).execute()

    def removeShare(self, noteId, userId):
        if isUuid(noteId) and isUuid(userId):
            self.client.table("note_shares").delete().eq("note_id", noteId).eq("user_id", userId).execute()


def makeRepository(token):
    """Build a repository that acts as the person who owns this login token.

    The client starts with only the public anon key, then the user's token is
    attached, so Postgres sees every query as that user and applies the Row
    Level Security policies. (The service key would skip them -- that is
    exactly why this server no longer uses it.)"""
    load_dotenv()  # searches upward from this file, so the repo-root .env is found
    url = os.environ.get("Supabase_URL")
    anonKey = os.environ.get("Supabase_Anon_Key")
    if not url or not anonKey:
        raise RuntimeError("Add Supabase_URL and Supabase_Anon_Key to the .env file.")
    client = create_client(url, anonKey)
    client.postgrest.auth(token)
    return SupabaseRepository(client)
