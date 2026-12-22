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
   heartbeat_at=p_now,last_error='A production lease expired after 8 hours' where singleton=true;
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