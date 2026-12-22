# PostgreSQL & PgBouncer Pool Tuning Guide (Synthetic)

## Section 1: Connection Pool Limits
Each checkout-api deployment runs 4 active pods in production. To prevent PostgreSQL primary connection exhaustion, pgbouncer is configured in transaction pooling mode with `default_pool_size = 25` per pod and a global ceiling of `max_client_conn = 100` active server connections on the checkout cluster.

## Section 2: Diagnosing pg_pool_exhausted
When checkout-api logs `pg_pool_exhausted` or `timeout_acquire_conn after 1200 ms`, inspect active idle-in-transaction queries via `pg_stat_activity`. Common causes include unindexed batch updates, missing statement timeouts (`statement_timeout = 3000ms`), or connection leaks introduced in new application releases.

## Section 3: Pool Reset Procedure
To drain stuck connections safely, reload pgbouncer with `RELOAD;` and issue `PAUSE checkout_db;` followed by `RESUME checkout_db;` once active wait queues clear. Never raise `max_connections` above 120 on the primary instance without increasing shared memory buffers.
