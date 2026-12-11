"""The service layer: what NoteShare actually does, minus HTTP and minus Supabase.

Every function here takes the `actor` (the logged-in user) FIRST and asks
permissions.py whether they're allowed before touching anything. Putting
the check inside the function -- rather than trusting each route to
remember it -- is what makes a forgotten permission check hard to write.

The database is never imported. Each function is handed a `repo` object,
so tests pass in tests/fake_repository.py and app.py passes in the real
Supabase one.

Errors are plain exceptions with no idea what HTTP is; app.py maps them to
status codes, the same split Wordle uses between game.py and app.py.

The rule for which error a caller gets, applied to every single-note
function below:

    can't VIEW the note (or it doesn't exist)  ->  NotFound
    can view it, but isn't allowed to change it  ->  PermissionDenied

The first case deliberately looks identical whether the note is missing or
merely hidden. If a hidden note produced "forbidden" and a missing one
produced "not found", anyone could tell which ids are real. PermissionDenied
is only safe to reveal once the actor has already been allowed to see the note.
"""

import logging
from urllib.parse import urlparse

from permissions import canEdit, canView, canViewShares

log = logging.getLogger("noteshare.notes")

MAX_TITLE_LENGTH = 200
MAX_BODY_LENGTH = 10000
MAX_URL_LENGTH = 2000

# The only fields a client may set. Anything else -- ownerId above all --
# is rejected rather than quietly ignored, so a bad request is loud.
EDITABLE_FIELDS = {"title", "body", "url", "isPublic"}


class NoteError(Exception):
    """Base class for errors app.py knows how to turn into an HTTP response."""


class NotFound(NoteError):
    """The note doesn't exist, or the actor isn't allowed to know that it does."""


class PermissionDenied(NoteError):
    """The actor can see this, but isn't allowed to do that."""


class BadRequest(NoteError):
    """The request's input wasn't valid."""


# ---------- validation ----------


def isValidHttpUrl(url):
    """A stored URL ends up as a clickable link in someone's browser, so only
    http and https are allowed. A `javascript:` URL would otherwise run script
    the moment a front end renders it as an <a href>."""
    parts = urlparse(url)
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def cleanFields(fields, requireTitle):
    """Validate the client's fields and return a cleaned copy.

    Only the keys the client actually sent come back, so updateNote can
    change one field without touching the rest. createNote fills in the
    defaults itself.
    """
    if not isinstance(fields, dict):
        raise BadRequest("Request body must be a JSON object.")

    unknown = sorted(set(fields) - EDITABLE_FIELDS)
    if unknown:
        raise BadRequest(f"Can't set: {', '.join(unknown)}.")

    cleaned = {}

    if "title" in fields or requireTitle:
        title = fields.get("title")
        if not isinstance(title, str) or not title.strip():
            raise BadRequest("title is required.")
        if len(title.strip()) > MAX_TITLE_LENGTH:
            raise BadRequest(f"title must be {MAX_TITLE_LENGTH} characters or fewer.")
        cleaned["title"] = title.strip()

    if "body" in fields:
        body = fields["body"]
        if not isinstance(body, str):
            raise BadRequest("body must be a string.")
        if len(body) > MAX_BODY_LENGTH:
            raise BadRequest(f"body must be {MAX_BODY_LENGTH} characters or fewer.")
        cleaned["body"] = body

    if "url" in fields:
        url = fields["url"]
        if url is not None:
            if not isinstance(url, str) or len(url) > MAX_URL_LENGTH or not isValidHttpUrl(url):
                raise BadRequest("url must be a valid http or https address.")
        cleaned["url"] = url

    if "isPublic" in fields:
        # isinstance, not truthiness: the string "false" is truthy and would
        # otherwise publish the note.
        if not isinstance(fields["isPublic"], bool):
            raise BadRequest("isPublic must be true or false.")
        cleaned["isPublic"] = fields["isPublic"]

    return cleaned


# ---------- permission helpers ----------


def loadViewableNote(actor, noteId, repo):
    """Return the note, or raise NotFound if it's missing OR hidden from actor."""
    note = repo.getNote(noteId)
    if note is None or not canView(actor, note, repo.getShares(noteId)):
        log.info("note not visible: id=%r user=%s", noteId, actor["id"])
        raise NotFound("Note not found.")
    return note


def loadEditableNote(actor, noteId, repo):
    """Like loadViewableNote, but the actor must also be allowed to change it.

    The order matters: hide first, deny second. See the module docstring."""
    note = loadViewableNote(actor, noteId, repo)
    if not canEdit(actor, note):
        log.warning("edit denied: note=%s user=%s", note["id"], actor["id"])
        raise PermissionDenied("Only the owner can do that.")
    return note


# ---------- who a note is from, and why the actor can see it ----------


def accessFor(actor, note, isSharedWithMe):
    """Why this actor can see this note: "owner", "shared", "public" or
    "admin" -- the FIRST that applies, so a note that is both shared and
    public reads as "shared".

    This only describes access the actor already has so a front end can sort
    notes into tabs. It grants nothing: permissions.py still decides who may
    do what. Call it only for a note the actor can view, which is why the
    last case is "admin" -- the only way left to see it is the global role.
    """
    if note["ownerId"] == actor["id"]:
        return "owner"
    if isSharedWithMe:
        return "shared"
    if note["isPublic"]:
        return "public"
    return "admin"


def withContext(actor, noteList, sharedNoteIds, repo):
    """Copies of these notes, each with its `ownerEmail` and `access` added.

    All the owners are looked up in ONE query, not one per note."""
    ownerIds = sorted({note["ownerId"] for note in noteList})
    emails = {profile["id"]: profile["email"] for profile in repo.getProfilesByIds(ownerIds)}
    return [
        {
            **note,
            "ownerEmail": emails.get(note["ownerId"]),
            "access": accessFor(actor, note, note["id"] in sharedNoteIds),
        }
        for note in noteList
    ]


def ownNote(actor, note):
    """A note the actor owns, with the same two extra facts. No lookup needed:
    the owner is the actor."""
    return {**note, "ownerEmail": actor["email"], "access": "owner"}


# ---------- notes ----------


def createNote(actor, fields, repo):
    cleaned = cleanFields(fields, requireTitle=True)
    # The owner is always the logged-in actor -- never something the client sent.
    newNote = {"body": "", "url": None, "isPublic": False, **cleaned}
    created = repo.createNote(actor["id"], newNote)
    log.info("note created: id=%s by user=%s", created["id"], actor["id"])
    return ownNote(actor, created)


def getNote(actor, noteId, repo):
    note = loadViewableNote(actor, noteId, repo)
    sharedNoteIds = {noteId} if actor["id"] in repo.getShares(noteId) else set()
    return withContext(actor, [note], sharedNoteIds, repo)[0]


def listNotes(actor, repo):
    """Every note this actor may see. Filters, never raises: a list request
    isn't asking about one particular note, so there is nothing to deny.

    Note this loads every note and filters in Python, so canView stays the
    single source of truth. That's fine for a learning project; a large
    deployment would push the same rule into a SQL query instead.
    """
    sharedNoteIds = repo.getSharedNoteIds(actor["id"])
    visible = []
    for note in repo.listAllNotes():
        sharedUserIds = [actor["id"]] if note["id"] in sharedNoteIds else []
        if canView(actor, note, sharedUserIds):
            visible.append(note)
    return withContext(actor, visible, sharedNoteIds, repo)


def updateNote(actor, noteId, fields, repo):
    loadEditableNote(actor, noteId, repo)
    cleaned = cleanFields(fields, requireTitle=False)
    if not cleaned:
        raise BadRequest("Nothing to update.")
    updated = repo.updateNote(noteId, cleaned)
    log.info("note updated: id=%s by user=%s fields=%s", noteId, actor["id"], sorted(cleaned))
    return ownNote(actor, updated)


def deleteNote(actor, noteId, repo):
    loadEditableNote(actor, noteId, repo)
    repo.deleteNote(noteId)
    log.info("note deleted: id=%s by user=%s", noteId, actor["id"])


# ---------- sharing ----------


def shareNote(actor, noteId, email, repo):
    """Grant another user view access, addressed by their email."""
    note = loadEditableNote(actor, noteId, repo)

    if not isinstance(email, str) or not email.strip():
        raise BadRequest("email is required.")

    # Tradeoff worth knowing: answering "no user with that email" tells the
    # owner whether an address is registered. Only a logged-in owner can ask,
    # and a share that silently did nothing would be a confusing experience,
    # so this is a deliberate choice rather than an oversight.
    profile = repo.getProfileByEmail(email.strip().lower())
    if profile is None:
        raise BadRequest("No user with that email.")
    if profile["id"] == note["ownerId"]:
        raise BadRequest("You already own this note.")

    repo.addShare(noteId, profile["id"])
    log.info("note shared: id=%s by user=%s with user=%s", noteId, actor["id"], profile["id"])
    return {"noteId": noteId, "userId": profile["id"], "email": profile["email"]}


def listShares(actor, noteId, repo):
    """Who a note is shared with, as [{"userId", "email"}, ...] sorted by email.

    Same two-step as every other single-note function: a note you can't see is
    NotFound, and one you can see but aren't allowed the guest list for
    (canViewShares) is PermissionDenied. Only the id and email are returned --
    a recipient's role stays private.
    """
    note = loadViewableNote(actor, noteId, repo)
    if not canViewShares(actor, note):
        raise PermissionDenied("Only the owner can see who this note is shared with.")

    profiles = repo.getProfilesByIds(repo.getShares(noteId))
    shares = [{"userId": profile["id"], "email": profile["email"]} for profile in profiles]
    return sorted(shares, key=lambda share: share["email"])


def unshareNote(actor, noteId, userId, repo):
    """Revoke a user's view access. Harmless if they never had it."""
    loadEditableNote(actor, noteId, repo)
    repo.removeShare(noteId, userId)
    log.info("note unshare requested: id=%s by user=%s for user=%r", noteId, actor["id"], userId)


# ---------- super-admin ----------


def listAllNotes(actor, repo):
    """Every note in the system. Super-admin only."""
    if actor["role"] != "superAdmin":
        raise PermissionDenied("Only a super-admin can list every note.")
    return withContext(actor, repo.listAllNotes(), repo.getSharedNoteIds(actor["id"]), repo)
