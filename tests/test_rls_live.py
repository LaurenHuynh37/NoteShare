"""Row Level Security, tested against the REAL Supabase project.

permissions.py decides who may see or change a note when the backend asks.
These policies make the DATABASE enforce the same rules, so a front end that
talks to Supabase directly (with the anon key plus the user's login) can't
see or change anything it shouldn't. Each test below mirrors a case from
test_permissions.py.

Why live tests: RLS is the database's own behaviour, so there is nothing to
fake -- the only way to know a policy works is to sign in as a user and query.

These are skipped unless you opt in, because they hit the network and create
(then delete) four throwaway users:

    NOTESHARE_LIVE_TESTS=1 pytest tests/test_rls_live.py

Reading the results: a SELECT, UPDATE or DELETE that RLS blocks does NOT
raise -- it quietly affects zero rows. An INSERT that RLS blocks DOES raise.
So the tests check "got nothing back / nothing changed" in the first case and
pytest.raises in the second.
"""

import os
import uuid

import pytest
from dotenv import load_dotenv
from supabase import create_client

pytestmark = pytest.mark.skipif(
    os.environ.get("NOTESHARE_LIVE_TESTS") != "1",
    reason="Live test: set NOTESHARE_LIVE_TESTS=1 to run against Supabase.",
)


@pytest.fixture(scope="module")
def world():
    """Four throwaway users -- alice, bob, carol and dave (a super-admin) --
    each with a client signed in as them, plus a service-key client for
    setting up and checking data. Everything is deleted afterwards."""
    load_dotenv()
    url = os.environ["Supabase_URL"]
    anonKey = os.environ["Supabase_Anon_Key"]
    service = create_client(url, os.environ["Supabase_Service_Key"])

    run = uuid.uuid4().hex[:8]
    password = "Tmp-" + uuid.uuid4().hex
    users = {}
    for name in ("alice", "bob", "carol", "dave"):
        email = f"ns-rls-{name}-{run}@example.com"
        created = service.auth.admin.create_user(
            {"email": email, "password": password, "email_confirm": True}
        )
        client = create_client(url, anonKey)
        client.auth.sign_in_with_password({"email": email, "password": password})
        users[name] = {"id": created.user.id, "email": email, "client": client}

    service.table("profiles").update({"role": "superAdmin"}).eq("id", users["dave"]["id"]).execute()

    yield {"service": service, "users": users, "url": url, "anonKey": anonKey}

    for user in users.values():
        service.auth.admin.delete_user(user["id"])  # cascades to notes and shares


@pytest.fixture(autouse=True)
def cleanNotes(world):
    """Start every test with no notes, so tests can't affect each other."""
    ownerIds = [user["id"] for user in world["users"].values()]
    world["service"].table("notes").delete().in_("owner_id", ownerIds).execute()


# ---------- helpers ----------


def db(world, name):
    """The client signed in as this user: every query it makes goes through RLS."""
    return world["users"][name]["client"]


def userId(world, name):
    return world["users"][name]["id"]


def seedNote(world, ownerName, **fields):
    """Insert a note as the owner, bypassing RLS (service key). Returns its id."""
    row = {"owner_id": userId(world, ownerName), "title": "Trip ideas", **fields}
    return world["service"].table("notes").insert(row).execute().data[0]["id"]


def seedShare(world, noteId, userName):
    world["service"].table("note_shares").insert(
        {"note_id": noteId, "user_id": userId(world, userName)}
    ).execute()


def noteIdsSeenBy(world, name):
    return {row["id"] for row in db(world, name).table("notes").select("id").execute().data}


def storedNote(world, noteId):
    """The note as it really is in the database, regardless of who may see it."""
    rows = world["service"].table("notes").select("*").eq("id", noteId).execute().data
    return rows[0] if rows else None


# ---------- notes: who can see (mirrors canView) ----------


def test_owner_can_read_their_own_private_note(world):
    noteId = seedNote(world, "alice")
    assert noteId in noteIdsSeenBy(world, "alice")


def test_stranger_cannot_read_a_private_note(world):
    noteId = seedNote(world, "alice")
    assert noteId not in noteIdsSeenBy(world, "carol")


def test_shared_user_can_read_a_private_note(world):
    noteId = seedNote(world, "alice")
    seedShare(world, noteId, "bob")
    assert noteId in noteIdsSeenBy(world, "bob")


def test_any_logged_in_user_can_read_a_public_note(world):
    noteId = seedNote(world, "alice", is_public=True)
    assert noteId in noteIdsSeenBy(world, "carol")


def test_super_admin_can_read_a_private_note_they_do_not_own(world):
    noteId = seedNote(world, "alice")
    assert noteId in noteIdsSeenBy(world, "dave")


def test_revoked_user_can_no_longer_read_the_note(world):
    noteId = seedNote(world, "alice")
    seedShare(world, noteId, "bob")
    assert noteId in noteIdsSeenBy(world, "bob")
    world["service"].table("note_shares").delete().eq("note_id", noteId).execute()
    assert noteId not in noteIdsSeenBy(world, "bob")


def test_the_anon_key_without_a_login_reads_nothing_even_for_a_public_note(world):
    seedNote(world, "alice", is_public=True)
    loggedOut = create_client(world["url"], world["anonKey"])
    assert loggedOut.table("notes").select("id").execute().data == []


# ---------- notes: who can create ----------


def test_user_can_create_a_note_they_own(world):
    row = {"owner_id": userId(world, "alice"), "title": "Mine"}
    created = db(world, "alice").table("notes").insert(row).execute().data
    assert created[0]["owner_id"] == userId(world, "alice")


def test_user_cannot_create_a_note_owned_by_someone_else(world):
    row = {"owner_id": userId(world, "carol"), "title": "Planted"}
    with pytest.raises(Exception):
        db(world, "alice").table("notes").insert(row).execute()


# ---------- notes: who can change (mirrors canEdit) ----------


def test_owner_can_update_their_note(world):
    noteId = seedNote(world, "alice")
    db(world, "alice").table("notes").update({"title": "Renamed"}).eq("id", noteId).execute()
    assert storedNote(world, noteId)["title"] == "Renamed"


def test_shared_user_cannot_update_the_note(world):
    noteId = seedNote(world, "alice")
    seedShare(world, noteId, "bob")
    changed = db(world, "bob").table("notes").update({"title": "Hijacked"}).eq("id", noteId).execute().data
    assert changed == []
    assert storedNote(world, noteId)["title"] == "Trip ideas"


def test_stranger_cannot_update_a_public_note(world):
    noteId = seedNote(world, "alice", is_public=True)
    changed = db(world, "carol").table("notes").update({"title": "Hijacked"}).eq("id", noteId).execute().data
    assert changed == []
    assert storedNote(world, noteId)["title"] == "Trip ideas"


def test_super_admin_cannot_update_someone_elses_note(world):
    noteId = seedNote(world, "alice")
    changed = db(world, "dave").table("notes").update({"title": "Moderated"}).eq("id", noteId).execute().data
    assert changed == []
    assert storedNote(world, noteId)["title"] == "Trip ideas"


def test_owner_cannot_hand_their_note_to_another_owner(world):
    # Without a WITH CHECK, the owner could set owner_id to anyone and "plant"
    # a note on them, or lock themselves out of it.
    noteId = seedNote(world, "alice")
    try:
        db(world, "alice").table("notes").update({"owner_id": userId(world, "carol")}).eq("id", noteId).execute()
    except Exception:
        pass  # raising is also an acceptable way to refuse
    assert storedNote(world, noteId)["owner_id"] == userId(world, "alice")


def test_owner_can_delete_their_note(world):
    noteId = seedNote(world, "alice")
    db(world, "alice").table("notes").delete().eq("id", noteId).execute()
    assert storedNote(world, noteId) is None


def test_shared_user_cannot_delete_the_note(world):
    noteId = seedNote(world, "alice")
    seedShare(world, noteId, "bob")
    db(world, "bob").table("notes").delete().eq("id", noteId).execute()
    assert storedNote(world, noteId) is not None


def test_super_admin_cannot_delete_someone_elses_note(world):
    noteId = seedNote(world, "alice")
    db(world, "dave").table("notes").delete().eq("id", noteId).execute()
    assert storedNote(world, noteId) is not None


# ---------- note_shares ----------


def test_owner_can_share_their_note(world):
    noteId = seedNote(world, "alice")
    db(world, "alice").table("note_shares").insert(
        {"note_id": noteId, "user_id": userId(world, "bob")}
    ).execute()
    assert noteId in noteIdsSeenBy(world, "bob")


def test_shared_user_cannot_share_the_note_onward(world):
    noteId = seedNote(world, "alice")
    seedShare(world, noteId, "bob")
    with pytest.raises(Exception):
        db(world, "bob").table("note_shares").insert(
            {"note_id": noteId, "user_id": userId(world, "carol")}
        ).execute()


def test_stranger_cannot_share_someone_elses_note_with_themselves(world):
    noteId = seedNote(world, "alice")
    with pytest.raises(Exception):
        db(world, "carol").table("note_shares").insert(
            {"note_id": noteId, "user_id": userId(world, "carol")}
        ).execute()
    assert noteId not in noteIdsSeenBy(world, "carol")


def test_owner_can_see_who_a_note_is_shared_with(world):
    noteId = seedNote(world, "alice")
    seedShare(world, noteId, "bob")
    rows = db(world, "alice").table("note_shares").select("user_id").eq("note_id", noteId).execute().data
    assert [row["user_id"] for row in rows] == [userId(world, "bob")]


def test_shared_user_can_see_their_own_share_but_not_anyone_elses(world):
    noteId = seedNote(world, "alice")
    seedShare(world, noteId, "bob")
    seedShare(world, noteId, "carol")
    rows = db(world, "bob").table("note_shares").select("user_id").eq("note_id", noteId).execute().data
    assert [row["user_id"] for row in rows] == [userId(world, "bob")]


def test_stranger_cannot_see_a_notes_shares(world):
    noteId = seedNote(world, "alice")
    seedShare(world, noteId, "bob")
    rows = db(world, "carol").table("note_shares").select("user_id").eq("note_id", noteId).execute().data
    assert rows == []


def test_owner_can_revoke_a_share(world):
    noteId = seedNote(world, "alice")
    seedShare(world, noteId, "bob")
    db(world, "alice").table("note_shares").delete().eq("note_id", noteId).execute()
    assert noteId not in noteIdsSeenBy(world, "bob")


def test_shared_user_cannot_revoke_a_share(world):
    noteId = seedNote(world, "alice")
    seedShare(world, noteId, "bob")
    db(world, "bob").table("note_shares").delete().eq("note_id", noteId).execute()
    assert noteId in noteIdsSeenBy(world, "bob")


# ---------- profiles ----------


def test_user_can_read_their_own_profile(world):
    rows = db(world, "alice").table("profiles").select("id,role").eq("id", userId(world, "alice")).execute().data
    assert rows == [{"id": userId(world, "alice"), "role": "user"}]


def test_user_cannot_read_someone_elses_profile(world):
    rows = db(world, "alice").table("profiles").select("id").eq("id", userId(world, "carol")).execute().data
    assert rows == []


def test_user_cannot_promote_themselves_to_super_admin(world):
    try:
        db(world, "alice").table("profiles").update({"role": "superAdmin"}).eq("id", userId(world, "alice")).execute()
    except Exception:
        pass  # raising is also an acceptable way to refuse
    stored = world["service"].table("profiles").select("role").eq("id", userId(world, "alice")).execute().data
    assert stored == [{"role": "user"}]


def test_super_admin_can_read_every_profile(world):
    ids = {row["id"] for row in db(world, "dave").table("profiles").select("id").execute().data}
    assert {userId(world, name) for name in ("alice", "bob", "carol", "dave")} <= ids


# ---------- the two email lookup functions ----------
# The API acts as the signed-in user, who can read only their own profile, so
# these security-definer functions answer "which account has this email?" and
# "whose emails may I see?". They must not become a way to browse everyone.


def lookupByEmail(world, name, email):
    return db(world, name).rpc("find_user_by_email", {"lookup_email": email}).execute().data


def emailsVisibleTo(world, name, targetNames):
    ids = [userId(world, target) for target in targetNames]
    rows = db(world, name).rpc("user_emails", {"user_ids": ids}).execute().data
    return {row["id"] for row in rows}


def test_anyone_logged_in_can_find_an_account_by_email(world):
    bob = world["users"]["bob"]
    assert lookupByEmail(world, "alice", bob["email"]) == [{"id": bob["id"], "email": bob["email"]}]


def test_finding_an_account_by_email_ignores_case_and_spaces(world):
    bob = world["users"]["bob"]
    assert lookupByEmail(world, "alice", f"  {bob['email'].upper()} ")[0]["id"] == bob["id"]


def test_finding_an_unregistered_email_returns_nothing(world):
    assert lookupByEmail(world, "alice", "nobody-here@example.com") == []


def test_finding_an_account_never_reveals_its_role(world):
    row = lookupByEmail(world, "alice", world["users"]["dave"]["email"])[0]
    assert set(row) == {"id", "email"}


def test_the_anon_key_cannot_call_either_email_function(world):
    loggedOut = create_client(world["url"], world["anonKey"])
    for name, params in (
        ("find_user_by_email", {"lookup_email": world["users"]["bob"]["email"]}),
        ("user_emails", {"user_ids": [userId(world, "bob")]}),
    ):
        try:
            data = loggedOut.rpc(name, params).execute().data
        except Exception:
            continue  # refusing with an error is the expected outcome
        assert data == [], name


def test_a_stranger_cannot_see_an_email_through_user_emails(world):
    seedNote(world, "alice")  # private, never shared
    assert emailsVisibleTo(world, "carol", ["alice", "bob"]) == set()


def test_you_can_see_your_own_email(world):
    assert emailsVisibleTo(world, "carol", ["carol"]) == {userId(world, "carol")}


def test_you_can_see_the_email_of_whoever_owns_a_note_shared_with_you(world):
    noteId = seedNote(world, "alice")
    seedShare(world, noteId, "bob")
    assert emailsVisibleTo(world, "bob", ["alice"]) == {userId(world, "alice")}


def test_you_can_see_the_email_of_the_owner_of_a_public_note(world):
    seedNote(world, "alice", is_public=True)
    assert emailsVisibleTo(world, "carol", ["alice"]) == {userId(world, "alice")}


def test_an_owner_can_see_the_emails_of_the_people_a_note_is_shared_with(world):
    noteId = seedNote(world, "alice")
    seedShare(world, noteId, "bob")
    assert emailsVisibleTo(world, "alice", ["bob", "carol"]) == {userId(world, "bob")}


def test_someone_a_note_is_shared_with_cannot_see_the_other_guests(world):
    noteId = seedNote(world, "alice")
    seedShare(world, noteId, "bob")
    seedShare(world, noteId, "carol")
    assert emailsVisibleTo(world, "bob", ["carol"]) == set()


def test_a_super_admin_can_see_every_email(world):
    everyone = ["alice", "bob", "carol", "dave"]
    assert emailsVisibleTo(world, "dave", everyone) == {userId(world, name) for name in everyone}


def test_an_owner_can_share_by_upserting_a_share_row_as_themselves(world):
    # The API's addShare() uses upsert(ignore_duplicates=True); make sure that
    # call shape works under RLS, where it needs only the insert policy.
    noteId = seedNote(world, "alice")
    row = {"note_id": noteId, "user_id": userId(world, "bob")}
    for _ in range(2):  # twice: sharing again is harmless
        db(world, "alice").table("note_shares").upsert(
            row, on_conflict="note_id,user_id", ignore_duplicates=True
        ).execute()
    assert noteId in noteIdsSeenBy(world, "bob")
