-- Beta waitlist table for collecting emails
create table if not exists beta_waitlist (
  id uuid primary key default gen_random_uuid(),
  email text unique not null,
  source text default 'clat',
  created_at timestamptz default now()
);

-- Enable RLS
alter table beta_waitlist enable row level security;

-- Allow anonymous inserts (for waitlist signups without auth)
drop policy if exists "Allow anonymous insert" on beta_waitlist;
create policy "Allow anonymous insert" on beta_waitlist
  for insert
  with check (true);

-- No select/update/delete from client — only via service role or dashboard
