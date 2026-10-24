import pytest

import app as flaskApp
from fake_repository import FakeRepository


# The whole stack runs for real -- token check, permissions, service layer,
# Flask -- and only the database is swapped for FakeRepository. "Logging in"
# as someone is just sending "Authorization: Bearer token-<their id>".
@pytest.fixture
def repo(monkeypatch):
    repo = FakeRepository()
    repo.addProfile("alice", "alice@example.com")
    repo.addProfile("bob", "bob@example.com")
    repo.addProfile("carol", "carol@example.com")
    repo.addProfile("dave", "dave@example.com", role="superAdmin")
    # The real getRepo builds a repository signed in as the token's owner;
    # the fake ignores the token and always hands back the same repository.
    monkeypatch.setattr(flaskApp, "getRepo", lambda token: repo)
    return repo


@pytest.fixture
def client(repo):
    flaskApp.app.config["TESTING"] = True
    return flaskApp.app.test_client()


def loginAs(userId):
    return {"Authorization": f"Bearer token-{userId}"}


def createNote(client, userId, **fields):
    """Create a note as this user and return its JSON."""
    fields.setdefault("title", "Trip ideas")
    response = client.post("/notes", json=fields, headers=loginAs(userId))
    assert response.status_code == 201
    return response.get_json()


def shareNote(client, ownerId, noteId, email):
    return client.post(f"/notes/{noteId}/shares", json={"email": email}, headers=loginAs(ownerId))


def errorCode(response):
    return response.get_json()["error"]["code"]


# ---------- GET /me ----------


def test_me_returns_the_logged_in_users_id_email_and_role(client):
    response = client.get("/me", headers=loginAs("dave"))
    assert response.status_code == 200
    assert response.get_json() == {"id": "dave", "email": "dave@example.com", "role": "superAdmin"}


def test_me_requires_a_login(client):
    response = client.get("/me")
    assert response.status_code == 401
    assert errorCode(response) == "UNAUTHORIZED"


# ---------- notes carry their owner and why you can see them ----------


def test_note_responses_include_owner_email_and_access(client):
    note = createNote(client, "alice", isPublic=True)
    assert (note["ownerEmail"], note["access"]) == ("alice@example.com", "owner")
    asCarol = client.get(f"/notes/{note['id']}", headers=loginAs("carol")).get_json()
    assert (asCarol["ownerEmail"], asCarol["access"]) == ("alice@example.com", "public")
    listed = client.get("/notes", headers=loginAs("carol")).get_json()["notes"]
    assert [(n["id"], n["access"]) for n in listed] == [(note["id"], "public")]


# ---------- logging in ----------


def test_each_request_builds_its_repository_from_that_requests_token(client, monkeypatch, repo):
    # The API no longer holds a master key: every request talks to the
    # database as the person who made it, so it must be given their token.
    tokens = []

    def recordingGetRepo(token):
        tokens.append(token)
        return repo

    monkeypatch.setattr(flaskApp, "getRepo", recordingGetRepo)
    client.get("/notes", headers=loginAs("alice"))
    client.get("/notes", headers=loginAs("bob"))
    assert tokens == ["token-alice", "token-bob"]


def test_a_request_with_no_token_never_builds_a_repository(client, monkeypatch):
    def explodingGetRepo(token):
        raise AssertionError("No token, so there is no one to act as.")

    monkeypatch.setattr(flaskApp, "getRepo", explodingGetRepo)
    assert client.get("/notes").status_code == 401


def test_request_with_no_token_gets_401(client):
    response = client.get("/notes")
    assert response.status_code == 401
    assert errorCode(response) == "UNAUTHORIZED"


def test_request_with_an_unknown_token_gets_401(client):
    response = client.get("/notes", headers={"Authorization": "Bearer not-a-real-token"})
    assert response.status_code == 401
    assert errorCode(response) == "UNAUTHORIZED"


def test_request_with_a_non_bearer_header_gets_401(client):
    response = client.get("/notes", headers={"Authorization": "Basic token-alice"})
    assert response.status_code == 401


def test_every_route_requires_a_login(client):
    assert client.post("/notes", json={"title": "x"}).status_code == 401
    assert client.get("/notes/n1").status_code == 401
    assert client.patch("/notes/n1", json={"title": "x"}).status_code == 401
    assert client.delete("/notes/n1").status_code == 401
    assert client.post("/notes/n1/shares", json={"email": "a@b.com"}).status_code == 401
    assert client.delete("/notes/n1/shares/bob").status_code == 401
    assert client.get("/admin/notes").status_code == 401


# ---------- POST /notes ----------


def test_post_note_creates_a_note_owned_by_the_logged_in_user(client):
    response = client.post("/notes", json={"title": "Trip ideas"}, headers=loginAs("alice"))
    assert response.status_code == 201
    note = response.get_json()
    assert note["ownerId"] == "alice"
    assert note["title"] == "Trip ideas"
    assert note["isPublic"] is False


def test_post_note_without_a_title_gets_400(client):
    response = client.post("/notes", json={"body": "no title"}, headers=loginAs("alice"))
    assert response.status_code == 400
    assert errorCode(response) == "BAD_REQUEST"


def test_post_note_with_a_body_that_is_not_json_gets_400(client):
    response = client.post("/notes", data="not json", headers=loginAs("alice"))
    assert response.status_code == 400
    assert errorCode(response) == "BAD_REQUEST"


def test_post_note_cannot_choose_its_owner(client):
    response = client.post("/notes", json={"title": "x", "ownerId": "carol"}, headers=loginAs("alice"))
    assert response.status_code == 400
    assert errorCode(response) == "BAD_REQUEST"


# ---------- GET /notes ----------


def test_get_notes_lists_only_notes_the_user_may_see(client):
    mine = createNote(client, "bob", title="Bob's own")
    shared = createNote(client, "alice", title="Shared with Bob")
    shareNote(client, "alice", shared["id"], "bob@example.com")
    public = createNote(client, "alice", title="Public", isPublic=True)
    createNote(client, "alice", title="Private to Alice")

    response = client.get("/notes", headers=loginAs("bob"))
    assert response.status_code == 200
    ids = {note["id"] for note in response.get_json()["notes"]}
    assert ids == {mine["id"], shared["id"], public["id"]}


# ---------- GET /notes/<id>  (the permalink) ----------


def test_shared_user_gets_the_note_from_its_permalink(client):
    note = createNote(client, "alice")
    shareNote(client, "alice", note["id"], "bob@example.com")
    response = client.get(f"/notes/{note['id']}", headers=loginAs("bob"))
    assert response.status_code == 200
    assert response.get_json()["id"] == note["id"]


def test_unauthorized_user_gets_404_from_the_same_permalink(client):
    # Not 403: a hidden note must look exactly like one that doesn't exist.
    note = createNote(client, "alice")
    response = client.get(f"/notes/{note['id']}", headers=loginAs("carol"))
    assert response.status_code == 404
    assert errorCode(response) == "NOT_FOUND"


def test_a_hidden_note_and_a_missing_note_give_identical_responses(client):
    note = createNote(client, "alice")
    hidden = client.get(f"/notes/{note['id']}", headers=loginAs("carol"))
    missing = client.get("/notes/no-such-note", headers=loginAs("carol"))
    assert hidden.status_code == missing.status_code == 404
    assert hidden.get_json() == missing.get_json()


def test_super_admin_can_read_someone_elses_private_note(client):
    note = createNote(client, "alice")
    response = client.get(f"/notes/{note['id']}", headers=loginAs("dave"))
    assert response.status_code == 200


# ---------- PATCH /notes/<id> ----------


def test_owner_can_patch_their_note(client):
    note = createNote(client, "alice")
    response = client.patch(f"/notes/{note['id']}", json={"title": "New title"}, headers=loginAs("alice"))
    assert response.status_code == 200
    assert response.get_json()["title"] == "New title"


def test_shared_user_patching_the_note_gets_403(client):
    # Bob can see it, so "not yours to change" is safe to say out loud.
    note = createNote(client, "alice")
    shareNote(client, "alice", note["id"], "bob@example.com")
    response = client.patch(f"/notes/{note['id']}", json={"title": "Hijacked"}, headers=loginAs("bob"))
    assert response.status_code == 403
    assert errorCode(response) == "PERMISSION_DENIED"


def test_stranger_patching_a_private_note_gets_404(client):
    note = createNote(client, "alice")
    response = client.patch(f"/notes/{note['id']}", json={"title": "Hijacked"}, headers=loginAs("carol"))
    assert response.status_code == 404


def test_super_admin_patching_someone_elses_note_gets_403(client):
    note = createNote(client, "alice")
    response = client.patch(f"/notes/{note['id']}", json={"title": "Moderated"}, headers=loginAs("dave"))
    assert response.status_code == 403


def test_patch_with_an_invalid_field_gets_400(client):
    note = createNote(client, "alice")
    response = client.patch(f"/notes/{note['id']}", json={"isPublic": "yes"}, headers=loginAs("alice"))
    assert response.status_code == 400


# ---------- DELETE /notes/<id> ----------


def test_owner_can_delete_their_note(client):
    note = createNote(client, "alice")
    response = client.delete(f"/notes/{note['id']}", headers=loginAs("alice"))
    assert response.status_code == 204
    assert client.get(f"/notes/{note['id']}", headers=loginAs("alice")).status_code == 404


def test_shared_user_deleting_the_note_gets_403(client):
    note = createNote(client, "alice")
    shareNote(client, "alice", note["id"], "bob@example.com")
    assert client.delete(f"/notes/{note['id']}", headers=loginAs("bob")).status_code == 403
    assert client.get(f"/notes/{note['id']}", headers=loginAs("alice")).status_code == 200


def test_stranger_deleting_a_private_note_gets_404(client):
    note = createNote(client, "alice")
    assert client.delete(f"/notes/{note['id']}", headers=loginAs("carol")).status_code == 404


# ---------- sharing ----------


def test_owner_can_share_a_note_by_email(client):
    note = createNote(client, "alice")
    response = shareNote(client, "alice", note["id"], "bob@example.com")
    assert response.status_code == 201
    assert response.get_json() == {"noteId": note["id"], "userId": "bob", "email": "bob@example.com"}


def test_sharing_with_an_unregistered_email_gets_400(client):
    note = createNote(client, "alice")
    response = shareNote(client, "alice", note["id"], "nobody@example.com")
    assert response.status_code == 400
    assert errorCode(response) == "BAD_REQUEST"


def test_sharing_without_an_email_gets_400(client):
    note = createNote(client, "alice")
    response = client.post(f"/notes/{note['id']}/shares", json={}, headers=loginAs("alice"))
    assert response.status_code == 400


def test_shared_user_sharing_the_note_onward_gets_403(client):
    note = createNote(client, "alice")
    shareNote(client, "alice", note["id"], "bob@example.com")
    assert shareNote(client, "bob", note["id"], "carol@example.com").status_code == 403


def test_stranger_sharing_a_private_note_gets_404(client):
    note = createNote(client, "alice")
    assert shareNote(client, "carol", note["id"], "carol@example.com").status_code == 404


def test_owner_can_revoke_a_share(client):
    note = createNote(client, "alice")
    shareNote(client, "alice", note["id"], "bob@example.com")
    response = client.delete(f"/notes/{note['id']}/shares/bob", headers=loginAs("alice"))
    assert response.status_code == 204
    assert client.get(f"/notes/{note['id']}", headers=loginAs("bob")).status_code == 404


def test_shared_user_cannot_revoke_a_share(client):
    note = createNote(client, "alice")
    shareNote(client, "alice", note["id"], "bob@example.com")
    assert client.delete(f"/notes/{note['id']}/shares/bob", headers=loginAs("bob")).status_code == 403


# ---------- GET /notes/<id>/shares ----------


def test_owner_can_list_who_a_note_is_shared_with(client):
    note = createNote(client, "alice")
    shareNote(client, "alice", note["id"], "carol@example.com")
    shareNote(client, "alice", note["id"], "bob@example.com")
    response = client.get(f"/notes/{note['id']}/shares", headers=loginAs("alice"))
    assert response.status_code == 200
    assert response.get_json() == {
        "shares": [
            {"userId": "bob", "email": "bob@example.com"},
            {"userId": "carol", "email": "carol@example.com"},
        ]
    }


def test_a_revoked_share_disappears_from_the_list(client):
    note = createNote(client, "alice")
    shareNote(client, "alice", note["id"], "bob@example.com")
    client.delete(f"/notes/{note['id']}/shares/bob", headers=loginAs("alice"))
    response = client.get(f"/notes/{note['id']}/shares", headers=loginAs("alice"))
    assert response.get_json() == {"shares": []}


def test_shared_user_listing_the_shares_gets_403(client):
    note = createNote(client, "alice")
    shareNote(client, "alice", note["id"], "bob@example.com")
    response = client.get(f"/notes/{note['id']}/shares", headers=loginAs("bob"))
    assert response.status_code == 403
    assert errorCode(response) == "PERMISSION_DENIED"


def test_stranger_listing_the_shares_of_a_private_note_gets_404(client):
    note = createNote(client, "alice")
    response = client.get(f"/notes/{note['id']}/shares", headers=loginAs("carol"))
    assert response.status_code == 404


def test_super_admin_can_list_the_shares_of_any_note(client):
    note = createNote(client, "alice")
    shareNote(client, "alice", note["id"], "bob@example.com")
    response = client.get(f"/notes/{note['id']}/shares", headers=loginAs("dave"))
    assert response.status_code == 200
    assert [share["userId"] for share in response.get_json()["shares"]] == ["bob"]


def test_listing_shares_requires_a_login(client):
    assert client.get("/notes/n1/shares").status_code == 401


# ---------- GET /admin/notes ----------


def test_super_admin_can_list_every_note(client):
    first = createNote(client, "alice", title="Alice private")
    second = createNote(client, "bob", title="Bob private")
    response = client.get("/admin/notes", headers=loginAs("dave"))
    assert response.status_code == 200
    ids = {note["id"] for note in response.get_json()["notes"]}
    assert ids == {first["id"], second["id"]}


def test_regular_user_listing_every_note_gets_403(client):
    response = client.get("/admin/notes", headers=loginAs("alice"))
    assert response.status_code == 403
    assert errorCode(response) == "PERMISSION_DENIED"


# ---------- the whole story, end to end ----------


def test_the_full_sharing_scenario(client):
    """user1 shares with user2; user2 opens the link and gets in; user3 opens
    the same link and doesn't; revoking user2 closes the door again."""
    note = createNote(client, "alice", title="Trip ideas", body="Lisbon in May")
    permalink = f"/notes/{note['id']}"

    # Before sharing, nobody but the owner (and the super-admin) can open it.
    assert client.get(permalink, headers=loginAs("alice")).status_code == 200
    assert client.get(permalink, headers=loginAs("bob")).status_code == 404
    assert client.get(permalink, headers=loginAs("dave")).status_code == 200

    shareNote(client, "alice", note["id"], "bob@example.com")

    assert client.get(permalink, headers=loginAs("bob")).status_code == 200  # user2 gets in
    assert client.get(permalink, headers=loginAs("carol")).status_code == 404  # user3 doesn't
    assert client.patch(permalink, json={"body": "x"}, headers=loginAs("bob")).status_code == 403

    client.delete(f"{permalink}/shares/bob", headers=loginAs("alice"))

    assert client.get(permalink, headers=loginAs("bob")).status_code == 404  # door closed again
