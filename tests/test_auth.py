import auth
from fake_repository import FakeRepository


def makeRepo():
    repo = FakeRepository()
    repo.addProfile("alice", "alice@example.com")
    repo.addProfile("dave", "dave@example.com", role="superAdmin")
    return repo


# ---------- parseBearerToken ----------


def test_parse_bearer_token_returns_the_token():
    assert auth.parseBearerToken("Bearer abc123") == "abc123"


def test_parse_bearer_token_accepts_any_capitalisation_of_the_scheme():
    # HTTP auth scheme names are case-insensitive.
    assert auth.parseBearerToken("bearer abc123") == "abc123"


def test_parse_bearer_token_returns_none_when_the_header_is_missing():
    assert auth.parseBearerToken(None) is None


def test_parse_bearer_token_returns_none_for_an_empty_header():
    assert auth.parseBearerToken("") is None


def test_parse_bearer_token_returns_none_for_a_different_scheme():
    assert auth.parseBearerToken("Basic abc123") is None


def test_parse_bearer_token_returns_none_when_there_is_no_token_after_bearer():
    assert auth.parseBearerToken("Bearer") is None
    assert auth.parseBearerToken("Bearer   ") is None


# ---------- resolveActor ----------


def test_resolve_actor_returns_the_user_with_their_stored_role():
    actor = auth.resolveActor("token-alice", makeRepo())
    assert actor == {"id": "alice", "email": "alice@example.com", "role": "user"}


def test_resolve_actor_reads_the_super_admin_role_from_the_profile():
    assert auth.resolveActor("token-dave", makeRepo())["role"] == "superAdmin"


def test_resolve_actor_returns_none_for_an_unknown_token():
    assert auth.resolveActor("token-nobody", makeRepo()) is None


def test_resolve_actor_returns_none_when_the_user_has_no_profile():
    # A valid login with no profiles row must not become an actor with a
    # guessed role -- refuse it instead.
    repo = makeRepo()
    repo.tokens["token-ghost"] = "ghost"
    assert auth.resolveActor("token-ghost", repo) is None
