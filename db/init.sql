create extension if not exists "uuid-ossp";

create table if not exists caller_memory (
  user_email text primary key,
  user_id text,
  last_query text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_caller_memory_user_id on caller_memory(user_id);

create table if not exists approval_requests (
  approval_id uuid primary key,
  thread_id text not null,
  call_id text not null,
  user_email text not null,
  comparison_table text not null,
  approved boolean,
  reviewer_comment text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_approval_thread_id on approval_requests(thread_id);
create index if not exists idx_approval_call_id on approval_requests(call_id);

create or replace function set_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists trg_caller_memory_updated_at on caller_memory;
create trigger trg_caller_memory_updated_at
before update on caller_memory
for each row execute function set_updated_at();

drop trigger if exists trg_approval_requests_updated_at on approval_requests;
create trigger trg_approval_requests_updated_at
before update on approval_requests
for each row execute function set_updated_at();
