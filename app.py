"""Flask JSON API for NoteShare.

Like Wordle's app.py, this file is intentionally thin: every route works out
who is asking, hands the request to notes.py, and serializes the result.
The interesting rules -- who may see or change a note -- live in
permissions.py, and notes.py enforces them.

Every route needs "Authorization: Bearer <token>", where the token is the
access token Supabase Auth gave the user when they logged in. The front end
will do the logging in; this backend only checks tokens.

Run:  python3 app.py        -> API on http://127.0.0.1:5001
"""

from flask import Flask, jsonify, request

import auth
import notes
import repository

PORT = 5001  # 5000 is taken by macOS's AirPlay Receiver, and by the other mini-projects

app = Flask(__name__)


class ApiError(Exception):
    """Any error a route wants to turn directly into an HTTP response."""

    def __init__(self, code, message, status):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


# How each of notes.py's exceptions becomes an HTTP response. Keeping this
# table here (rather than inside notes.py) is what lets notes.py stay plain
# Python with no knowledge of HTTP at all.
NOTE_ERROR_RESPONSES = {
    notes.BadRequest: ("BAD_REQUEST", 400),
    notes.PermissionDenied: ("PERMISSION_DENIED", 403),
    notes.NotFound: ("NOT_FOUND", 404),
}


@app.errorhandler(ApiError)
def handleApiError(error):
    return jsonify({"error": {"code": error.code, "message": error.message}}), error.status


@app.errorhandler(notes.NoteError)
def handleNoteError(error):
    code, status = NOTE_ERROR_RESPONSES[type(error)]
    return jsonify({"error": {"code": code, "message": str(error)}}), status


# The real database connection is built the first time a request needs it,
# not when this file is imported -- so importing app.py (as the tests do)
# doesn't need a .env file. Tests replace this function with one that
# returns a FakeRepository.
_repo = None


def getRepo():
    global _repo
    if _repo is None:
        _repo = repository.makeRepository()
    return _repo


def requireActor(repo):
    """The logged-in user making this request, or a 401."""
    token = auth.parseBearerToken(request.headers.get("Authorization"))
    actor = auth.resolveActor(token, repo) if token else None
    if actor is None:
        raise ApiError("UNAUTHORIZED", "Log in to continue.", 401)
    return actor


@app.post("/notes")
def postNote():
    repo = getRepo()
    actor = requireActor(repo)
    # No "or {}" here: a missing or non-JSON body should be a 400 from
    # notes.createNote, not silently treated as an empty note.
    note = notes.createNote(actor, request.get_json(silent=True), repo)
    return jsonify(note), 201


@app.get("/notes")
def getNotes():
    repo = getRepo()
    actor = requireActor(repo)
    return jsonify({"notes": notes.listNotes(actor, repo)})


@app.get("/notes/<noteId>")
def getNote(noteId):
    repo = getRepo()
    actor = requireActor(repo)
    return jsonify(notes.getNote(actor, noteId, repo))


@app.patch("/notes/<noteId>")
def patchNote(noteId):
    repo = getRepo()
    actor = requireActor(repo)
    return jsonify(notes.updateNote(actor, noteId, request.get_json(silent=True), repo))


@app.delete("/notes/<noteId>")
def deleteNote(noteId):
    repo = getRepo()
    actor = requireActor(repo)
    notes.deleteNote(actor, noteId, repo)
    return "", 204


@app.get("/notes/<noteId>/shares")
def getShares(noteId):
    repo = getRepo()
    actor = requireActor(repo)
    return jsonify({"shares": notes.listShares(actor, noteId, repo)})


@app.post("/notes/<noteId>/shares")
def postShare(noteId):
    repo = getRepo()
    actor = requireActor(repo)
    body = request.get_json(silent=True)
    email = body.get("email") if isinstance(body, dict) else None
    return jsonify(notes.shareNote(actor, noteId, email, repo)), 201


@app.delete("/notes/<noteId>/shares/<userId>")
def deleteShare(noteId, userId):
    repo = getRepo()
    actor = requireActor(repo)
    notes.unshareNote(actor, noteId, userId, repo)
    return "", 204


@app.get("/admin/notes")
def getAllNotes():
    repo = getRepo()
    actor = requireActor(repo)
    return jsonify({"notes": notes.listAllNotes(actor, repo)})


if __name__ == "__main__":
    # debug is off (unlike the other mini-projects): this process holds the
    # Supabase service key, and Flask's debugger can run code in the browser.
    app.run(host="127.0.0.1", port=PORT, debug=False)
