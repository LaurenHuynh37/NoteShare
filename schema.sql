-- NoteShare schema. Three tables, plus a trigger that creates a profile
-- row whenever someone signs up through Supabase Auth.
--
-- Column names are snake_case here (Postgres convention). repository.py
-- translates to camelCase on the way out, so nothing above it sees them.

-- Mirrors auth.users and holds the one thing auth.users can't: the global
-- role. Only 'user' and 'superAdmin' exist; a person's role on a single
-- note is not stored here (it is derived -- see permissions.py).
create table profiles (
  id          uuid primary key references auth.users(id) on delete cascade,
  email       text not null unique,
  role        text not null default 'user' check (role in ('user', 'superAdmin')),
  created_at  timestamptz not null default now()
);

create table notes (
  id          uuid primary key default gen_random_uuid(),
  owner_id    uuid not null references profiles(id) on delete cascade,
  title       text not null,
  body        text not null default '',
  url         text,                          -- optional link the note is about
  is_public   boolean not null default false,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);

-- One row = "this user may view this note". The composite primary key
-- stops the same person being granted the same note twice.
create table note_shares (
  note_id     uuid not null references notes(id) on delete cascade,
  user_id     uuid not null references profiles(id) on delete cascade,
  created_at  timestamptz not null default now(),
  primary key (note_id, user_id)
);

create index on notes (owner_id);
create index on note_shares (user_id);

-- Every new auth user gets a profile with the default 'user' role, so a
-- user can never exist without one. security definer lets the trigger
-- write to profiles even though the signing-up user has no rights there;
-- search_path is pinned so the function can't be hijacked by a look-alike
-- table in another schema.
create function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (id, email)
  values (new.id, new.email);
  return new;
end;
$$;

create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

-- Supabase exposes every function in the public schema at /rest/v1/rpc/...
-- to anyone with the anon key. The trigger doesn't need that (Postgres only
-- checks EXECUTE when the trigger is created, not each time it fires), so
-- take it away -- otherwise a security definer function is callable by
-- strangers.
revoke execute on function public.handle_new_user() from public, anon, authenticated;

-- The trigger only fires for FUTURE signups. If any users already exist
-- when this script runs, give them profiles too (a no-op on a fresh project).
insert into public.profiles (id, email)
select id, email from auth.users
on conflict (id) do nothing;

-- ---------- Row Level Security ----------
--
-- Tables made by SQL start with RLS OFF, and Supabase exposes every public
-- table to anyone holding the anon key -- which is public by design (it ships
-- inside any front end). So RLS is switched on for every table. With RLS on
-- and no policy for an action, that action is refused.
--
-- The backend uses the service key, which bypasses RLS entirely, so none of
-- this changes how the Flask app behaves. The policies below are the second
-- layer: they let a browser talk to Supabase directly (anon key + the user's
-- login) and still be held to exactly the rules in permissions.py:
--
--   canView(actor, note)  ->  the SELECT policy on notes
--   canEdit(actor, note)  ->  the UPDATE and DELETE policies on notes
--   "only the owner shares" -> the INSERT and DELETE policies on note_shares
--
-- tests/test_rls_live.py proves each policy against the real database.
alter table profiles enable row level security;
alter table notes enable row level security;
alter table note_shares enable row level security;

-- Helper functions for the policies. Why they exist: a notes policy needs to
-- look in note_shares, and a note_shares policy needs to look in notes. Each
-- lookup runs that table's own policy, which looks back at the first table,
-- and Postgres stops with "infinite recursion detected in policy". These
-- functions are security definer, so they read the tables WITHOUT applying
-- RLS, which breaks the loop. They live in the `private` schema because
-- anything in `public` is callable over the API at /rest/v1/rpc/..., and
-- search_path is pinned so they can't be tricked into using a look-alike table.
create schema if not exists private;
revoke all on schema private from public, anon;
grant usage on schema private to authenticated;

create function private.is_super_admin()
returns boolean
language sql
security definer
stable
set search_path = ''
as $$
  select exists (
    select 1 from public.profiles
    where id = (select auth.uid()) and role = 'superAdmin'
  );
$$;

create function private.is_note_owner(target_note_id uuid)
returns boolean
language sql
security definer
stable
set search_path = ''
as $$
  select exists (
    select 1 from public.notes
    where id = target_note_id and owner_id = (select auth.uid())
  );
$$;

create function private.is_note_shared_with_me(target_note_id uuid)
returns boolean
language sql
security definer
stable
set search_path = ''
as $$
  select exists (
    select 1 from public.note_shares
    where note_id = target_note_id and user_id = (select auth.uid())
  );
$$;

-- Logged-in users may call the helpers (policies run as them); nobody else.
revoke execute on all functions in schema private from public, anon;
grant execute on all functions in schema private to authenticated;

-- Every policy is "to authenticated": the anon key, with no login, gets nothing.
-- (select auth.uid()) is wrapped in a select so Postgres evaluates it once per
-- query instead of once per row.

-- profiles: you can read your own row. There is deliberately NO insert, update
-- or delete policy -- profiles hold the global role, so if users could change
-- their own row anyone could make themselves a super-admin. Rows are created
-- by the signup trigger and changed only with the service key.
create policy "profiles: read your own"
  on profiles for select to authenticated
  using (id = (select auth.uid()));

create policy "profiles: super-admin reads all"
  on profiles for select to authenticated
  using (private.is_super_admin());

-- notes: the four ways to see a note, exactly as in canView -- you own it, it
-- is public, it was shared with you, or you are a super-admin.
create policy "notes: read what you may view"
  on notes for select to authenticated
  using (
    owner_id = (select auth.uid())
    or is_public
    or private.is_note_shared_with_me(id)
    or private.is_super_admin()
  );

-- You can only create notes as yourself.
create policy "notes: create as yourself"
  on notes for insert to authenticated
  with check (owner_id = (select auth.uid()));

-- canEdit is ownership only, so a shared user and a super-admin get nothing
-- here. WITH CHECK stops an owner handing the note to someone else by
-- rewriting owner_id.
create policy "notes: owner updates"
  on notes for update to authenticated
  using (owner_id = (select auth.uid()))
  with check (owner_id = (select auth.uid()));

create policy "notes: owner deletes"
  on notes for delete to authenticated
  using (owner_id = (select auth.uid()));

-- note_shares: you can see the shares you are part of and the shares on your
-- own notes (a super-admin sees all); only the owner adds or removes them.
create policy "note_shares: read yours or those on your notes"
  on note_shares for select to authenticated
  using (
    user_id = (select auth.uid())
    or private.is_note_owner(note_id)
    or private.is_super_admin()
  );

create policy "note_shares: owner shares"
  on note_shares for insert to authenticated
  with check (private.is_note_owner(note_id));

create policy "note_shares: owner revokes"
  on note_shares for delete to authenticated
  using (private.is_note_owner(note_id));

-- Email lookups ----------------------------------------------------------
-- The API acts as the signed-in user, and RLS lets a user read only their own
-- profiles row. Two things still need other people's emails: sharing a note
-- by email, and showing who a note is from / shared with. These two functions
-- answer exactly those questions and nothing more. They are security definer
-- (so they can read profiles) and live in `public` (rpc() can only call that
-- schema), so the grants below are what keep them safe: logged-in users only,
-- search_path pinned, and neither ever returns a role.

-- "Which account has this email?" One exact match, or no row.
create function public.find_user_by_email(lookup_email text)
returns table (id uuid, email text)
language sql
security definer
stable
set search_path = ''
as $$
  select p.id, p.email
  from public.profiles p
  where p.email = lower(trim(lookup_email))
  limit 1;
$$;

-- "What are these people's emails?" Only people the caller is connected to:
-- themselves, the owner of any note they can see (public, or shared with
-- them), and anyone one of their own notes is shared with. A super-admin may
-- see everyone.
create function public.user_emails(user_ids uuid[])
returns table (id uuid, email text)
language sql
security definer
stable
set search_path = ''
as $$
  select p.id, p.email
  from public.profiles p
  where p.id = any(user_ids)
    and (
      p.id = (select auth.uid())
      or private.is_super_admin()
      or exists (
        select 1 from public.notes n
        where n.owner_id = p.id
          and (n.is_public or private.is_note_shared_with_me(n.id))
      )
      or exists (
        select 1 from public.note_shares s
        join public.notes n on n.id = s.note_id
        where s.user_id = p.id and n.owner_id = (select auth.uid())
      )
    );
$$;

revoke execute on function public.find_user_by_email(text) from public, anon;
grant execute on function public.find_user_by_email(text) to authenticated;
revoke execute on function public.user_emails(uuid[]) from public, anon;
grant execute on function public.user_emails(uuid[]) to authenticated;
