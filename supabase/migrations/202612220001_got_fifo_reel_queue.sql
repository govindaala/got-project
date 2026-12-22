create table if not exists public.got_reel_queue (
  queue_id text primary key,
  scheduled_for timestamptz not null,
  state text not null default 'queued' check (state in ('queued','running','published','failed')),
  github_run_id bigint,
  started_at timestamptz,
  finished_at timestamptz,
  attempts integer not null default 0,
  error text,
  created_at timestamptz not null default now()
);
create index if not exists got_reel_queue_fifo_idx on public.got_reel_queue (scheduled_for, queue_id) where state='queued';
create table if not exists public.got_reel_worker_state (
  singleton boolean primary key default true check (singleton),
  next_allowed_at timestamptz not null default '-infinity',
  heartbeat_at timestamptz,
  last_error text
);
insert into public.got_reel_worker_state(singleton) values (true) on conflict do nothing;
alter table public.got_reel_queue enable row level security;
alter table public.got_reel_worker_state enable row level security;
revoke all on public.got_reel_queue, public.got_reel_worker_state from anon, authenticated;
grant all on public.got_reel_queue, public.got_reel_worker_state to service_role;

create or replace function public.got_enqueue_daily_slots(p_day date)
returns integer language plpgsql security invoker set search_path=public,pg_temp as $$
declare inserted_count integer;
begin
 insert into public.got_reel_queue(queue_id,scheduled_for)
 select to_char(p_day,'YYYY-MM-DD')||'-'||s.hhmm,
        ((p_day::text||' '||s.hhmm)::timestamp at time zone 'Asia/Kolkata')
 from (values ('0500'),('0800'),('1200'),('1500'),('2000')) s(hhmm)
 on conflict(queue_id) do nothing;
 get diagnostics inserted_count=row_count;
 return inserted_count;
end; $$;

create or replace function public.got_claim_next(p_now timestamptz default now())
returns setof public.got_reel_queue language plpgsql security invoker set search_path=public,pg_temp as $$
declare picked public.got_reel_queue; expired_count integer;
begin
 perform pg_advisory_xact_lock(175,20261222);
 update public.got_reel_queue set state='failed',finished_at=p_now,
   error=coalesce(error,'Worker lease expired after 8 hours')
 where state='running' and started_at<p_now-interval '8 hours';
 get diagnostics expired_count=row_count;
 if expired_count>0 then
  update public.got_reel_worker_state set next_allowed_at=p_now+interval '1 hour',
   heartbeat_at=p_now,last_error='A production lease expired after 8 hours'
  where singleton=true;
  return;
 end if;
 if exists(select 1 from public.got_reel_queue where state='running') then return; end if;
 if (select next_allowed_at from public.got_reel_worker_state where singleton)>p_now then return; end if;
 select * into picked from public.got_reel_queue where state='queued' and scheduled_for<=p_now
 order by scheduled_for,queue_id for update skip locked limit 1;
 if not found then return; end if;
 update public.got_reel_queue set state='running',started_at=p_now,finished_at=null,
   attempts=attempts+1,error=null where queue_id=picked.queue_id returning * into picked;
 return next picked;
end; $$;

create or replace function public.got_release_claim(p_queue_id text,p_error text)
returns boolean language plpgsql security invoker set search_path=public,pg_temp as $$
declare changed integer;
begin
 update public.got_reel_queue set state='queued',started_at=null,error=left(coalesce(p_error,'Dispatch failed'),2000)
 where queue_id=p_queue_id and state='running';
 get diagnostics changed=row_count;
 return changed=1;
end; $$;

create or replace function public.got_finish_job(p_queue_id text,p_run_id bigint,p_conclusion text,p_error text default null,p_now timestamptz default now())
returns boolean language plpgsql security invoker set search_path=public,pg_temp as $$
declare changed integer; final_state text;
begin
 final_state:=case when lower(p_conclusion)='success' then 'published' else 'failed' end;
 update public.got_reel_queue set state=final_state,github_run_id=p_run_id,finished_at=p_now,
  error=case when final_state='failed' then left(coalesce(p_error,p_conclusion,'Production failed'),2000) else null end
 where queue_id=p_queue_id and state='running';
 get diagnostics changed=row_count;
 if changed=1 then
  update public.got_reel_worker_state set next_allowed_at=p_now+interval '1 hour',
   heartbeat_at=p_now,last_error=case when final_state='failed' then left(coalesce(p_error,p_conclusion,'Production failed'),2000) else null end
  where singleton=true;
 end if;
 return changed=1;
end; $$;

create or replace function public.got_worker_heartbeat(p_error text default null)
returns void language sql security invoker set search_path=public,pg_temp as $$
 update public.got_reel_worker_state set heartbeat_at=now(),last_error=left(p_error,2000) where singleton=true;
$$;

revoke all on function public.got_enqueue_daily_slots(date),public.got_claim_next(timestamptz),
 public.got_release_claim(text,text),public.got_finish_job(text,bigint,text,text,timestamptz),
 public.got_worker_heartbeat(text) from public,anon,authenticated;
grant execute on function public.got_enqueue_daily_slots(date),public.got_claim_next(timestamptz),
 public.got_release_claim(text,text),public.got_finish_job(text,bigint,text,text,timestamptz),
 public.got_worker_heartbeat(text) to service_role;
