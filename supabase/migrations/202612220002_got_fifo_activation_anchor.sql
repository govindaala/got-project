alter table public.got_reel_worker_state
 add column if not exists activated_at timestamptz;

create or replace function public.got_enqueue_daily_slots(p_day date)
returns integer language plpgsql security invoker set search_path=public,pg_temp as $$
declare
 activation timestamptz;
 activation_day date;
 inserted_count integer;
begin
 select activated_at into activation
 from public.got_reel_worker_state where singleton=true for update;
 if activation is null then
  update public.got_reel_worker_state set activated_at=now(),heartbeat_at=now()
   where singleton=true returning activated_at into activation;
 end if;
 activation_day := (activation at time zone 'Asia/Kolkata')::date;
 insert into public.got_reel_queue(queue_id,scheduled_for)
 select to_char(p_day,'YYYY-MM-DD')||'-'||s.hhmm,
        ((p_day::text||' '||s.hhmm)::timestamp at time zone 'Asia/Kolkata')
 from (values ('0500'),('0800'),('1200'),('1500'),('2000')) s(hhmm)
 where p_day <> activation_day
    or ((p_day::text||' '||s.hhmm)::timestamp at time zone 'Asia/Kolkata') >= activation - interval '1 hour'
 on conflict(queue_id) do nothing;
 get diagnostics inserted_count=row_count;
 return inserted_count;
end; $$;