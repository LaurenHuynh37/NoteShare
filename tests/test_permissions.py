from permissions import canEdit, canView, canViewShares


# Small builders so each test only spells out the one detail it cares about.
def makeActor(actorId, role="user"):
    return {"id": actorId, "email": f"{actorId}@example.com", "role": role}


def makeNote(ownerId="alice", isPublic=False):
    return {"id": "n1", "ownerId": ownerId, "title": "Trip ideas", "isPublic": isPublic}


# ---------- canView ----------


def test_owner_can_view_their_own_private_note():
    assert canView(makeActor("alice"), makeNote(ownerId="alice"), []) is True


def test_stranger_cannot_view_a_private_note():
    assert canView(makeActor("carol"), makeNote(ownerId="alice"), []) is False


def test_shared_user_can_view_a_private_note():
    assert canView(makeActor("bob"), makeNote(ownerId="alice"), ["bob"]) is True


def test_any_user_can_view_a_public_note():
    assert canView(makeActor("carol"), makeNote(ownerId="alice", isPublic=True), []) is True


def test_super_admin_can_view_a_private_note_they_do_not_own():
    dave = makeActor("dave", role="superAdmin")
    assert canView(dave, makeNote(ownerId="alice"), []) is True


def test_unshared_user_cannot_view_the_note_after_access_is_revoked():
    # Bob was on the list, then Alice removed him: same note, same actor,
    # only the list of shared ids changed.
    note = makeNote(ownerId="alice")
    assert canView(makeActor("bob"), note, ["bob"]) is True
    assert canView(makeActor("bob"), note, []) is False


def test_being_shared_someone_else_does_not_let_you_view():
    # Guards against a "list is non-empty" bug: the list must contain THIS actor.
    assert canView(makeActor("carol"), makeNote(ownerId="alice"), ["bob"]) is False


# ---------- canEdit ----------


def test_owner_can_edit_their_own_note():
    assert canEdit(makeActor("alice"), makeNote(ownerId="alice")) is True


def test_shared_user_cannot_edit_the_note():
    assert canEdit(makeActor("bob"), makeNote(ownerId="alice")) is False


def test_stranger_cannot_edit_a_public_note():
    # Public means "anyone can read", never "anyone can change".
    assert canEdit(makeActor("carol"), makeNote(ownerId="alice", isPublic=True)) is False


def test_super_admin_cannot_edit_someone_elses_note():
    dave = makeActor("dave", role="superAdmin")
    assert canEdit(dave, makeNote(ownerId="alice")) is False


def test_super_admin_can_edit_a_note_they_own_themselves():
    # Same person as the test above, opposite answer -- ownership alone decides.
    dave = makeActor("dave", role="superAdmin")
    assert canEdit(dave, makeNote(ownerId="dave")) is True


# ---------- canViewShares ----------


def test_owner_can_view_who_their_note_is_shared_with():
    assert canViewShares(makeActor("alice"), makeNote(ownerId="alice")) is True


def test_shared_user_cannot_view_who_else_the_note_is_shared_with():
    # Bob can read the note, but the guest list is the owner's business.
    assert canViewShares(makeActor("bob"), makeNote(ownerId="alice")) is False


def test_stranger_cannot_view_the_shares_of_a_public_note():
    # Public means "anyone can read the note", not "anyone can see its guest list".
    assert canViewShares(makeActor("carol"), makeNote(ownerId="alice", isPublic=True)) is False


def test_super_admin_can_view_the_shares_of_any_note():
    # Reading, not changing: the same oversight a super-admin has over notes.
    dave = makeActor("dave", role="superAdmin")
    assert canViewShares(dave, makeNote(ownerId="alice")) is True
