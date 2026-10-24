# NoteShare: handoff

Everything the next person needs to pick this project up: what exists, how it
works, the full API, how to build a front end on it, and what is still missing.
`README.md` is the short setup guide; this is the complete picture.

## 1. Status at a glance

**Built and working:** a backend-only JSON API for writing notes and sharing
them with specific people, with a super-admin who can read every note.
Supabase provides the database and logins. A React front end lives in `web/`
(section 7); it was built after the first version of this handoff.

| | |
|---|---|
| Language / framework | Python 3, Flask |
| Database + auth | Supabase (Postgres + Supabase Auth) |
| Tests | 219 total: 167 offline, 42 live database-policy tests, 10 live end-to-end tests. All pass. The front end has no automated tests; it was checked by hand. |
| Branch | `noteshare-backend` (pushed, **not yet merged into `main`**) |
| Location | `Mini-Projects/NoteShare/` |

**CORS:** the API still sends no CORS headers. The front end avoids the problem in
development with a Vite proxy; a deployment would need CORS or a same-origin
setup (section 7).

## 2. What it does

- Users sign up and log in through **Supabase Auth** (the front end does this
  directly, not through this API).
- A user writes **notes** (title, body, optional URL).
- The owner **shares** a note with another registered user by email. The
  recipient can then read it but never change it.
- A note can be made **public**: any logged-in user can read it.
- A **super-admin** can read every note and every note's guest list, but cannot
  edit, delete or share anyone else's notes.
- A note's link is just `/notes/<id>`. The URL grants nothing by itself: whoever
  is logged in when they open it decides the answer.

## 3. Set up and run

```
cd Mini-Projects/NoteShare
pip3 install -r requirements.txt     # pytest, flask, supabase, python-dotenv (unpinned)
pytest                               # offline, no network, no .env needed
python3 app.py                       # API on http://127.0.0.1:5001
```

Credentials live in **one `.env` file at the repo root** (git-ignored, verified
untracked). The names are case-sensitive:

```
Supabase_URL=https://<project>.supabase.co
Supabase_Anon_Key=<publishable key>        # public by design; the server AND the front end use it
Supabase_Service_Key=<secret key>          # sb_secret_...; live tests and admin work ONLY
```

**The running server no longer uses the service key.** `repository.makeRepository(token)`
builds a client from the anon key and attaches the caller's login token, so every
query runs as that user under Row Level Security. The service key bypasses RLS and
gives full database access; it is now needed only by the live tests (to create and
delete throwaway users) and for your own work in the Supabase dashboard. Keep it in
`.env` and nowhere else: never committed, never in a browser, never in chat.

Notes on running it:
- Port is **5001**, not 5000 (macOS AirPlay and the other mini-projects use 5000).
- `debug=False` on purpose: Flask's debugger can run code from a browser, and this
  process handles every user's login token.
- `python3 app.py` is Flask's development server. Do not use it in production
  (section 10, item 5).

## 4. Architecture

Layered the same way as `Wordle/` and `Checkers/`: each layer only knows the
one below it.

```
app.py          HTTP routes, JSON in and out, status codes
  auth.py         "Authorization: Bearer <token>"  ->  the logged-in actor
  notes.py        the operations; checks permission before touching anything
    permissions.py  canView / canEdit / canViewShares: the security core
    repository.py   the ONLY file that imports Supabase
```

| File | Role |
|---|---|
| `permissions.py` | Three pure functions over plain dicts. No database, no Flask. |
| `notes.py` | Service layer. Every function takes `actor` first and raises on denial, so a forgotten check is hard to write. Defines `NoteError` -> `NotFound`, `PermissionDenied`, `BadRequest`. Also all input validation. |
| `repository.py` | Reads and writes Supabase rows. Contains no permission logic. Translates `snake_case` columns to `camelCase`. |
| `auth.py` | Turns a bearer token into `{id, email, role}`. The role is read from the `profiles` table. |
| `app.py` | Thin Flask layer. Maps `NoteError` types to HTTP status codes in one table. |
| `schema.sql` | Tables, signup trigger, Row Level Security policies, helper functions. |
| `tests/fake_repository.py` | In-memory stand-in for `repository.py`, used by the offline tests. |

**The testing seam.** `notes.py` never imports `repository.py`; it is *handed* a
`repo` object. Tests pass `FakeRepository`; `app.py` passes the real one.
`tests/test_repository.py` fails if the fake and the real repository ever have
different methods or parameters, so they cannot drift apart.

**Conventions to keep** (they match the rest of this repo): `camelCase` for
Python functions and variables, `snake_case` only inside SQL; plain `dict`s
instead of classes for data; plain pytest functions with `# ----- section -----`
banners and `is True` style assertions; docstrings that explain *why*. Every
feature here was written test-first (red, then green).

## 5. The security model

There are two kinds of "role", and they live in different places:

- **Global role**, on the account: `user` or `superAdmin`. Stored in
  `profiles.role`.
- **Relationship to one note**: owner, shared-with, or none. Derived from
  `notes.owner_id` and the `note_shares` table, never stored as a label.

### The rules (`permissions.py`)

| Question | Yes if any of these is true |
|---|---|
| `canView(actor, note, sharedUserIds)` | actor is a super-admin, **or** owns the note, **or** the note is public, **or** the note was shared with them |
| `canEdit(actor, note)` | actor owns the note. Covers editing, deleting and sharing |
| `canViewShares(actor, note)` | actor owns the note, **or** is a super-admin |

| Who | Reads the note | Changes / deletes / shares it | Sees its guest list |
|---|---|---|---|
| Owner | yes | yes | yes |
| Person it was shared with | yes | no | no |
| Anyone else, note is private | no | no | no |
| Anyone else, note is public | yes | no | no |
| Super-admin | yes | only if they own it | yes |

A super-admin who *owns* a note has full owner rights over it, because
`canEdit` only asks about ownership.

### 404 versus 403 (deliberate)

Every single-note operation does the same two checks, in this order:

1. Can the actor **see** the note? If not (or it doesn't exist): `404 NOT_FOUND`.
2. Can they do **this action** to it? If not: `403 PERMISSION_DENIED`.

A hidden note is indistinguishable from a missing one, so an error can never
confirm that a private id exists. The cost is that a stranger opening someone's
private permalink sees "not found", not "not authorized". That was a considered
choice (the original design wanted a 403 there; it was reversed on purpose).
403 only appears once the user has already been allowed to see the note.

### Two layers of enforcement

1. **Python** (`permissions.py` + `notes.py`) checks every request through
   this Flask API.
2. **Postgres Row Level Security** checks every database call, whether it comes
   from this API or from a client talking to Supabase directly.

The API acts as the logged-in user (not with the service key), so both layers apply
to every request: a bug in one is caught by the other. `tests/test_e2e_live.py::test_both_layers_agree`
checks the two give the same answer for every user and note. If you change a
rule in one layer, change the other.

### Never trust the client for roles

The role comes from the `profiles` table, keyed by the user id inside the
verified token. It is never read from a request body and never from the
token's `user_metadata`, which a user can edit themselves. `profiles` has no
update policy, so nobody can promote themselves.

## 6. API reference

Base URL (dev): `http://127.0.0.1:5001`. All bodies are JSON.

### Authentication

Every route requires `Authorization: Bearer <access token>`, where the token is
the **access token Supabase Auth returns at login** (`session.access_token`).
The API does not issue tokens, sign users up, or log them in.

Tokens expire (Supabase's default is about an hour). An expired or forged token
gets `401`. The front end is responsible for refreshing (section 7).

### Endpoints

| Method | Path | Who may call | Success |
|---|---|---|---|
| POST | `/notes` | any logged-in user | `201` + note |
| GET | `/me` | any logged-in user | `200` `{id, email, role}` |
| GET | `/notes` | any logged-in user | `200` `{"notes": [...]}` |
| GET | `/notes/<id>` | anyone who can view it | `200` + note |
| PATCH | `/notes/<id>` | owner | `200` + updated note |
| DELETE | `/notes/<id>` | owner | `204`, no body |
| GET | `/notes/<id>/shares` | owner, super-admin | `200` `{"shares": [...]}` |
| POST | `/notes/<id>/shares` | owner | `201` + share |
| DELETE | `/notes/<id>/shares/<userId>` | owner | `204`, no body |
| GET | `/admin/notes` | super-admin | `200` `{"notes": [...]}` |

### The note object

```json
{
  "id": "3f9a1c7e-5b2d-4a80-9c11-0d7e2a6b4f33",
  "ownerId": "8b2d1e04-...",
  "title": "Trip ideas",
  "body": "Lisbon in May",
  "url": "https://example.com",
  "isPublic": false,
  "createdAt": "2026-10-10T07:06:43.905+00:00",
  "updatedAt": "2026-10-10T07:06:43.905+00:00"
}
```

`url` is `null` when unset. Ids are UUIDs.

Every note returned by `GET /notes`, `GET /notes/<id>`, `POST`, `PATCH` and
`GET /admin/notes` also carries two read-only facts about the viewer:

- `ownerEmail`: the owner's email (looked up through the `user_emails()` database
  function, so it only appears for people you are connected to).
- `access`: why you can see it, the first that applies: `"owner"`, `"shared"`,
  `"public"`, `"admin"` (visible only because you are a super-admin). A note that is
  both shared and public reads `"shared"`.

They grant nothing; `permissions.py` still decides what you may do.

### `POST /notes`: create

Body (only `title` is required):

```json
{ "title": "Trip ideas", "body": "Lisbon in May", "url": "https://example.com", "isPublic": false }
```

Defaults: `body` `""`, `url` `null`, `isPublic` `false`. The owner is **always
the logged-in user**; sending `ownerId` (or any unknown field) is a `400`.

### `GET /notes`: list what I can see

Returns notes I own, notes shared with me, and every public note, newest first
(by `createdAt`). For a super-admin it is every note. It never errors for lack of
permission; it just filters. There is **no pagination yet**.

### `GET /notes/<id>`: the permalink

Returns the note, or `404` if I may not see it (section 5).

### `PATCH /notes/<id>`: update

Send only the fields to change, from `title`, `body`, `url`, `isPublic`. At
least one is required. `"url": null` clears the URL. `title` cannot be blank or
null. `ownerId` cannot be changed (`400`).

### `DELETE /notes/<id>`

Deletes the note and, by cascade, all its shares.

### `GET /notes/<id>/shares`: who is it shared with

```json
{ "shares": [
    { "userId": "4dc41afb-...", "email": "bob@example.com" },
    { "userId": "c41f9a02-...", "email": "carol@example.com" }
] }
```

Sorted by email; empty list if never shared. Only `userId` and `email` are
returned (a recipient's role is never exposed). A person the note was shared
with gets `403`, not the list.

### `POST /notes/<id>/shares`: share by email

Body: `{"email": "bob@example.com"}`. Response `201`:

```json
{ "noteId": "3f9a1c7e-...", "userId": "4dc41afb-...", "email": "bob@example.com" }
```

- The email is trimmed and lower-cased, then matched to a registered account.
  No such account is `400` ("No user with that email."). The person must have
  **signed up first**; there are no pending invitations.
- Sharing with yourself is `400`.
- Sharing the same note with the same person twice is harmless (still `201`).

### `DELETE /notes/<id>/shares/<userId>`: revoke

Takes the **user id** (from the shares list), not an email. Revoking someone who
never had access is harmless (`204`).

### `GET /admin/notes`

Every note in the system. A non-admin gets `403`.

### Validation limits

| Field | Rule |
|---|---|
| `title` | required, a non-blank string, up to **200** characters (trimmed) |
| `body` | a string, up to **10,000** characters |
| `url` | `null`, or a string up to **2,000** characters starting `http://` or `https://`. Anything else (`javascript:`, `ftp:`) is rejected, because a stored `javascript:` link would run script once a front end renders it as a link |
| `isPublic` | must be a real boolean. The string `"false"` is rejected, since it is truthy and would publish the note |

### Errors

Every error from a route has this shape:

```json
{ "error": { "code": "NOT_FOUND", "message": "Note not found." } }
```

| Status | `code` | When |
|---|---|---|
| 400 | `BAD_REQUEST` | invalid or missing input; unknown field; unregistered share email; sharing with yourself; empty PATCH; body not a JSON object |
| 401 | `UNAUTHORIZED` | no token, malformed header, or an invalid / expired token |
| 403 | `PERMISSION_DENIED` | you can see it but may not do that |
| 404 | `NOT_FOUND` | doesn't exist, **or** you may not see it; also any malformed (non-UUID) note id |

**Not covered by that shape:** unknown URLs (`404`) and wrong methods (`405`)
return Flask's default **HTML** page, and an unexpected server error returns an
HTML `500`. A front end should not assume every error body is JSON.

## 7. The front end (`web/`)

React 19 + TypeScript + Vite + plain CSS, in the same shape as `Checkers/web`. No
router, state or UI library: a ~30-line `route.ts` reads the address bar.

```
python3 app.py                          # API on :5001
cd web && npm install && npm run dev   # site on http://127.0.0.1:5173
npm run typecheck && npm run lint && npm run build
```

**Look:** "Passed notes". Notes are folded notebook paper; the handwritten line
(`From alice@...`, `To: bob@...`, `Kept to myself`) is the permission model made
visible (`src/handwriting.ts`). Opening a note unfolds it once (turned off under
reduced motion).

**Screens:** log in / create account, the pile (tabs: Mine, Passed to me, Public),
write / edit, an opened note with its guest list (`Pass to`, `Take back`), and an
admin list for super-admins. `/notes/<id>` is a real link: signed out you see the
log-in screen and, once in, land on that note.

**CORS:** in development Vite forwards `/api/...` to Flask and strips the `/api`
(`web/vite.config.ts`), so the browser sees one origin. It is `/api` and not
`/notes` because `/notes/<id>` is also a page in the app. A deployment still needs
either CORS headers on the API or the site and API served from one origin.

**Secrets:** `vite.config.ts` hands the browser only `Supabase_URL` and
`Supabase_Anon_Key` (via `define`). Do not switch to `envPrefix: 'Supabase_'`: that
would bundle the service key too. The built bundle contains the text `sb_secret_`
once, which is supabase-js's own prefix check, not a key.

**Choices worth knowing:**
- An owner's note in the pile says `From me` (or `Pinned up for anyone`), not who it
  was passed to, because that would need one guest-list request per note. The
  opened note shows the real guest list.
- A 404 on a note says "doesn't exist, or it wasn't passed to you", because the
  server cannot (and should not) say which.
- The admin screen lists every note with its owner; open one to see its guest list.

### What the front end needs

Only two public values: the Supabase **URL** and the **anon key**. Never the
service key.

### Sign up, log in, call the API

Signup and login go straight to Supabase Auth (`@supabase/supabase-js`, v2).
A database trigger creates the matching `profiles` row (role `user`) on signup.

```js
import { createClient } from '@supabase/supabase-js'

const supabase = createClient(SUPABASE_URL, SUPABASE_ANON_KEY)

await supabase.auth.signUp({ email, password })
await supabase.auth.signInWithPassword({ email, password })

// One helper that attaches a fresh token to every call.
async function api(path, options = {}) {
  const { data: { session } } = await supabase.auth.getSession() // refreshes an expiring token
  const response = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${session.access_token}`,
      ...options.headers,
    },
  })
  if (response.status === 204) return null
  const body = await response.json()          // error bodies are JSON for routes, HTML for unknown URLs
  if (!response.ok) throw Object.assign(new Error(body.error.message),
                                        { code: body.error.code, status: response.status })
  return body
}

const { notes } = await api('/notes')
await api('/notes', { method: 'POST', body: JSON.stringify({ title: 'Trip ideas' }) })
await api(`/notes/${id}/shares`, { method: 'POST', body: JSON.stringify({ email }) })
```

I have not run this snippet; it follows the supabase-js v2 API and this
API's contract. Treat it as a starting point.

### Handling the permalink

When a user opens `/notes/<id>` in the front end, call `GET /notes/<id>`:
`200` shows the note, `404` shows "not found or you don't have access"
(it genuinely cannot tell which), and `401` sends them to log in.

## 8. Database

Project: your Supabase project (the one in `.env`). Three tables in `public`:

```
profiles     id (= auth.users.id), email, role ('user' | 'superAdmin'), created_at
notes        id, owner_id, title, body, url, is_public, created_at, updated_at
note_shares  note_id, user_id, created_at          primary key (note_id, user_id)
```

- Deleting a user cascades to their profile, notes and shares; deleting a note
  cascades to its shares.
- A trigger on `auth.users` (`handle_new_user`) creates the profile on signup.
  `EXECUTE` on it is revoked from `public`, `anon` and `authenticated` so it is
  not callable over the API.
- **RLS is on for every table**, with policies mirroring `permissions.py`:

| Policy | Mirrors |
|---|---|
| `notes: read what you may view` | `canView` |
| `notes: create as yourself` | notes belong to their creator |
| `notes: owner updates` (with `WITH CHECK`) | `canEdit`; stops changing `owner_id` |
| `notes: owner deletes` | `canEdit` |
| `note_shares: read yours or those on your notes` | `canViewShares` |
| `note_shares: owner shares` / `owner revokes` | only the owner shares |
| `profiles: read your own` / `super-admin reads all` | no update policy, so no self-promotion |

- **The `private` schema.** A `notes` policy must look in `note_shares` and a
  `note_shares` policy must look in `notes`; written directly, Postgres stops
  with "infinite recursion detected in policy". Three small `security definer`
  helpers (`private.is_super_admin`, `is_note_owner`, `is_note_shared_with_me`)
  do the lookups without RLS. They live in `private` because everything in
  `public` is callable at `/rest/v1/rpc/...`. Their `search_path` is pinned.
- A blocked `SELECT`, `UPDATE` or `DELETE` under RLS does **not** raise; it just
  affects zero rows. Only a blocked `INSERT` raises.

- **Two email lookup functions in `public`** (callable over `rpc()`): 
  `find_user_by_email(lookup_email)` and `user_emails(user_ids)`. Both are
  `security definer`, pin `search_path`, are granted to `authenticated` only, and never
  return a role. `user_emails` returns only yourself, owners of notes you can see, and
  people your own notes are shared with (a super-admin sees everyone). Applied as the
  migration `noteshare_email_lookup_functions`.

### Creating the first super-admin

Nobody can be promoted through the API (promoting needs a super-admin), so the
first one is set by hand, once. Sign up first, then in the Supabase SQL Editor:

```sql
update profiles set role = 'superAdmin' where email = 'you@example.com';
```

There is no endpoint to promote or demote anyone after that.

### How the live database was built

`schema.sql` is the source of truth. The live project was built by applying it
in three migrations (`noteshare_initial_schema`,
`noteshare_lock_down_handle_new_user`, `noteshare_rls_policies`). **`schema.sql`
has never been run as a single script on a brand-new database.** It is the same
SQL, but if you rebuild from scratch, run it in the SQL Editor and then run the
live tests (below) to confirm.

## 9. Testing

| Tier | Count | Command | Needs |
|---|---|---|---|
| Offline | 143 | `pytest` | nothing: no network, no `.env` |
| Live: database policies | 29 | `NOTESHARE_LIVE_TESTS=1 pytest tests/test_rls_live.py` | `.env` with all three keys |
| Live: end to end | 8 | `NOTESHARE_LIVE_TESTS=1 pytest tests/test_e2e_live.py` | same |
| Everything | 180 | `NOTESHARE_LIVE_TESTS=1 pytest` | same (about 3 minutes) |

- The live tests create four throwaway users and delete them afterwards.
  Confirmed afterwards: zero leftover users, notes or shares.
- `test_schema.py` (offline) guards `schema.sql` against easy mistakes: a table
  with no policy, a policy open to the anon key, a user-updatable profile, a
  helper function in `public`.
- `test_e2e_live.py` starts the real server as its own process, logs in as real
  Supabase users, and talks to it over HTTP. Its `test_both_layers_agree`
  compares the API with the database's own RLS for every user and note.
- **TDD workflow used throughout:** write the failing test, watch it fail for
  the right reason, write the least code to pass, repeat layer by layer
  (permissions, service, repository, route).

## 10. Known gaps and suggested next steps

Roughly in the order I would do them.

1. **CORS for deployment** (development uses the Vite proxy; section 7).
2. ~~No `GET /me`~~ done. ~~The notes list lacks context~~ done (`ownerEmail`, `access`).
3. **Front-end tests.** The site was checked by hand, with no automated tests.
4. **No pagination** on `GET /notes` or `/admin/notes`. `listNotes` loads every
   note and filters in Python so `canView` stays the single source of truth.
   Fine for a learning project; at scale, push the rule into a SQL query.
5. **Production serving.** Run behind a real WSGI server (for example
   gunicorn), not `app.run`. Nothing is deployed anywhere yet.
6. **Consistent JSON errors.** Make unknown URLs, wrong methods and unexpected
   500s return the same `{"error": {...}}` shape instead of HTML.
7. **No rate limiting.** The unregistered-email `400` on sharing lets any
   logged-in user probe whether an address has an account (a deliberate
   trade-off; a silent no-op would be a confusing experience). Rate limiting
   would soften it.
8. **No role management.** Promoting or demoting a super-admin is manual SQL.
9. **Features deliberately left out:** per-share roles (an `editor` that can
   change a note; it would be a `role` column on `note_shares` plus a
   `canEdit` change), groups or teams, share links with tokens, invitations to
   people who haven't signed up, search, and an audit log.
10. **Supabase Auth settings are unchecked.** Whether new signups must confirm
    their email, password rules, and the token lifetime are project settings I
    never inspected. The tests create users with the email pre-confirmed.

## 11. Gotchas

- **Names in `.env` are case-sensitive.** `Supabase_Url` is not `Supabase_URL`;
  the code reads the exact names in section 3. An early version of the file had
  the wrong case and a legacy *anon* key stored under the service-key name.
- **The anon key alone reads nothing.** `app.py` uses it *plus the caller's token*,
  which is what lets RLS see who is asking. Never build a repository without a token.
- **Other people's emails come only from two database functions**
  (`find_user_by_email`, `user_emails`; section 8 and `schema.sql`). A new feature that
  needs another user's profile must go through one of them or add a similarly narrow one;
  do not loosen the `profiles` policies.
- **Live tests can leave a throwaway user behind** if a run dies halfway (a database
  timeout did this once). They are named `ns-rls-*`, `ns-e2e-*`; delete any you find.
- **A new-style `sb_secret_...` key works with `supabase-py` 2.28**; no legacy
  JWT key is needed.
- **Blocked RLS reads and updates are silent** (zero rows), which can look like
  a bug in a test or a front end. Check for an empty result, not an error.
- **`python-dotenv` finds `.env` by walking up** from `repository.py`, so the
  repo-root file is picked up without a path.
- **The database is shared.** The same Supabase project also holds an unrelated
  `research` schema (11 tables) that this work did not create. NoteShare only
  touches `public` and `private`. The Supabase security advisor flags that
  schema (RLS on with no policies, and one table with RLS off) and also a
  Supabase-installed function, `public.rls_auto_enable()` (an event trigger that
  auto-enables RLS on new tables). None of these affect NoteShare; the advisor
  reports nothing outstanding for its tables.
- **Unrelated untracked folder:** `Mini-Projects/EventRSVP/` is not part of this
  project and was deliberately left out of every commit.

## 12. Where things came from

For context on why it looks the way it does:

- Started as "role permissioning for sharing links". It became *notes* because
  the described behavior (a link to a note that only permitted users can open)
  was always about notes.
- The permission model was simplified on purpose, from a table of roles and
  capabilities down to the three functions above.
- Python-only enforcement was chosen first (testable without a database), then
  Row Level Security was added as a second layer once the Python rules were green.
- Commits on `noteshare-backend`: the backend itself, the RLS policies, then the
  shares list plus the end-to-end test.
