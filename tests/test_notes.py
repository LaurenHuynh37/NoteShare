import pytest

import notes
from fake_repository import FakeRepository


# The cast, matching the scenario in the README: Alice owns notes, Bob is
# someone she shares with, Carol is a stranger, Dave is a super-admin.
def makeRepo():
    repo = FakeRepository()
    repo.addProfile("alice", "alice@example.com")
    repo.addProfile("bob", "bob@example.com")
    repo.addProfile("carol", "carol@example.com")
    repo.addProfile("dave", "dave@example.com", role="superAdmin")
    return repo


def makeActor(repo, userId):
    # Built from the stored profile, the same way auth.py will build it.
    return dict(repo.profiles[userId])


def makeAliceNote(repo, **fields):
    """A note owned by Alice. Private unless a test says otherwise."""
    fields.setdefault("title", "Trip ideas")
    return notes.createNote(makeActor(repo, "alice"), fields, repo)


# ---------- createNote ----------


def test_create_note_is_owned_by_the_actor_and_private_by_default():
    repo = makeRepo()
    note = makeAliceNote(repo, title="Trip ideas")
    assert note["ownerId"] == "alice"
    assert note["title"] == "Trip ideas"
    assert note["isPublic"] is False
    assert note["body"] == ""
    assert note["url"] is None


def test_create_note_accepts_body_url_and_public_flag():
    repo = makeRepo()
    note = makeAliceNote(repo, body="Look at this", url="https://example.com", isPublic=True)
    assert note["body"] == "Look at this"
    assert note["url"] == "https://example.com"
    assert note["isPublic"] is True


def test_create_note_trims_whitespace_around_the_title():
    repo = makeRepo()
    assert makeAliceNote(repo, title="  Trip ideas  ")["title"] == "Trip ideas"


def test_create_note_rejects_a_missing_title():
    repo = makeRepo()
    with pytest.raises(notes.BadRequest):
        notes.createNote(makeActor(repo, "alice"), {"body": "no title"}, repo)


def test_create_note_rejects_a_blank_title():
    repo = makeRepo()
    with pytest.raises(notes.BadRequest):
        makeAliceNote(repo, title="   ")


def test_create_note_rejects_a_title_that_is_not_a_string():
    repo = makeRepo()
    with pytest.raises(notes.BadRequest):
        makeAliceNote(repo, title=42)


def test_create_note_rejects_a_title_over_the_length_limit():
    repo = makeRepo()
    with pytest.raises(notes.BadRequest):
        makeAliceNote(repo, title="x" * (notes.MAX_TITLE_LENGTH + 1))


def test_create_note_rejects_a_body_over_the_length_limit():
    repo = makeRepo()
    with pytest.raises(notes.BadRequest):
        makeAliceNote(repo, body="x" * (notes.MAX_BODY_LENGTH + 1))


def test_create_note_rejects_a_public_flag_that_is_not_a_boolean():
    repo = makeRepo()
    # "false" is a truthy string -- accepting it would publish the note.
    with pytest.raises(notes.BadRequest):
        makeAliceNote(repo, isPublic="false")


def test_create_note_rejects_a_javascript_url():
    repo = makeRepo()
    # A stored javascript: URL would run script once a front end renders it as a link.
    with pytest.raises(notes.BadRequest):
        makeAliceNote(repo, url="javascript:alert(1)")


def test_create_note_rejects_a_url_that_is_not_http_or_https():
    repo = makeRepo()
    with pytest.raises(notes.BadRequest):
        makeAliceNote(repo, url="ftp://example.com/file")


def test_create_note_rejects_an_unknown_field_such_as_owner_id():
    repo = makeRepo()
    # The owner is always the logged-in actor; a client must not be able to pick it.
    with pytest.raises(notes.BadRequest):
        makeAliceNote(repo, ownerId="carol")


# ---------- getNote ----------


def test_owner_can_get_their_own_note():
    repo = makeRepo()
    note = makeAliceNote(repo)
    assert notes.getNote(makeActor(repo, "alice"), note["id"], repo)["id"] == note["id"]


def test_shared_user_can_get_the_note_from_its_permalink():
    repo = makeRepo()
    note = makeAliceNote(repo)
    notes.shareNote(makeActor(repo, "alice"), note["id"], "bob@example.com", repo)
    assert notes.getNote(makeActor(repo, "bob"), note["id"], repo)["id"] == note["id"]


def test_stranger_cannot_get_a_private_note_and_it_looks_like_it_does_not_exist():
    repo = makeRepo()
    note = makeAliceNote(repo)
    with pytest.raises(notes.NotFound):
        notes.getNote(makeActor(repo, "carol"), note["id"], repo)


def test_asking_for_a_missing_note_raises_the_same_error_as_a_hidden_one():
    # If these differed, the difference would reveal which ids are real.
    repo = makeRepo()
    with pytest.raises(notes.NotFound):
        notes.getNote(makeActor(repo, "carol"), "no-such-note", repo)


def test_any_user_can_get_a_public_note():
    repo = makeRepo()
    note = makeAliceNote(repo, isPublic=True)
    assert notes.getNote(makeActor(repo, "carol"), note["id"], repo)["id"] == note["id"]


def test_super_admin_can_get_a_private_note_they_do_not_own():
    repo = makeRepo()
    note = makeAliceNote(repo)
    assert notes.getNote(makeActor(repo, "dave"), note["id"], repo)["id"] == note["id"]


# ---------- listNotes ----------


def test_list_notes_returns_owned_shared_and_public_notes_only():
    repo = makeRepo()
    bob = makeActor(repo, "bob")
    ownNote = notes.createNote(bob, {"title": "Bob's own"}, repo)
    sharedNote = makeAliceNote(repo, title="Shared with Bob")
    notes.shareNote(makeActor(repo, "alice"), sharedNote["id"], "bob@example.com", repo)
    publicNote = makeAliceNote(repo, title="Public", isPublic=True)
    makeAliceNote(repo, title="Alice private, not shared")

    visibleIds = {note["id"] for note in notes.listNotes(bob, repo)}
    assert visibleIds == {ownNote["id"], sharedNote["id"], publicNote["id"]}


def test_list_notes_for_a_stranger_excludes_private_notes():
    repo = makeRepo()
    makeAliceNote(repo)
    assert notes.listNotes(makeActor(repo, "carol"), repo) == []


def test_list_notes_never_raises_when_there_is_nothing_to_show():
    repo = makeRepo()
    assert notes.listNotes(makeActor(repo, "carol"), repo) == []


def test_list_notes_for_a_super_admin_includes_everyones_private_notes():
    repo = makeRepo()
    note = makeAliceNote(repo)
    visibleIds = {n["id"] for n in notes.listNotes(makeActor(repo, "dave"), repo)}
    assert note["id"] in visibleIds


# ---------- updateNote ----------


def test_owner_can_update_their_own_note():
    repo = makeRepo()
    note = makeAliceNote(repo)
    updated = notes.updateNote(makeActor(repo, "alice"), note["id"], {"title": "New title"}, repo)
    assert updated["title"] == "New title"
    assert notes.getNote(makeActor(repo, "alice"), note["id"], repo)["title"] == "New title"


def test_owner_can_make_a_note_public_by_updating_it():
    repo = makeRepo()
    note = makeAliceNote(repo)
    updated = notes.updateNote(makeActor(repo, "alice"), note["id"], {"isPublic": True}, repo)
    assert updated["isPublic"] is True


def test_shared_user_updating_the_note_is_denied_not_hidden():
    # Bob was shown the note, so "you can't change it" leaks nothing: 403, not 404.
    repo = makeRepo()
    note = makeAliceNote(repo)
    notes.shareNote(makeActor(repo, "alice"), note["id"], "bob@example.com", repo)
    with pytest.raises(notes.PermissionDenied):
        notes.updateNote(makeActor(repo, "bob"), note["id"], {"title": "Hijacked"}, repo)
    assert repo.getNote(note["id"])["title"] == "Trip ideas"


def test_stranger_updating_a_private_note_gets_not_found():
    repo = makeRepo()
    note = makeAliceNote(repo)
    with pytest.raises(notes.NotFound):
        notes.updateNote(makeActor(repo, "carol"), note["id"], {"title": "Hijacked"}, repo)


def test_stranger_updating_a_public_note_is_denied_not_hidden():
    # Public notes are visible to everyone, so the honest answer is 403.
    repo = makeRepo()
    note = makeAliceNote(repo, isPublic=True)
    with pytest.raises(notes.PermissionDenied):
        notes.updateNote(makeActor(repo, "carol"), note["id"], {"title": "Hijacked"}, repo)


def test_super_admin_cannot_update_someone_elses_note():
    repo = makeRepo()
    note = makeAliceNote(repo)
    with pytest.raises(notes.PermissionDenied):
        notes.updateNote(makeActor(repo, "dave"), note["id"], {"title": "Moderated"}, repo)


def test_updating_a_missing_note_gets_not_found():
    repo = makeRepo()
    with pytest.raises(notes.NotFound):
        notes.updateNote(makeActor(repo, "alice"), "no-such-note", {"title": "x"}, repo)


def test_update_rejects_an_empty_change():
    repo = makeRepo()
    note = makeAliceNote(repo)
    with pytest.raises(notes.BadRequest):
        notes.updateNote(makeActor(repo, "alice"), note["id"], {}, repo)


def test_update_rejects_changing_the_owner():
    repo = makeRepo()
    note = makeAliceNote(repo)
    with pytest.raises(notes.BadRequest):
        notes.updateNote(makeActor(repo, "alice"), note["id"], {"ownerId": "carol"}, repo)
    assert repo.getNote(note["id"])["ownerId"] == "alice"


def test_update_applies_the_same_validation_as_create():
    repo = makeRepo()
    note = makeAliceNote(repo)
    with pytest.raises(notes.BadRequest):
        notes.updateNote(makeActor(repo, "alice"), note["id"], {"title": "   "}, repo)
    with pytest.raises(notes.BadRequest):
        notes.updateNote(makeActor(repo, "alice"), note["id"], {"url": "javascript:alert(1)"}, repo)


def test_update_can_clear_the_url_by_setting_it_to_none():
    repo = makeRepo()
    note = makeAliceNote(repo, url="https://example.com")
    updated = notes.updateNote(makeActor(repo, "alice"), note["id"], {"url": None}, repo)
    assert updated["url"] is None


# ---------- deleteNote ----------


def test_owner_can_delete_their_own_note():
    repo = makeRepo()
    note = makeAliceNote(repo)
    notes.deleteNote(makeActor(repo, "alice"), note["id"], repo)
    with pytest.raises(notes.NotFound):
        notes.getNote(makeActor(repo, "alice"), note["id"], repo)


def test_shared_user_deleting_the_note_is_denied_and_the_note_survives():
    repo = makeRepo()
    note = makeAliceNote(repo)
    notes.shareNote(makeActor(repo, "alice"), note["id"], "bob@example.com", repo)
    with pytest.raises(notes.PermissionDenied):
        notes.deleteNote(makeActor(repo, "bob"), note["id"], repo)
    assert repo.getNote(note["id"]) is not None


def test_stranger_deleting_a_private_note_gets_not_found_and_the_note_survives():
    repo = makeRepo()
    note = makeAliceNote(repo)
    with pytest.raises(notes.NotFound):
        notes.deleteNote(makeActor(repo, "carol"), note["id"], repo)
    assert repo.getNote(note["id"]) is not None


def test_super_admin_cannot_delete_someone_elses_note():
    repo = makeRepo()
    note = makeAliceNote(repo)
    with pytest.raises(notes.PermissionDenied):
        notes.deleteNote(makeActor(repo, "dave"), note["id"], repo)
    assert repo.getNote(note["id"]) is not None


# ---------- shareNote ----------


def test_owner_can_share_a_note_by_email():
    repo = makeRepo()
    note = makeAliceNote(repo)
    result = notes.shareNote(makeActor(repo, "alice"), note["id"], "bob@example.com", repo)
    assert result == {"noteId": note["id"], "userId": "bob", "email": "bob@example.com"}
    assert repo.getShares(note["id"]) == ["bob"]


def test_sharing_the_same_note_with_the_same_person_twice_is_harmless():
    repo = makeRepo()
    note = makeAliceNote(repo)
    notes.shareNote(makeActor(repo, "alice"), note["id"], "bob@example.com", repo)
    notes.shareNote(makeActor(repo, "alice"), note["id"], "bob@example.com", repo)
    assert repo.getShares(note["id"]) == ["bob"]


def test_shared_user_cannot_share_the_note_onward():
    repo = makeRepo()
    note = makeAliceNote(repo)
    notes.shareNote(makeActor(repo, "alice"), note["id"], "bob@example.com", repo)
    with pytest.raises(notes.PermissionDenied):
        notes.shareNote(makeActor(repo, "bob"), note["id"], "carol@example.com", repo)
    assert repo.getShares(note["id"]) == ["bob"]


def test_stranger_sharing_a_private_note_gets_not_found():
    repo = makeRepo()
    note = makeAliceNote(repo)
    with pytest.raises(notes.NotFound):
        notes.shareNote(makeActor(repo, "carol"), note["id"], "carol@example.com", repo)
    assert repo.getShares(note["id"]) == []


def test_sharing_with_an_email_nobody_signed_up_with_is_a_bad_request():
    repo = makeRepo()
    note = makeAliceNote(repo)
    with pytest.raises(notes.BadRequest):
        notes.shareNote(makeActor(repo, "alice"), note["id"], "nobody@example.com", repo)


def test_sharing_a_note_with_its_own_owner_is_a_bad_request():
    repo = makeRepo()
    note = makeAliceNote(repo)
    with pytest.raises(notes.BadRequest):
        notes.shareNote(makeActor(repo, "alice"), note["id"], "alice@example.com", repo)


def test_sharing_requires_an_email_string():
    repo = makeRepo()
    note = makeAliceNote(repo)
    with pytest.raises(notes.BadRequest):
        notes.shareNote(makeActor(repo, "alice"), note["id"], None, repo)


# ---------- unshareNote ----------


def test_owner_can_revoke_access_and_the_user_can_no_longer_see_the_note():
    repo = makeRepo()
    note = makeAliceNote(repo)
    notes.shareNote(makeActor(repo, "alice"), note["id"], "bob@example.com", repo)
    notes.unshareNote(makeActor(repo, "alice"), note["id"], "bob", repo)
    with pytest.raises(notes.NotFound):
        notes.getNote(makeActor(repo, "bob"), note["id"], repo)


def test_revoking_access_that_was_never_granted_is_harmless():
    repo = makeRepo()
    note = makeAliceNote(repo)
    notes.unshareNote(makeActor(repo, "alice"), note["id"], "bob", repo)
    assert repo.getShares(note["id"]) == []


def test_shared_user_cannot_revoke_anyones_access():
    repo = makeRepo()
    note = makeAliceNote(repo)
    notes.shareNote(makeActor(repo, "alice"), note["id"], "bob@example.com", repo)
    with pytest.raises(notes.PermissionDenied):
        notes.unshareNote(makeActor(repo, "bob"), note["id"], "bob", repo)
    assert repo.getShares(note["id"]) == ["bob"]


def test_stranger_revoking_on_a_private_note_gets_not_found():
    repo = makeRepo()
    note = makeAliceNote(repo)
    with pytest.raises(notes.NotFound):
        notes.unshareNote(makeActor(repo, "carol"), note["id"], "bob", repo)


# ---------- listAllNotes ----------


def test_super_admin_can_list_every_note():
    repo = makeRepo()
    first = makeAliceNote(repo, title="One")
    second = notes.createNote(makeActor(repo, "bob"), {"title": "Two"}, repo)
    allIds = {note["id"] for note in notes.listAllNotes(makeActor(repo, "dave"), repo)}
    assert allIds == {first["id"], second["id"]}


def test_regular_user_cannot_list_every_note():
    repo = makeRepo()
    with pytest.raises(notes.PermissionDenied):
        notes.listAllNotes(makeActor(repo, "alice"), repo)


# ---------- listShares ----------


def shareWith(repo, noteId, *names):
    for name in names:
        notes.shareNote(makeActor(repo, "alice"), noteId, f"{name}@example.com", repo)


def test_owner_can_list_who_a_note_is_shared_with():
    repo = makeRepo()
    note = makeAliceNote(repo)
    shareWith(repo, note["id"], "bob", "carol")
    assert notes.listShares(makeActor(repo, "alice"), note["id"], repo) == [
        {"userId": "bob", "email": "bob@example.com"},
        {"userId": "carol", "email": "carol@example.com"},
    ]


def test_list_shares_is_empty_for_a_note_that_was_never_shared():
    repo = makeRepo()
    note = makeAliceNote(repo)
    assert notes.listShares(makeActor(repo, "alice"), note["id"], repo) == []


def test_list_shares_drops_a_user_after_their_access_is_revoked():
    repo = makeRepo()
    note = makeAliceNote(repo)
    shareWith(repo, note["id"], "bob", "carol")
    notes.unshareNote(makeActor(repo, "alice"), note["id"], "bob", repo)
    result = notes.listShares(makeActor(repo, "alice"), note["id"], repo)
    assert [share["userId"] for share in result] == ["carol"]


def test_list_shares_is_sorted_by_email_whatever_order_people_were_added():
    repo = makeRepo()
    note = makeAliceNote(repo)
    shareWith(repo, note["id"], "carol", "bob")
    result = notes.listShares(makeActor(repo, "alice"), note["id"], repo)
    assert [share["email"] for share in result] == ["bob@example.com", "carol@example.com"]


def test_list_shares_exposes_only_the_user_id_and_email():
    # Dave is a super-admin; his role must not leak into someone else's guest list.
    repo = makeRepo()
    note = makeAliceNote(repo)
    shareWith(repo, note["id"], "dave")
    result = notes.listShares(makeActor(repo, "alice"), note["id"], repo)
    assert set(result[0]) == {"userId", "email"}


def test_shared_user_cannot_list_the_shares():
    repo = makeRepo()
    note = makeAliceNote(repo)
    shareWith(repo, note["id"], "bob")
    with pytest.raises(notes.PermissionDenied):
        notes.listShares(makeActor(repo, "bob"), note["id"], repo)


def test_stranger_listing_the_shares_of_a_private_note_gets_not_found():
    repo = makeRepo()
    note = makeAliceNote(repo)
    with pytest.raises(notes.NotFound):
        notes.listShares(makeActor(repo, "carol"), note["id"], repo)


def test_stranger_listing_the_shares_of_a_public_note_is_denied_not_hidden():
    repo = makeRepo()
    note = makeAliceNote(repo, isPublic=True)
    with pytest.raises(notes.PermissionDenied):
        notes.listShares(makeActor(repo, "carol"), note["id"], repo)


def test_super_admin_can_list_the_shares_of_any_note():
    repo = makeRepo()
    note = makeAliceNote(repo)
    shareWith(repo, note["id"], "bob")
    result = notes.listShares(makeActor(repo, "dave"), note["id"], repo)
    assert [share["userId"] for share in result] == ["bob"]


def test_listing_the_shares_of_a_missing_note_gets_not_found():
    repo = makeRepo()
    with pytest.raises(notes.NotFound):
        notes.listShares(makeActor(repo, "alice"), "no-such-note", repo)


# ---------- who a note is from, and why the actor can see it ----------
# Every note handed back carries two extra facts so a front end can sort notes
# into "mine / passed to me / public" without guessing:
#   ownerEmail  the owner's email address
#   access      "owner", "shared", "public" or "admin" -- the FIRST that applies,
#               so a note that is both shared and public reads as "shared"
# They describe the actor's access; they grant nothing (permissions.py does).


def accessOf(repo, actorName, note):
    return notes.getNote(makeActor(repo, actorName), note["id"], repo)["access"]


def test_access_is_owner_for_the_owner_even_when_the_note_is_public():
    repo = makeRepo()
    note = makeAliceNote(repo, isPublic=True)
    assert accessOf(repo, "alice", note) == "owner"


def test_access_is_shared_for_someone_the_note_was_passed_to():
    repo = makeRepo()
    note = makeAliceNote(repo)
    notes.shareNote(makeActor(repo, "alice"), note["id"], "bob@example.com", repo)
    assert accessOf(repo, "bob", note) == "shared"


def test_access_is_shared_not_public_when_a_note_is_both():
    repo = makeRepo()
    note = makeAliceNote(repo, isPublic=True)
    notes.shareNote(makeActor(repo, "alice"), note["id"], "bob@example.com", repo)
    assert accessOf(repo, "bob", note) == "shared"


def test_access_is_public_for_a_stranger_looking_at_a_public_note():
    repo = makeRepo()
    note = makeAliceNote(repo, isPublic=True)
    assert accessOf(repo, "carol", note) == "public"


def test_access_is_admin_when_a_super_admin_can_only_see_it_because_of_their_role():
    repo = makeRepo()
    note = makeAliceNote(repo)
    assert accessOf(repo, "dave", note) == "admin"


def test_owner_email_is_the_owners_address():
    repo = makeRepo()
    note = makeAliceNote(repo, isPublic=True)
    assert notes.getNote(makeActor(repo, "carol"), note["id"], repo)["ownerEmail"] == "alice@example.com"


def test_list_notes_labels_each_note_and_names_its_owner():
    repo = makeRepo()
    mine = notes.createNote(makeActor(repo, "bob"), {"title": "Mine"}, repo)
    shared = makeAliceNote(repo, title="Shared")
    notes.shareNote(makeActor(repo, "alice"), shared["id"], "bob@example.com", repo)
    makeAliceNote(repo, title="Public", isPublic=True)
    makeAliceNote(repo, title="Private")  # bob can't see this one
    seen = {note["title"]: note for note in notes.listNotes(makeActor(repo, "bob"), repo)}
    assert {title: note["access"] for title, note in seen.items()} == {
        "Mine": "owner",
        "Shared": "shared",
        "Public": "public",
    }
    assert seen["Shared"]["ownerEmail"] == "alice@example.com"
    assert seen["Mine"]["ownerEmail"] == "bob@example.com"


def test_list_notes_looks_up_all_the_owners_in_one_query():
    # One lookup for the whole list, not one per note.
    repo = makeRepo()
    for number in range(3):
        makeAliceNote(repo, title=f"Note {number}", isPublic=True)
    calls = []
    original = repo.getProfilesByIds
    repo.getProfilesByIds = lambda ids: calls.append(list(ids)) or original(ids)
    notes.listNotes(makeActor(repo, "carol"), repo)
    assert len(calls) == 1


def test_list_all_notes_labels_a_super_admins_view():
    repo = makeRepo()
    makeAliceNote(repo)
    notes.createNote(makeActor(repo, "dave"), {"title": "Daves"}, repo)
    seen = {note["title"]: note for note in notes.listAllNotes(makeActor(repo, "dave"), repo)}
    assert seen["Trip ideas"]["access"] == "admin"
    assert seen["Trip ideas"]["ownerEmail"] == "alice@example.com"
    assert seen["Daves"]["access"] == "owner"


def test_a_note_just_created_or_updated_is_labelled_as_the_actors_own():
    repo = makeRepo()
    note = makeAliceNote(repo)
    assert (note["access"], note["ownerEmail"]) == ("owner", "alice@example.com")
    updated = notes.updateNote(makeActor(repo, "alice"), note["id"], {"title": "New"}, repo)
    assert (updated["access"], updated["ownerEmail"]) == ("owner", "alice@example.com")
