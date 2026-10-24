import inspect
from types import SimpleNamespace

import pytest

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


# ---------- email lookups go through two narrow database functions ----------
# Under Row Level Security a user can read only their own profiles row, so
# "which account has this email?" and "whose emails may I see?" are answered
# by two security-definer functions (see schema.sql), called with rpc().


class RpcClient:
    """A Supabase client that only answers rpc() calls, and records them."""

    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def rpc(self, name, params):
        self.calls.append((name, params))
        return self

    def execute(self):
        return SimpleNamespace(data=self.rows)

    def table(self, name):
        raise AssertionError(f"Should not have queried table {name!r}.")


def test_get_profile_by_email_calls_find_user_by_email_and_returns_id_and_email():
    client = RpcClient([{"id": "u1", "email": "bob@example.com"}])
    profile = SupabaseRepository(client).getProfileByEmail("bob@example.com")
    assert profile == {"id": "u1", "email": "bob@example.com"}
    assert client.calls == [("find_user_by_email", {"lookup_email": "bob@example.com"})]


def test_get_profile_by_email_returns_none_when_nobody_has_that_email():
    assert SupabaseRepository(RpcClient([])).getProfileByEmail("nobody@example.com") is None


def test_get_profiles_by_ids_calls_user_emails_in_one_query():
    ids = ["8b2d1e04-0000-4000-8000-000000000001", "8b2d1e04-0000-4000-8000-000000000002"]
    client = RpcClient([{"id": ids[0], "email": "a@example.com"}, {"id": ids[1], "email": "b@example.com"}])
    profiles = SupabaseRepository(client).getProfilesByIds(ids)
    assert profiles == [{"id": ids[0], "email": "a@example.com"}, {"id": ids[1], "email": "b@example.com"}]
    assert client.calls == [("user_emails", {"user_ids": ids})]


# ---------- building the repository for one request ----------


class RecordingClient:
    """Stands in for a Supabase client: remembers the token it was given."""

    def __init__(self):
        self.postgrest = self
        self.token = None

    def auth(self, token):
        self.token = token
        return self


@pytest.fixture
def envWithoutDotenv(monkeypatch):
    # Don't let a real .env on this machine leak into these tests.
    monkeypatch.setattr(repository, "load_dotenv", lambda: None)
    for name in ("Supabase_URL", "Supabase_Anon_Key", "Supabase_Service_Key"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_make_repository_signs_the_client_in_as_the_user_with_the_anon_key(envWithoutDotenv):
    envWithoutDotenv.setenv("Supabase_URL", "https://example.supabase.co")
    envWithoutDotenv.setenv("Supabase_Anon_Key", "anon-key")
    created = {}
    client = RecordingClient()

    def fakeCreateClient(url, key):
        created["args"] = (url, key)
        return client

    envWithoutDotenv.setattr(repository, "create_client", fakeCreateClient)
    result = repository.makeRepository("users-token")
    assert created["args"] == ("https://example.supabase.co", "anon-key")
    assert client.token == "users-token"  # every query now runs as that user, under RLS
    assert isinstance(result, SupabaseRepository)


def test_make_repository_never_uses_the_service_key(envWithoutDotenv):
    envWithoutDotenv.setenv("Supabase_URL", "https://example.supabase.co")
    envWithoutDotenv.setenv("Supabase_Anon_Key", "anon-key")
    envWithoutDotenv.setenv("Supabase_Service_Key", "sb_secret_should_never_be_used")
    keys = []
    envWithoutDotenv.setattr(
        repository, "create_client", lambda url, key: keys.append(key) or RecordingClient()
    )
    repository.makeRepository("users-token")
    assert keys == ["anon-key"]


def test_make_repository_without_the_anon_key_explains_what_to_add(envWithoutDotenv):
    envWithoutDotenv.setenv("Supabase_URL", "https://example.supabase.co")
    with pytest.raises(RuntimeError, match="Supabase_Anon_Key"):
        repository.makeRepository("users-token")
