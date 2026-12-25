from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS service_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    service TEXT NOT NULL,
    p95_latency_ms REAL NOT NULL,
    error_rate_pct REAL NOT NULL,
    http_503_count INTEGER NOT NULL,
    db_pool_active INTEGER NOT NULL,
    db_pool_max INTEGER NOT NULL,
    requests_per_min INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_service_metrics_service_ts
    ON service_metrics (service, timestamp);

CREATE TABLE IF NOT EXISTS service_errors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    service TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    error_code TEXT NOT NULL,
    message TEXT NOT NULL,
    severity TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_service_errors_service_ts
    ON service_errors (service, timestamp);
"""


# Reference anchor day so timestamps match realistic 24h incident analysis
ANCHOR_END_UTC = datetime(2026, 12, 16, 23, 55, 0, tzinfo=timezone.utc)


def _generate_seed_metrics() -> list[tuple]:
    """Build deterministic 24h metrics across core services with a 14:20 UTC spike."""
    rows: list[tuple] = []
    start = ANCHOR_END_UTC - timedelta(hours=23, minutes=55)

    services = {
        "checkout-api": {"base_p95": 84.0, "pool_base": 42, "pool_max": 100, "rpm": 1240},
        "payments-gw": {"base_p95": 112.0, "pool_base": 28, "pool_max": 80, "rpm": 680},
        "auth-service": {"base_p95": 38.0, "pool_base": 18, "pool_max": 60, "rpm": 1950},
        "worker-rag": {"base_p95": 165.0, "pool_base": 12, "pool_max": 40, "rpm": 190},
    }

    # 24 hourly buckets + fine-grained 5-minute buckets around 14:00-14:40 UTC
    timestamps: list[datetime] = []
    for hour in range(24):
        ts = start.replace(minute=0, second=0) + timedelta(hours=hour)
        if ts.hour == 14:
            for minute in range(0, 60, 5):
                timestamps.append(ts.replace(minute=minute))
        else:
            timestamps.append(ts)

    for ts in timestamps:
        iso_ts = ts.strftime("%Y-%m-%dT%H:%M:%SZ")
        is_spike = ts.hour == 14 and 15 <= ts.minute <= 25
        is_peak = ts.hour == 14 and ts.minute == 20

        for svc, cfg in services.items():
            p95 = cfg["base_p95"] + ((ts.hour * 3 + ts.minute) % 7) - 3
            err_pct = 0.2
            cnt_503 = 0
            pool_active = cfg["pool_base"] + (ts.hour % 6)
            rpm = cfg["rpm"] + ((ts.hour * 17) % 120)

            if svc == "checkout-api" and is_spike:
                if is_peak:
                    p95 = 1420.0
                    err_pct = 18.4
                    cnt_503 = 228
                    pool_active = 100
                else:
                    p95 = 890.0
                    err_pct = 9.2
                    cnt_503 = 94
                    pool_active = 96
            elif svc == "payments-gw" and is_spike:
                p95 = 640.0 if is_peak else 410.0
                err_pct = 4.6 if is_peak else 2.1
                cnt_503 = 18 if is_peak else 7
                pool_active = 68 if is_peak else 52

            rows.append(
                (
                    iso_ts,
                    svc,
                    round(p95, 2),
                    round(err_pct, 2),
                    cnt_503,
                    pool_active,
                    cfg["pool_max"],
                    rpm,
                )
            )
    return rows


def _generate_seed_errors() -> list[tuple]:
    """Build deterministic recent error events matching OpsCopilot incident scenarios."""
    day = ANCHOR_END_UTC.strftime("%Y-%m-%d")
    return [
        (
            f"{day}T14:21:02Z",
            "checkout-api",
            503,
            "pg_pool_exhausted",
            "503 pg_pool_exhausted: max 100 connections active across 4 pods after v2.14.3",
            "critical",
        ),
        (
            f"{day}T14:20:14Z",
            "checkout-api",
            503,
            "timeout_acquire_conn",
            "503 timeout_acquire_conn after 1200 ms waiting on pgbouncer primary pool",
            "critical",
        ),
        (
            f"{day}T14:19:48Z",
            "payments-gw",
            504,
            "upstream_timeout",
            "504 upstream_timeout waiting on checkout-api /v2/authorize",
            "warning",
        ),
        (
            f"{day}T11:04:19Z",
            "auth-service",
            429,
            "rate_limit_exceeded",
            "429 rate_limit_exceeded on /oauth/token from burst client ip-10.42.8.19",
            "warning",
        ),
        (
            f"{day}T08:42:05Z",
            "worker-rag",
            502,
            "qdrant_grpc_retry",
            "502 qdrant_grpc_retry succeeded on attempt 2 for collection ops_runbooks",
            "info",
        ),
        (
            f"{day}T06:15:30Z",
            "checkout-api",
            500,
            "redis_eviction_warn",
            "500 redis_eviction_warn: session cache hit rate dipped below 92%",
            "warning",
        ),
    ]


def ensure_seeded_database(
    db_path: Path,
    force_reseed: bool = False,
    seed_errors: bool = False,
) -> Path:
    """Create and seed the SQLite telemetry database if empty or missing."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        count = conn.execute("SELECT COUNT(*) FROM service_metrics").fetchone()[0]
        if force_reseed or count == 0:
            conn.execute("DELETE FROM service_metrics")
            conn.execute("DELETE FROM service_errors")
            conn.executemany(
                """
                INSERT INTO service_metrics (
                    timestamp, service, p95_latency_ms, error_rate_pct,
                    http_503_count, db_pool_active, db_pool_max, requests_per_min
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                _generate_seed_metrics(),
            )
            if seed_errors:
                conn.executemany(
                    """
                    INSERT INTO service_errors (
                        timestamp, service, status_code, error_code, message, severity
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    _generate_seed_errors(),
                )
            conn.commit()
        elif not seed_errors:
            conn.execute("DELETE FROM service_errors")
            conn.commit()
    return db_path


def get_readonly_connection(db_path: Path) -> sqlite3.Connection:
    """Open a strictly read-only SQLite connection to the telemetry database."""
    resolved = Path(db_path).resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"Telemetry database not found at {resolved}")
    conn = sqlite3.connect(f"file:{resolved.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON;")
    return conn
