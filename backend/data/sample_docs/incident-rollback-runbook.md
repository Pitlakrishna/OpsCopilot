# Incident Rollback Runbook (Synthetic)

## Section 4.1: Traffic Rollback Triggers
All production microservices in the checkout and payments namespaces are monitored on 1-minute sliding windows. An automated rollback evaluation begins whenever p95 latency exceeds 900 ms for 3 consecutive minutes or when HTTP 5xx error budgets burn faster than 10x baseline.

## Section 4.2: HTTP 503 Rollback Threshold
Any sustained 503 error rate exceeding 5.0% for 2 minutes requires an immediate traffic rollback to the prior verified revision and a pgbouncer pool reset. On-call engineers should execute `kubectl rollout undo deployment/checkout-api -n prod` and confirm pod readiness probes return HTTP 200 across all availability zones.

## Section 4.3: Post-Rollback Verification
After reverting the deployment revision, monitor checkout-api error rate for 10 minutes until HTTP 503 falls below 0.5% and p95 latency stabilizes near the 84 ms baseline. Escalate to the database reliability team if active pgbouncer connections remain above 85% saturation.
