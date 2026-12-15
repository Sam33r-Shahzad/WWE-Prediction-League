create extension if not exists pgcrypto;

create table if not exists public.events (
  id                 uuid primary key default gen_random_uuid(),
  slug               text not null unique,
  name               text not null,
  event_date         timestamptz not null,
  matches            jsonb not null default '[]'::jsonb,
  results_source_url text,
  status             text not null default 'upcoming'
                     constraint events_status_check check (status in ('upcoming', 'locked', 'scored')),
  results            jsonb,
  notified_at        timestamptz,
  scored_at          timestamptz,
  created_at         timestamptz not null default now()
);

create index if not exists events_status_event_date_idx on public.events (status, event_date);

create table if not exists public.predictions (
  id               uuid primary key default gen_random_uuid(),
  event_id         uuid not null references public.events (id) on delete cascade,
  discord_username text not null,
  display_name     text,
  picks            jsonb not null,
  points_awarded   int,
  correct_picks    int,
  scored           boolean not null default false,
  submitted_at     timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  constraint predictions_event_user_key unique (event_id, discord_username)
);

create index if not exists predictions_event_unscored_idx on public.predictions (event_id) where not scored;

create table if not exists public.leaderboard (
  discord_username text primary key,
  display_name     text,
  total_points     int not null default 0,
  correct_picks    int not null default 0,
  events_played    int not null default 0,
  updated_at       timestamptz not null default now()
);

create index if not exists leaderboard_rank_idx on public.leaderboard (total_points desc, correct_picks desc);

create or replace function public.increment_leaderboard_points(
  p_prediction_id uuid,
  p_points        int,
  p_correct       int
) returns boolean
language plpgsql
security definer
set search_path = public
as $$
declare
  v_username text;
  v_display  text;
begin
  update predictions
     set scored = true,
         points_awarded = p_points,
         correct_picks = p_correct
   where id = p_prediction_id
     and scored = false
  returning discord_username, display_name
       into v_username, v_display;

  if not found then
    return false;
  end if;

  insert into leaderboard as lb (discord_username, display_name, total_points, correct_picks, events_played, updated_at)
  values (v_username, coalesce(v_display, v_username), p_points, p_correct, 1, now())
  on conflict (discord_username) do update
     set total_points  = lb.total_points + excluded.total_points,
         correct_picks = lb.correct_picks + excluded.correct_picks,
         events_played = lb.events_played + 1,
         display_name  = excluded.display_name,
         updated_at    = now();

  return true;
end;
$$;

alter table public.events      enable row level security;
alter table public.predictions enable row level security;
alter table public.leaderboard enable row level security;

revoke execute on function public.increment_leaderboard_points(uuid, int, int) from public;

do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'revoke execute on function public.increment_leaderboard_points(uuid, int, int) from anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'revoke execute on function public.increment_leaderboard_points(uuid, int, int) from authenticated';
  end if;
  if exists (select 1 from pg_roles where rolname = 'service_role') then
    execute 'grant execute on function public.increment_leaderboard_points(uuid, int, int) to service_role';
  end if;
end;
$$;
