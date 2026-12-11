import logging

import pytest

import app as flaskApp
from test_api import client, createNote, loginAs, repo, shareNote  # noqa: F401


def messages(caplog):
    return [record.getMessage() for record in caplog.records]


def test_each_request_is_logged_with_status_and_user(client, caplog):
    with caplog.at_level(logging.INFO):
        client.get("/me", headers=loginAs("alice"))
    assert any("GET '/me' -> 200" in m and "user=alice" in m for m in messages(caplog))


def test_the_token_and_note_contents_are_never_logged(client, caplog):
    with caplog.at_level(logging.DEBUG):
        createNote(client, "alice", title="Secret title", body="Secret body")
        client.get("/notes?q=secret", headers=loginAs("alice"))
    text = "\n".join(messages(caplog))
    assert "token-alice" not in text
    assert "Secret" not in text
    assert "q=secret" not in text


def test_a_rejected_login_is_logged_as_a_warning(client, caplog):
    with caplog.at_level(logging.INFO):
        client.get("/notes")
    assert any(r.levelno == logging.WARNING and "unauthenticated" in r.getMessage() for r in caplog.records)
    assert any("GET '/notes' -> 401" in m and "user=-" in m for m in messages(caplog))


def test_note_changes_are_logged(client, caplog):
    with caplog.at_level(logging.INFO):
        note = createNote(client, "alice")
        shareNote(client, "alice", note["id"], "bob@example.com")
        client.delete(f"/notes/{note['id']}", headers=loginAs("alice"))
    text = "\n".join(messages(caplog))
    assert "note created" in text
    assert "note shared" in text
    assert "note deleted" in text


def test_a_denied_edit_is_logged_as_a_warning(client, caplog):
    note = createNote(client, "alice", isPublic=True)
    with caplog.at_level(logging.INFO):
        response = client.delete(f"/notes/{note['id']}", headers=loginAs("bob"))
    assert response.status_code == 403
    assert any(r.levelno == logging.WARNING and "edit denied" in r.getMessage() for r in caplog.records)


def test_an_unexpected_error_is_logged_with_a_traceback_and_hides_details(client, monkeypatch, caplog):
    def boom(*args, **kwargs):
        raise RuntimeError("database exploded")

    monkeypatch.setattr(flaskApp.notes, "listNotes", boom)
    with caplog.at_level(logging.INFO):
        response = client.get("/notes", headers=loginAs("alice"))
    assert response.status_code == 500
    assert response.get_json()["error"]["code"] == "INTERNAL"
    assert "exploded" not in response.get_data(as_text=True)
    assert any(r.exc_info and "exploded" in str(r.exc_info[1]) for r in caplog.records)


def test_unknown_routes_still_404_rather_than_500(client):
    assert client.get("/nope").status_code == 404


def test_newlines_in_a_path_cannot_forge_log_lines(client, caplog):
    with caplog.at_level(logging.INFO):
        client.get("/notes/x%0AFAKE%20LINE", headers=loginAs("alice"))
    assert all("\n" not in m for m in messages(caplog))


def test_a_bad_log_level_falls_back_to_info(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "verbose")
    monkeypatch.setattr(logging, "basicConfig", lambda **kw: kw.get("level") == logging.INFO or pytest.fail(kw))
    flaskApp.configureLogging()
