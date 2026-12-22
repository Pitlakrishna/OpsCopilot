# Redis Eviction Surge Playbook (Synthetic)

## Section 1: Eviction Policy Summary
Session and rate-limiter caches use Redis `allkeys-lru` eviction policy with `maxmemory 4gb`. When cache hit ratio drops below 92% or `evicted_keys_per_sec` exceeds 500/s, auth-service and checkout-api experience elevated tail latency.

## Section 2: Mitigation Steps
1. Check `INFO memory` and `INFO stats` for `evicted_keys` and `keyspace_misses`.
2. Identify oversized session keys using `redis-cli --bigkeys` and verify TTLs on temporary checkout carts (default 1800s).
3. Scale the Redis replica shard memory tier or enable key compression for session payloads exceeding 16 KB.
