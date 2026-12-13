-- Gaokao-AI-Arena 师生双盲评审云数据库建表与安全策略 (Supabase PostgreSQL)
create table if not exists public.arena_votes (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  role text not null default 'student',
  rater text not null default 'anonymous',
  answered_count int not null default 0,
  total_count int not null default 0,
  votes jsonb not null,
  user_agent text
);

-- 开启行级安全 (RLS)：允许网页匿名访客一键写入 (INSERT)，禁止公开读取/篡改/删除他人投票
alter table public.arena_votes enable row level security;

drop policy if exists "Allow anonymous insert votes" on public.arena_votes;
create policy "Allow anonymous insert votes"
  on public.arena_votes
  for insert
  to anon
  with check (true);
