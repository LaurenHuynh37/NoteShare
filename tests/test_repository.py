import inspect
from types import SimpleNamespace

import repository
from fake_repository import FakeRepository
from repository import SupabaseRepository
from supabase import AuthApiError

# Methods that exist only so tests can set up data; the real database has
# sign-up for that.
TEST_ONLY_METHODS = {"addProfile"}


def publicMethods(cls):
    """{method name: [parameter names after self]} for every public method."""
    methods = {}
    for name, function in inspect.getmembers(cls, predicate=inspect.isfunction):
        if not name.startswith("_") and name not in TEST_ONLY_METHODS:
            parameters = list(inspect.signature(function).parameters)
            methods[name] = parameters[1:]
    return methods


class ExplodingClient:
    """A Supabase client that fails the test if anything queries it."""

    def table(self, name):
        raise AssertionError(f"Should not have queried table {name!r}.")


class FakeAuthClient:
    """A Supabase client whose auth.get_user either answers or raises."""

    def __init__(self, user=None, error=None):
        self.auth = self
        self.user = user
        self.error = error

    def get_user(self, token):
        if self.error:
            raise self.error
        return SimpleNamespace(user=self.user)


# ---------- the fake and the real repository must match ----------


def test_fake_and_real_repository_have_the_same_methods():
    # If notes.py starts calling a repo method that only one of them has,
    # the tests would pass against the fake and crash against the real thing.
    assert set(publicMethods(FakeRepository)) == set(publicMethods(SupabaseRepository))


def test_fake_and_real_repository_take_the_same_parameters():
    assert publicMethods(FakeRepository) == publicMethods(SupabaseRepository)


# ---------- row <-> dict translation ----------


def test_note_from_row_converts_snake_case_columns_to_camel_case():
    row = {
        "id": "n1",
        "owner_id": "alice",
        "title": "Trip",
        "body": "Notes",
        "url": None,
        "is_public": True,
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-02T00:00:00+00:00",
    }
    assert repository.noteFromRow(row) == {
        "id": "n1",
        "ownerId": "alice",
        "title": "Trip",
        "body": "Notes",
        "url": None,
        "isPublic": True,
        "createdAt": "2026-01-01T00:00:00+00:00",
        "updatedAt": "2026-01-02T00:00:00+00:00",
    }


def test_row_from_fields_converts_camel_case_fields_to_snake_case_columns():
    assert repository.rowFromFields({"title": "Trip", "isPublic": True}) == {
        "title": "Trip",
        "is_public": True,
    }


# ---------- malformed ids ----------


def test_get_note_with_a_malformed_id_returns_none_without_querying():
    # Postgres raises on a non-UUID, which would turn a junk URL into a 500.
    # It can't match a real note anyway, so answer "not found" straight away.
    assert SupabaseRepository(ExplodingClient()).getNote("no-such-note") is None


def test_remove_share_with_a_malformed_user_id_does_nothing_without_querying():
    SupabaseRepository(ExplodingClient()).removeShare("no-such-note", "no-such-user")


def test_get_shares_with_a_malformed_note_id_returns_an_empty_list_without_querying():
    assert SupabaseRepository(ExplodingClient()).getShares("no-such-note") == []


# ---------- verifying a login token ----------


def test_get_user_id_from_token_returns_the_users_id():
    client = FakeAuthClient(user=SimpleNamespace(id="user-123"))
    assert SupabaseRepository(client).getUserIdFromToken("a-token") == "user-123"


def test_get_user_id_from_token_returns_none_when_supabase_rejects_the_token():
    # An expired or forged token makes Supabase raise; that means "not logged in".
    client = FakeAuthClient(error=AuthApiError("Invalid JWT", 401, "bad_jwt"))
    assert SupabaseRepository(client).getUserIdFromToken("a-token") is None


def test_get_user_id_from_token_returns_none_when_there_is_no_user():
    assert SupabaseRepository(FakeAuthClient(user=None)).getUserIdFromToken("a-token") is None


def test_get_user_id_from_token_does_not_hide_a_network_failure_as_a_bad_token():
    # Only auth errors mean "bad token". If Supabase is unreachable, that is a
    # server problem and should surface as one, not as a misleading 401.
    client = FakeAuthClient(error=ConnectionError("network down"))
    try:
        SupabaseRepository(client).getUserIdFromToken("a-token")
    except ConnectionError:
        return
    raise AssertionError("A network failure should not be swallowed.")


# ---------- looking up several profiles at once ----------


def test_get_profiles_by_ids_with_no_ids_returns_an_empty_list_without_querying():
    assert SupabaseRepository(ExplodingClient()).getProfilesByIds([]) == []


def test_get_profiles_by_ids_ignores_malformed_ids_without_querying():
    # Postgres raises on a non-UUID; it couldn't match a real profile anyway.
    assert SupabaseRepository(ExplodingClient()).getProfilesByIds(["no-such-user"]) == []
