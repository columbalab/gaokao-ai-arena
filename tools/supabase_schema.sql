-- Gaokao-AI-Arena 师生双盲评审云数据库建表与安全策略 (Supabase PostgreSQL)
create table if not exists public.arena_votes (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  role text not null default 'student' check (role in ('student', 'teacher', 'member')),
  rater text not null default 'anonymous' check (char_length(rater) between 1 and 80),
  answered_count integer not null check (answered_count between 1 and 50),
  total_count integer not null check (total_count between 1 and 50 and answered_count <= total_count),
  votes jsonb not null check (jsonb_typeof(votes) = 'object' and pg_column_size(votes) <= 16384),
  user_agent text check (user_agent is null or char_length(user_agent) <= 250)
);

comment on table public.arena_votes is 'Gaokao-AI-Arena human blind evaluation submissions (众从帮课题实验组)';

alter table public.arena_votes enable row level security;

revoke all on table public.arena_votes from anon, authenticated;
grant usage on schema public to anon;
grant insert (role, rater, answered_count, total_count, votes, user_agent) on table public.arena_votes to anon;

drop policy if exists "anon_submit_valid_arena_vote" on public.arena_votes;
create policy "anon_submit_valid_arena_vote"
  on public.arena_votes
  for insert
  to anon
  with check (
    role in ('student', 'teacher', 'member')
    and answered_count >= 1
    and answered_count <= total_count
    and total_count <= 50
    and jsonb_typeof(votes) = 'object'
  );

-- 增量自动存盘会话字段与 GitHub Actions 防休眠心跳表
alter table public.arena_votes
  add column if not exists session_id text not null default (gen_random_uuid())::text
  check (char_length(session_id) between 8 and 64);

create index if not exists idx_arena_votes_session_created
  on public.arena_votes (session_id, created_at desc);

grant insert (session_id, role, rater, answered_count, total_count, votes, user_agent)
  on table public.arena_votes to anon;

create table if not exists public.keepalive_heartbeat (
  id bigint generated always as identity primary key,
  pinged_at timestamptz not null default now(),
  source text not null check (char_length(source) between 1 and 40)
);

alter table public.keepalive_heartbeat enable row level security;
revoke all on table public.keepalive_heartbeat from anon, authenticated;
grant insert (source) on table public.keepalive_heartbeat to anon;

drop policy if exists "anon_insert_keepalive_ping" on public.keepalive_heartbeat;
create policy "anon_insert_keepalive_ping"
  on public.keepalive_heartbeat
  for insert
  to anon
  with check (source = 'github_actions_keepalive');
