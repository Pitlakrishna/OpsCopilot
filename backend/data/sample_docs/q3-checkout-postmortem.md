# Q3 Checkout Postmortem (Synthetic)

## Executive Summary
During the v2.14.3 rollout of checkout-api at 14:20 UTC, HTTP 503 errors spiked to 18.4% and p95 latency surged from 84 ms to 1,420 ms for 4 minutes. Upstream payments-gw logged 504 upstream_timeout errors on `/v2/authorize` while DB pool usage hit 100 / 100 active connections.

## Root Cause
Release v2.14.3 introduced a retry loop inside the order confirmation handler that held database transactions open across an external payment webhook call. Under normal checkout traffic, all 100 pgbouncer connections saturated within 40 seconds, triggering `pg_pool_exhausted`.

## Action Items
1. Enforce a strict 1,500 ms HTTP client timeout outside database transaction blocks.
2. Add an automated Canary gate aborting rollouts if 503 error rate crosses 3.0% for 60 seconds.
3. Require synthetic load-test verification of connection pool release before promoting builds to prod.
