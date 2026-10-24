"""End to end: the real server, real logins, the real Supabase project.

Nothing is faked here. The Flask app runs as its own process on a spare port,
the users sign in with Supabase Auth and send their real access tokens, and
every request really goes over HTTP to the real database.

It also checks that the two layers of security AGREE. The same user asking
about the same note should get the same answer from the Flask API (permissions.py)
and straight from the database (the Row Level Security policies). If someone
edits one layer and forgets the other, test_both_layers_agree fails.

Opt-in, because it needs the network and the three keys in .env. It creates
four throwaway users and deletes them afterwards:

    NOTESHARE_LIVE_TESTS=1 pytest tests/test_e2e_live.py
"""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

import pytest
from dotenv import load_dotenv
from supabase import create_client

pytestmark = pytest.mark.skipif(
    os.environ.get("NOTESHARE_LIVE_TESTS") != "1",
    reason="Live test: set NOTESHARE_LIVE_TESTS=1 to run against Supabase.",
)

PROJECT_DIR = os.path.join(os.path.dirname(__file__), "..")


def freePort():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def server():
    """Run app.py as a real process and wait until it answers."""
    port = freePort()
    process = subprocess.Popen(
        [sys.executable, "-c", f"import app; app.app.run(host='127.0.0.1', port={port})"],
        cwd=PROJECT_DIR,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    baseUrl = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(baseUrl + "/notes", timeout=1)
            except urllib.error.HTTPError:
                break  # any HTTP answer (a 401 here) means the server is up
            except OSError:
                time.sleep(0.2)
        else:
            pytest.fail("The server never started.")
        yield baseUrl
    finally:
        process.terminate()
        process.wait(timeout=5)


@pytest.fixture(scope="module")
def world(server):
    """Four throwaway users with real access tokens: alice, bob, carol, and
    dave (a super-admin)."""
    load_dotenv()
    url = os.environ["Supabase_URL"]
    anonKey = os.environ["Supabase_Anon_Key"]
    service = create_client(url, os.environ["Supabase_Service_Key"])

    run = uuid.uuid4().hex[:8]
    password = "Tmp-" + uuid.uuid4().hex
    users = {}
    for name in ("alice", "bob", "carol", "dave"):
        email = f"ns-e2e-{name}-{run}@example.com"
        created = service.auth.admin.create_user(
            {"email": email, "password": password, "email_confirm": True}
        )
        client = create_client(url, anonKey)
        session = client.auth.sign_in_with_password({"email": email, "password": password}).session
        users[name] = {"id": created.user.id, "email": email, "token": session.access_token, "client": client}

    service.table("profiles").update({"role": "superAdmin"}).eq("id", users["dave"]["id"]).execute()

    yield {"baseUrl": server, "service": service, "users": users, "url": url, "anonKey": anonKey}

    for user in users.values():
        service.auth.admin.delete_user(user["id"])  # cascades to notes and shares


@pytest.fixture(autouse=True)
def cleanNotes(world):
    ownerIds = [user["id"] for user in world["users"].values()]
    world["service"].table("notes").delete().in_("owner_id", ownerIds).execute()


# ---------- helpers ----------


def call(world, method, path, userName=None, body=None, token=None):
    """One real HTTP request. Returns (status code, parsed JSON or None)."""
    headers = {"Content-Type": "application/json"}
    token = token or (world["users"][userName]["token"] if userName else None)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(world["baseUrl"] + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as error:
        raw = error.read()
        return error.code, (json.loads(raw) if raw else None)


def createNote(world, userName, **fields):
    fields.setdefault("title", "Trip ideas")
    status, note = call(world, "POST", "/notes", userName, fields)
    assert status == 201
    return note


def share(world, ownerName, noteId, recipientName):
    return call(world, "POST", f"/notes/{noteId}/shares", ownerName, {"email": world["users"][recipientName]["email"]})


def userId(world, name):
    return world["users"][name]["id"]


# ---------- logging in ----------


def test_the_server_rejects_missing_and_forged_logins(world):
    assert call(world, "GET", "/notes")[0] == 401
    assert call(world, "GET", "/notes", token="not-a-real-token")[0] == 401


def test_a_real_token_is_accepted(world):
    assert call(world, "GET", "/notes", "alice")[0] == 200


def test_me_returns_the_logged_in_user_with_their_role(world):
    status, me = call(world, "GET", "/me", "dave")
    assert status == 200
    assert me == {"id": userId(world, "dave"), "email": world["users"]["dave"]["email"], "role": "superAdmin"}
    assert call(world, "GET", "/me", "alice")[1]["role"] == "user"


def test_notes_say_who_they_are_from_and_why_you_can_see_them(world):
    # The server runs as each user, who can read only their own profile, so
    # this proves the user_emails() database function really supplies the
    # owner's email -- and only for people connected through a note.
    shared = createNote(world, "alice", title="Shared")
    publicNote = createNote(world, "alice", title="Public", isPublic=True)
    createNote(world, "alice", title="Private")
    share(world, "alice", shared["id"], "bob")

    seenByBob = {n["title"]: n for n in call(world, "GET", "/notes", "bob")[1]["notes"]}
    assert {title: n["access"] for title, n in seenByBob.items()} == {"Shared": "shared", "Public": "public"}
    assert all(n["ownerEmail"] == world["users"]["alice"]["email"] for n in seenByBob.values())

    seenByDave = {n["title"]: n["access"] for n in call(world, "GET", "/admin/notes", "dave")[1]["notes"]}
    assert seenByDave["Private"] == "admin"

    # A guest list still shows emails to the owner, even though the owner
    # can't read anyone else's profile directly.
    status, body = call(world, "GET", f"/notes/{shared['id']}/shares", "alice")
    assert status == 200
    assert [entry["email"] for entry in body["shares"]] == [world["users"]["bob"]["email"]]
    assert publicNote["access"] == "owner"


# ---------- the sharing story ----------


def test_the_full_sharing_story(world):
    note = createNote(world, "alice", body="Lisbon in May")
    permalink = f"/notes/{note['id']}"
    assert note["ownerId"] == userId(world, "alice")

    # Before sharing: only the owner and the super-admin can open the link.
    assert call(world, "GET", permalink, "alice")[0] == 200
    assert call(world, "GET", permalink, "bob")[0] == 404
    assert call(world, "GET", permalink, "dave")[0] == 200

    # user1 shares with user2.
    status, shared = share(world, "alice", note["id"], "bob")
    assert status == 201
    assert shared["userId"] == userId(world, "bob")

    # user2 gets in, user3 doesn't, and user2 can't change anything.
    assert call(world, "GET", permalink, "bob")[0] == 200
    assert call(world, "GET", permalink, "carol")[0] == 404
    assert call(world, "PATCH", permalink, "bob", {"title": "Hijacked"})[0] == 403
    assert call(world, "DELETE", permalink, "bob")[0] == 403
    assert call(world, "PATCH", permalink, "dave", {"title": "Moderated"})[0] == 403

    # The guest list: owner and super-admin may read it, the guest may not.
    status, body = call(world, "GET", f"{permalink}/shares", "alice")
    assert status == 200
    assert [entry["userId"] for entry in body["shares"]] == [userId(world, "bob")]
    assert call(world, "GET", f"{permalink}/shares", "dave")[0] == 200
    assert call(world, "GET", f"{permalink}/shares", "bob")[0] == 403
    assert call(world, "GET", f"{permalink}/shares", "carol")[0] == 404

    # The owner edits; the guest sees the new title.
    assert call(world, "PATCH", permalink, "alice", {"title": "Renamed"})[0] == 200
    assert call(world, "GET", permalink, "bob")[1]["title"] == "Renamed"

    # Revoking shuts the door again.
    assert call(world, "DELETE", f"{permalink}/shares/{userId(world, 'bob')}", "alice")[0] == 204
    assert call(world, "GET", permalink, "bob")[0] == 404
    assert call(world, "GET", f"{permalink}/shares", "alice")[1] == {"shares": []}

    # Deleting the note removes it for good.
    assert call(world, "DELETE", permalink, "alice")[0] == 204
    assert call(world, "GET", permalink, "alice")[0] == 404


def test_a_public_note_can_be_read_by_anyone_but_changed_only_by_its_owner(world):
    note = createNote(world, "alice", isPublic=True)
    permalink = f"/notes/{note['id']}"
    assert call(world, "GET", permalink, "carol")[0] == 200
    assert call(world, "PATCH", permalink, "carol", {"title": "Hijacked"})[0] == 403
    assert call(world, "GET", f"{permalink}/shares", "carol")[0] == 403  # visible note, private guest list

    call(world, "PATCH", permalink, "alice", {"isPublic": False})
    assert call(world, "GET", permalink, "carol")[0] == 404


def test_listing_shows_each_user_only_what_they_may_see(world):
    mine = createNote(world, "bob", title="Bob's own")
    sharedWithBob = createNote(world, "alice", title="Shared with Bob")
    share(world, "alice", sharedWithBob["id"], "bob")
    public = createNote(world, "alice", title="Public", isPublic=True)
    hidden = createNote(world, "alice", title="Private to Alice")

    def idsFor(name):
        return {note["id"] for note in call(world, "GET", "/notes", name)[1]["notes"]}

    assert idsFor("bob") == {mine["id"], sharedWithBob["id"], public["id"]}
    assert idsFor("carol") == {public["id"]}
    assert hidden["id"] in idsFor("alice")
    assert hidden["id"] not in idsFor("bob")


def test_only_the_super_admin_can_list_every_note(world):
    note = createNote(world, "alice")
    status, body = call(world, "GET", "/admin/notes", "dave")
    assert status == 200
    assert note["id"] in {entry["id"] for entry in body["notes"]}
    assert call(world, "GET", "/admin/notes", "alice")[0] == 403


def test_bad_input_is_refused_with_a_clear_error(world):
    status, body = call(world, "POST", "/notes", "alice", {"title": "x", "url": "javascript:alert(1)"})
    assert (status, body["error"]["code"]) == (400, "BAD_REQUEST")
    status, body = call(world, "POST", "/notes", "alice", {"title": "x", "ownerId": userId(world, "carol")})
    assert (status, body["error"]["code"]) == (400, "BAD_REQUEST")
    assert call(world, "GET", "/notes/not-a-uuid", "alice")[0] == 404  # junk id: not found, not a crash


# ---------- the two layers agree ----------


def test_both_layers_agree(world):
    """For every user and every kind of note, the Flask API and the database's
    own Row Level Security must give the same answer about who can see it."""
    private = createNote(world, "alice", title="Private")
    shared = createNote(world, "alice", title="Shared with Bob")
    share(world, "alice", shared["id"], "bob")
    public = createNote(world, "alice", title="Public", isPublic=True)
    carolsOwn = createNote(world, "carol", title="Carol's own")
    notes = [private, shared, public, carolsOwn]

    for name in ("alice", "bob", "carol", "dave"):
        client = world["users"][name]["client"]
        seenByDatabase = {row["id"] for row in client.table("notes").select("id").execute().data}
        for note in notes:
            seenByApi = call(world, "GET", f"/notes/{note['id']}", name)[0] == 200
            assert seenByApi == (note["id"] in seenByDatabase), (
                f"{name} and note {note['title']!r}: API says {seenByApi}, "
                f"database says {note['id'] in seenByDatabase}"
            )

    # Editing agrees too: whoever the API lets change a note, the database lets
    # change it, and nobody else.
    for name in ("alice", "bob", "carol", "dave"):
        client = world["users"][name]["client"]
        for note in notes:
            apiAllows = call(world, "PATCH", f"/notes/{note['id']}", name, {"body": f"edited by {name}"})[0] == 200
            databaseAllows = bool(client.table("notes").update({"body": f"db edit by {name}"}).eq("id", note["id"]).execute().data)
            assert apiAllows == databaseAllows, (
                f"{name} editing {note['title']!r}: API says {apiAllows}, database says {databaseAllows}"
            )
