# NoteShare

A backend for writing notes and sharing them with specific people. Users log
in with Supabase Auth, write notes, and share a note by email; a super-admin
can read every note. There is no front end yet -- this is the JSON API a
front end will call.

The rules for who may see or change a note (`permissions.py`) are two tiny
pure functions with no database and no Flask. `notes.py` enforces them,
`repository.py` is the only file that talks to Supabase, and `app.py` is a
thin Flask layer on top -- the same split Wordle uses between `wordle.py`,
`game.py` and `app.py`.

```
app.py          HTTP routes, JSON in/out, status codes
  auth.py         "Bearer <token>"  ->  the logged-in actor
  notes.py        the actual operations; checks permissions first
    permissions.py  canView / canEdit -- the security core
    repository.py   the ONLY file that imports Supabase
```

## The permission model

Two questions, answered by two functions in `permissions.py`:

**Can you see this note?** Yes if *any one* of these is true:

1. you are a super-admin, or
2. you own it, or
3. it is public, or
4. the owner shared it with you.

**Can you change this note?** (editing, deleting, sharing -- one rule) Only
if you own it. A super-admin can *read* everyone's notes but cannot rewrite
them; a super-admin who owns a note has full rights over it like anyone else.

A share link is just `/notes/<id>`. The URL grants nothing on its own --
whoever is logged in when they open it decides the answer.

| Who | Sees it | Changes it |
|---|---|---|
| Owner | yes | yes |
| Person the owner shared it with | yes | no |
| Anyone else, note is private | no | no |
| Anyone else, note is public | yes | no |
| Super-admin | yes | only if they own it |

### 404 versus 403

| You ... | You get |
|---|---|
| can't see the note, or it doesn't exist | `404 NOT_FOUND` |
| can see it but aren't allowed to change it | `403 PERMISSION_DENIED` |

A hidden note deliberately looks *identical* to a missing one. If hidden
notes returned 403 and missing ones 404, anyone could work out which ids are
real. So a stranger opening someone's private permalink is told "not found",
not "not authorized". 403 only appears once you've already been allowed to
see the note, so it leaks nothing.

## Setup

```
pip3 install -r requirements.txt
```

Credentials live in the `.env` file at the repo root (already git-ignored):

```
Supabase_URL=https://<your-project>.supabase.co
Supabase_Service_Key=<your service_role / secret key>
```

**Use the service key, not the anon key.** The anon key is public by design
(it ships inside any front end) and is blocked from these tables. The service
key bypasses Row Level Security, so it must only ever live in `.env` on the
server -- never commit it, never send it to a browser.

### Create the tables

Open your Supabase project, go to **SQL Editor**, paste in all of
`schema.sql`, and run it. It creates `profiles`, `notes` and `note_shares`, a
trigger that makes a `profiles` row whenever someone signs up, and switches
Row Level Security on.

### Make the first super-admin

Nobody can be promoted through the API (promoting needs a super-admin), so
the first one is set by hand, once. Sign up first, then in the SQL Editor:

```sql
update profiles set role = 'superAdmin' where email = 'you@example.com';
```

## Run the tests

```
pytest
```

The tests need no network and no `.env`: `tests/fake_repository.py` is an
in-memory stand-in for the database, and `tests/test_repository.py` fails if
it ever stops matching the real `repository.py`.

## Run the API

```
python3 app.py        # http://127.0.0.1:5001
```

Every request needs `Authorization: Bearer <access token>`, the token
Supabase Auth returns when a user logs in.

| Method | Path | Who | Result |
|---|---|---|---|
| POST | `/notes` | any user | create a note (`201`) |
| GET | `/notes` | any user | notes you can see |
| GET | `/notes/<id>` | anyone who can see it | one note -- the permalink |
| PATCH | `/notes/<id>` | owner | update |
| DELETE | `/notes/<id>` | owner | delete (`204`) |
| POST | `/notes/<id>/shares` | owner | share with `{"email": "..."}` (`201`) |
| DELETE | `/notes/<id>/shares/<userId>` | owner | revoke access (`204`) |
| GET | `/admin/notes` | super-admin | every note |

A note looks like:

```json
{
  "id": "3f9a1c7e-...", "ownerId": "8b2d...", "title": "Trip ideas",
  "body": "Lisbon in May", "url": "https://example.com", "isPublic": false,
  "createdAt": "2026-09-19T18:43:00+00:00", "updatedAt": "2026-09-19T18:43:00+00:00"
}
```

Errors always look like `{"error": {"code": "NOT_FOUND", "message": "..."}}`
with codes `UNAUTHORIZED` (401), `BAD_REQUEST` (400), `PERMISSION_DENIED`
(403) and `NOT_FOUND` (404).

## Things worth knowing

- **The role comes from the database, never from the request.** `auth.py`
  loads it from the `profiles` table. It is never read from the request body
  or from the token's `user_metadata`, which the user can edit themselves.
- **`url` must be `http` or `https`.** A stored `javascript:` URL would run
  script as soon as a front end rendered it as a link.
- **Sharing tells you if an email isn't registered.** A share to an unknown
  address returns `400`, which lets a logged-in owner check whether an
  address has an account. The alternative -- silently doing nothing -- is a
  confusing experience, so this is a deliberate trade-off.
- **`GET /notes` loads every note and filters in Python**, so `canView`
  stays the single source of truth. Fine here; a large deployment would push
  the same rule into a SQL query.

## Not built yet

- **Row Level Security policies.** RLS is switched on with *no* policies, so
  browsers (anon and logged-in-user keys) can read and write nothing
  directly -- only this backend can. Policies mirroring `canView` / `canEdit`
  are only needed if a future front end should talk to Supabase directly.
- **Listing who a note is shared with.** You can share and revoke, but there
  is no `GET /notes/<id>/shares` yet, so a front end can't display the list.
- **Sign-up and login endpoints.** The front end will use Supabase Auth
  directly for those.
