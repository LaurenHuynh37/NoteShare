"""Turning "Authorization: Bearer <token>" into a logged-in actor.

Supabase Auth handles sign-up, passwords and issuing tokens; this file only
answers "who is holding this token, and what is their role?" -- producing
the `actor` dict that permissions.py and notes.py expect:
    {"id": "u1", "email": "alice@example.com", "role": "user"}

The role is read from the profiles table, NEVER from anything the client
sent and never from the token's user_metadata. user_metadata is writable by
the user themselves, so a role stored there would let anyone promote
themselves to super-admin.

Like notes.py, nothing here imports Supabase: the repo it is handed does
the real work, so it can be tested with tests/fake_repository.py.
"""


def parseBearerToken(headerValue):
    """Pull the token out of an "Authorization" header, or None if there
    isn't a usable one."""
    if not headerValue:
        return None
    parts = headerValue.split()
    # HTTP auth scheme names are case-insensitive, hence .lower().
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1]


def resolveActor(token, repo):
    """The actor for this token, or None if it's not a valid login.

    A valid token whose user has no profile row also returns None: refusing
    is safer than inventing a role for someone the database doesn't know.
    """
    userId = repo.getUserIdFromToken(token)
    if userId is None:
        return None
    return repo.getProfile(userId)
