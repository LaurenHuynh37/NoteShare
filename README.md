# NoteShare

A backend for writing notes and sharing them with specific people. Users log
in with Supabase Auth, write notes, and share a note by email; a super-admin
can read every note. It has a Flask JSON API (this folder) and a React front
end in `web/` (see "The front end" below).

The rules for who may see or change a note (`permissions.py`) are two tiny
pure functions with no database and no Flask. `notes.py` enforces them,
`repository.py` is the only file that talks to Supabase, and `app.py` is a
thin Flask layer on top.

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
Supabase_Anon_Key=<your publishable / anon key>
Supabase_Service_Key=<your service_role / secret key>   # tests and admin only
```

**The running server and the front end need only the URL and the anon key.**
The server acts as whoever is logged in (it attaches their token to every
database call), so Row Level Security applies to everything it does. The
service key bypasses RLS, so it is only for the live tests (which create and
delete throwaway users) and your own admin work in the Supabase dashboard.
Never commit it, never send it to a browser.

### Create the tables

Open your Supabase project, go to **SQL Editor**, paste in all of
`schema.sql`, and run it. It creates `profiles`, `notes` and `note_shares`, a
trigger that makes a `profiles` row whenever someone signs up, switches Row
Level Security on, and adds the security policies (see below).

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

The tests in `tests/test_rls_live.py` are skipped by default, because they
check the database's own security policies and so need the real thing. To run
them (needs the three keys in `.env`; they create four throwaway users and
delete them afterwards):

```
NOTESHARE_LIVE_TESTS=1 pytest tests/test_rls_live.py
```

## Two layers of security

The rules for who may see or change a note are enforced twice:

1. **In Python** (`permissions.py`, applied by `notes.py`): every request that
   goes through this Flask backend.
2. **In the database** (Row Level Security policies in `schema.sql`): anything
   that reaches Supabase directly with the public anon key plus a user's
   login, such as a future front end that skips this backend.

The backend acts as the logged-in user (not with the service key), so both
layers apply to every request. A bug in the Python rules, or a shortcut in a
front end, still can't expose notes, because the database refuses regardless.

Because a user can read only their own `profiles` row, two small
`security definer` functions answer the questions that need other people's
emails: `find_user_by_email` (used when sharing) and `user_emails` (owner and
guest emails, limited to people you are connected to through a note). Neither
ever returns a role, and both are blocked for the anon key.

| Rule in `permissions.py` | Policy in `schema.sql` |
|---|---|
| `canView`: super-admin, owner, public, or shared | `notes: read what you may view` |
| `canEdit`: owner only | `notes: owner updates`, `notes: owner deletes` |
| Notes belong to whoever created them | `notes: create as yourself` (and `WITH CHECK` on update blocks changing the owner) |
| Only the owner shares and revokes | `note_shares: owner shares`, `note_shares: owner revokes` |
| You see shares you're in or on your notes | `note_shares: read yours or those on your notes` |
| Roles are never user-editable | `profiles` has read policies only, no update policy |

Two details worth knowing:

- **The `private` schema.** A `notes` policy has to look in `note_shares` and
  a `note_shares` policy has to look in `notes`; written directly, each lookup
  triggers the other's policy and Postgres stops with "infinite recursion".
  Small `security definer` helper functions in a `private` schema do the
  lookups without applying RLS. They live in `private` because anything in
  `public` is callable over the API.
- **Blocked reads and writes are quiet.** A `SELECT`, `UPDATE` or `DELETE`
  that RLS blocks doesn't raise an error, it just affects zero rows. Only a
  blocked `INSERT` raises. `tests/test_schema.py` (offline) catches the easy
  mistakes, like a table with no policy or a policy open to the anon key.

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
| GET | `/notes/<id>/shares` | owner, super-admin | who it's shared with: `{"shares": [{"userId", "email"}]}`, sorted by email |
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

## The front end

`web/` is a React + TypeScript app (Vite, plain CSS) . Notes look like folded notebook paper, and the handwritten
line on each one ("From alice@...", "To: bob@...") shows who can read it.

```
python3 app.py              # the API, on :5001
cd web && npm install && npm run dev    # the site, on http://127.0.0.1:5173
```

It reads `Supabase_URL` and `Supabase_Anon_Key` from the repo-root `.env`
(only those two reach the browser). Vite forwards `/api/...` to Flask, so
there is no CORS to configure in development. `GET /me` returns the logged-in
user, and every note carries `ownerEmail` and `access`
(`owner` / `shared` / `public` / `admin`) so the site can sort notes into tabs.

## Deploying (Render)

In production one process serves both the site and the API from one address,
so there is still no CORS: `server.py` sends `/api/...` to `app.py` (with the
`/api` stripped, like the Vite proxy) and everything else to the built site in
`web/dist`. Try it locally:

```
cd web && npm run build && cd ..
gunicorn server:application        # http://127.0.0.1:8000
```

`render.yaml` describes the Render service. To deploy:

1. In Render, choose **New > Blueprint** and pick this GitHub repo.
2. When asked, enter `Supabase_URL` and `Supabase_Anon_Key` (the two public
   values only -- never the service key).
3. In Supabase, **Authentication > URL Configuration**, set the Site URL to
   the `https://<name>.onrender.com` address so sign-up emails link back to it.

Every push to `main` redeploys. The free plan sleeps when idle, so the first
visit after a while takes up to a minute.

## Not built yet

- **Sign-up and login endpoints.** The front end uses Supabase Auth
  directly for those.

## Logging

The API logs to stderr under the `noteshare.*` loggers: one line per request
(method, path, status, duration, user id), a line for each note create, update,
delete, share and unshare, warnings for rejected logins and denied edits, and a
full traceback for unexpected errors (the client only sees a generic 500).
Set `LOG_LEVEL` (default `INFO`) to change the verbosity. The app itself never
logs tokens, query strings or note contents; client-supplied values are logged
escaped. A traceback from a failing dependency is logged as-is.
