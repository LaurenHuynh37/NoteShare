"""Who is allowed to see and change a note.

This is the security core of NoteShare, and it is deliberately tiny: two
pure functions over plain dicts. No database, no Flask, no clock -- the
same inputs always give the same answer, which is what lets the tests run
instantly with no Supabase connection.

Every other file is downstream of these two. notes.py calls them before
touching a note, and app.py turns their results into HTTP status codes.

The dicts they read look like:
    actor = {"id": "u1", "email": "alice@example.com", "role": "user"}
            # role is "user" or "superAdmin", loaded from the profiles
            # table -- never from anything the client sent.
    note  = {"id": "n1", "ownerId": "u1", "title": "...", "isPublic": False}
    sharedUserIds = ["u2", "u5"]   # who the owner granted view access to
"""


def canView(actor, note, sharedUserIds):
    """True if this actor may read the note.

    There are four independent ways to earn view access and any ONE is
    enough, so it is a plain chain of "or" with no precedence to get wrong.
    """
    if actor["role"] == "superAdmin":  # oversees every note
        return True
    if actor["id"] == note["ownerId"]:  # it's yours
        return True
    if note["isPublic"]:  # open to everyone
        return True
    return actor["id"] in sharedUserIds  # the owner granted it to you


def canEdit(actor, note):
    """True if this actor may change the note.

    Only the owner. "Change" covers editing, deleting and sharing -- all
    three are the same kind of act, so they share one rule.

    There is deliberately no super-admin check: an admin can READ every
    note but cannot rewrite someone else's. An admin who owns a note still
    gets full rights, because this asks only about ownership, not role.
    """
    return actor["id"] == note["ownerId"]


def canViewShares(actor, note):
    """True if this actor may see who the note is shared with.

    The owner, and a super-admin. Being able to READ a note does not carry
    this with it: a person the note was shared with, or a stranger looking at
    a public note, has no business seeing the rest of the guest list.

    A super-admin is allowed because listing shares only reads, the same
    oversight they have over notes. This mirrors the note_shares SELECT
    policy in schema.sql, so the two layers agree.
    """
    return actor["role"] == "superAdmin" or actor["id"] == note["ownerId"]
