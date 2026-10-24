"""An in-memory stand-in for repository.py, used only by the tests.

notes.py never imports the real repository -- it is handed one. Tests hand
it this class, so the service layer can be exercised with no network and
no Supabase account. It is the same trick as game.newGame(..., secret=...)
in Wordle: inject the one thing that would otherwise be hard to control.

Two habits keep it honest:
  * Every method returns COPIES of what it stores, like a real database
    would. If notes.py accidentally mutated a returned dict and expected
    the change to stick, a test would catch it here.
  * The method names and return shapes match repository.SupabaseRepository
    exactly. test_repository.py fails if the two ever drift apart.
"""

from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc).isoformat()


class FakeRepository:
    def __init__(self):
        self.profiles = {}  # userId -> {"id", "email", "role"}
        self.tokens = {}  # login token -> userId
        self.notes = {}  # noteId -> note dict
        self.shares = set()  # {(noteId, userId), ...}
        self.nextNoteNumber = 1

    # ---------- test-only helper (the real database has sign-up for this) ----------

    def addProfile(self, userId, email, role="user"):
        """Create a user AND a login token for them, always "token-<userId>",
        so a test can log in as anyone with an "Authorization: Bearer
        token-alice" header."""
        self.profiles[userId] = {"id": userId, "email": email, "role": role}
        self.tokens[f"token-{userId}"] = userId

    # ---------- profiles and login ----------

    def getUserIdFromToken(self, token):
        """The user a login token belongs to, or None if it isn't valid."""
        return self.tokens.get(token)


    def getProfile(self, userId):
        profile = self.profiles.get(userId)
        return dict(profile) if profile else None

    def getProfilesByIds(self, userIds):
        """{"id", "email"} for these user ids (any that don't exist are skipped).
        No role: the real database function never returns one."""
        return [self._idAndEmail(self.profiles[userId]) for userId in userIds if userId in self.profiles]

    def getProfileByEmail(self, email):
        for profile in self.profiles.values():
            if profile["email"] == email:
                return self._idAndEmail(profile)
        return None

    @staticmethod
    def _idAndEmail(profile):
        return {"id": profile["id"], "email": profile["email"]}

    # ---------- notes ----------

    def createNote(self, ownerId, fields):
        noteId = f"n{self.nextNoteNumber}"
        self.nextNoteNumber += 1
        note = {
            "id": noteId,
            "ownerId": ownerId,
            "title": fields["title"],
            "body": fields["body"],
            "url": fields["url"],
            "isPublic": fields["isPublic"],
            "createdAt": now(),
            "updatedAt": now(),
        }
        self.notes[noteId] = note
        return dict(note)

    def getNote(self, noteId):
        note = self.notes.get(noteId)
        return dict(note) if note else None

    def listAllNotes(self):
        return [dict(note) for note in self.notes.values()]

    def updateNote(self, noteId, fields):
        self.notes[noteId].update(fields)
        self.notes[noteId]["updatedAt"] = now()
        return dict(self.notes[noteId])

    def deleteNote(self, noteId):
        self.notes.pop(noteId, None)
        # Mirror the database's "on delete cascade" on note_shares.
        self.shares = {pair for pair in self.shares if pair[0] != noteId}

    # ---------- shares ----------

    def getShares(self, noteId):
        """The user ids this note has been shared with."""
        return sorted(userId for shareNoteId, userId in self.shares if shareNoteId == noteId)

    def getSharedNoteIds(self, userId):
        """The ids of every note that has been shared with this user."""
        return {noteId for noteId, shareUserId in self.shares if shareUserId == userId}

    def addShare(self, noteId, userId):
        self.shares.add((noteId, userId))  # a set, so sharing twice is harmless

    def removeShare(self, noteId, userId):
        self.shares.discard((noteId, userId))  # removing a missing share is harmless
