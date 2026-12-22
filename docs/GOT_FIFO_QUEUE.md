# GOT Science Reel FIFO queue

The queue is stored in the existing Supabase project `ogzrrejtjueeqfedtecv`. The migration
`supabase/migrations/20261222085507_got_fifo_reel_queue.sql` creates a private-to-service-role
queue and worker-state row. It has already been applied to the connected project.

## Daily IST slots

The worker reconciles these five deterministic slots every five minutes:

- 05:00
- 08:00
- 12:00
- 15:00
- 20:00

On the first activation day, only slots at or after the activation time are inserted (so the system does not try to replay that morning's missed slots); subsequent days get all five slots. A unique date/slot key prevents duplicate enqueue when GitHub cron runs late or repeats.
A single Postgres advisory lock plus row locking claims only the oldest due item. A running
production job blocks every later item. After production finishes—successfully or with a
definitive failure—the database sets a one-hour cooldown. Failed items remain in history as
`failed` and are no longer active. A worker lease older than eight hours is marked failed
so the queue cannot remain blocked forever.

## GitHub setup

Both workflows use the existing `YT_TOKEN_ID` environment and existing
`SUPABAS_API_KEY` secret. That key must be the Supabase **service-role** key (not the
publishable/anon key), because the SQL grants queue RPC access only to `service_role`.
The production workflow's existing Instagram upload already uses this same secret.

After PR #175 is merged into `main`, GitHub Actions enables
`.github/workflows/got-science-reel-fifo-worker.yml`. It checks every five minutes and
dispatches the existing parallel production workflow with publishing enabled and the queue
slot ID. The production workflow finalizer records success/failure and starts the cooldown.

## Operational limits

GitHub scheduled workflows can start late; the queue catches up without reordering. GitHub
Actions and Kaggle are not guaranteed always-on services. If GitHub Actions is disabled,
the repository is inactive, or a required secret/API is unavailable, dispatch pauses until
the worker runs successfully again. The worker does not burn Kaggle GPU while waiting.
A production run stuck for over eight hours is side-tracked as failed; the next queue item
can proceed after the normal one-hour cooldown.

The database heartbeat and last error are stored in `got_reel_worker_state`; individual
slot state and error details are in `got_reel_queue`.
