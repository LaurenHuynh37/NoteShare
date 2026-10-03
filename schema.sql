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

-- Row Level Security. Tables made by SQL start with RLS OFF, and Supabase
-- exposes every public table to anyone holding the anon key -- which is
-- public by design (it ships inside any front end). So RLS is switched on
-- immediately. With no policies yet, that means the anon and logged-in-user
-- keys can read and write NOTHING; only the backend's service key, which
-- bypasses RLS, can touch these tables.
--
-- The policies that let a browser talk to Supabase directly (mirroring
-- permissions.py's canView / canEdit) come in Phase 6, once the Python
-- rules are green.
alter table profiles enable row level security;
alter table notes enable row level security;
alter table note_shares enable row level security;
