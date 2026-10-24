import os
import re

# Offline guard on schema.sql. It can't prove the policies are RIGHT (that is
# test_rls_live.py's job, against a real database) but it stops the easy
# mistakes: a new table with no security, or a policy open to the anon key.

SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "..", "schema.sql")


def readSchema():
    with open(SCHEMA_PATH) as schemaFile:
        return schemaFile.read()


def tableNames(sql):
    return re.findall(r"create table (\w+)", sql)


def policyStatements(sql):
    """Every `create policy ...;` statement, as one string each."""
    return re.findall(r"create policy.*?;", sql, flags=re.DOTALL)


def policyTable(statement):
    # Skip past the quoted policy name first: names are free text and can
    # contain the word "on" themselves.
    return re.search(r'create policy\s+"[^"]*"\s+on\s+(?:public\.)?(\w+)', statement).group(1)


# ---------- row level security ----------


def test_schema_defines_the_three_tables():
    assert set(tableNames(readSchema())) == {"profiles", "notes", "note_shares"}


def test_every_table_has_row_level_security_enabled():
    sql = readSchema()
    for table in tableNames(sql):
        assert f"alter table {table} enable row level security" in sql, table


def test_every_table_has_at_least_one_policy():
    # RLS on with no policies locks everyone out of a browser client, which is
    # safe but useless; the policies are what mirror permissions.py.
    sql = readSchema()
    tablesWithPolicies = {policyTable(statement) for statement in policyStatements(sql)}
    assert tablesWithPolicies == set(tableNames(sql))


def test_every_policy_is_limited_to_logged_in_users():
    # The anon key ships inside any front end, so no policy may grant it anything.
    for statement in policyStatements(readSchema()):
        assert "to authenticated" in statement, statement


def test_no_policy_lets_a_user_update_a_profile():
    # Profiles hold the global role. If users could update their own row,
    # anyone could promote themselves to super-admin.
    for statement in policyStatements(readSchema()):
        if policyTable(statement) == "profiles":
            assert "for update" not in statement
            assert "for all" not in statement
            assert "for insert" not in statement


# ---------- helper functions ----------


def test_policy_helper_functions_live_in_the_private_schema():
    # Anything in the public schema is callable over the API at /rest/v1/rpc/.
    # The helpers are security definer, so they stay out of reach in `private`.
    sql = readSchema()
    publicFunctions = re.findall(r"create (?:or replace )?function public\.(\w+)", sql)
    # The only other public functions are the two email lookups, which must be
    # callable over rpc() -- see test_email_lookup_functions_* below.
    assert publicFunctions == ["handle_new_user", "find_user_by_email", "user_emails"]
    assert "create function private.is_super_admin" in sql
    assert "create function private.is_note_owner" in sql
    assert "create function private.is_note_shared_with_me" in sql


def test_private_helper_functions_pin_their_search_path():
    # A security definer function without a pinned search_path can be tricked
    # into calling a look-alike object from another schema.
    sql = readSchema()
    for match in re.finditer(r"create function private\.\w+.*?\$\$;", sql, flags=re.DOTALL):
        assert "set search_path = ''" in match.group(0), match.group(0)[:60]


# ---------- the two email lookup functions ----------
# Under RLS a user can read only their own profiles row, so these security
# definer functions answer the two questions the API needs. They sit in
# `public` because rpc() can only call that schema, which makes their
# grants the thing to guard.


def publicFunctionSql(name):
    match = re.search(rf"create function public\.{name}.*?\$\$;", readSchema(), flags=re.DOTALL)
    assert match, name
    return match.group(0)


def test_email_lookup_functions_pin_their_search_path():
    for name in ("find_user_by_email", "user_emails"):
        assert "set search_path = ''" in publicFunctionSql(name), name


def test_email_lookup_functions_are_revoked_from_anon_and_granted_to_logged_in_users_only():
    sql = readSchema()
    for name in ("find_user_by_email", "user_emails"):
        assert re.search(rf"revoke execute on function public\.{name}\([^)]*\)\s+from public, anon", sql), name
        assert re.search(rf"grant execute on function public\.{name}\([^)]*\)\s+to authenticated", sql), name


def test_email_lookup_functions_never_return_a_role():
    # Roles are private (handoff section 5): only id and email come back.
    for name in ("find_user_by_email", "user_emails"):
        returns = re.search(r"returns table \((.*?)\)", publicFunctionSql(name), flags=re.DOTALL).group(1)
        assert "role" not in returns, name
