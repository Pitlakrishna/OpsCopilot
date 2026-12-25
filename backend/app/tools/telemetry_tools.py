from pathlib import Path
from app.config import Settings, get_settings
from app.db.seed import ANCHOR_END_UTC, ensure_seeded_database, get_readonly_connection
from app.schemas.telemetry import (
    CitationMetadata,
    RecentErrorsResult,
    ServiceErrorRecord,
    ServiceMetricPoint,
    ServiceMetricsQueryResult,
)

SQLITE_SERVICES: tuple[str, ...] = ("checkout-api", "payments-gw", "auth-service", "worker-rag")


def _resolve_db_path(db_path: Path | None) -> Path:
    path = Path(db_path) if db_path is not None else get_settings().sqlite_db_path
    if not path.exists():
        ensure_seeded_database(path)
    return path


def query_service_metrics(
    service: str | None = None,
    hours: int = 24,
    db_path: Path | None = None,
) -> ServiceMetricsQueryResult:
    """Query p95 latency, 503 error rate, and DB pool usage from read-only SQLite telemetry.

    Args:
        service: Optional service name filter (e.g. 'checkout-api'). If omitted, queries all services.
        hours: Lookback window in hours (1 to 168). Defaults to 24.
        db_path: Optional override path to the SQLite database.
    """
    clamped_hours = max(1, min(hours, 168))
    resolved_path = _resolve_db_path(db_path)
    cutoff = (
        ANCHOR_END_UTC.replace(microsecond=0).timestamp() - clamped_hours * 3600
    )

    with get_readonly_connection(resolved_path) as conn:
        if service:
            rows = conn.execute(
                """
                SELECT timestamp, service, p95_latency_ms, error_rate_pct,
                       http_503_count, db_pool_active, db_pool_max, requests_per_min
                FROM service_metrics
                WHERE service = ?
                ORDER BY timestamp ASC
                """,
                (service,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT timestamp, service, p95_latency_ms, error_rate_pct,
                       http_503_count, db_pool_active, db_pool_max, requests_per_min
                FROM service_metrics
                ORDER BY timestamp ASC
                """
            ).fetchall()

    # Filter against the telemetry anchor window deterministically
    from datetime import datetime

    points: list[ServiceMetricPoint] = []
    for row in rows:
        ts_epoch = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).timestamp()
        if ts_epoch >= cutoff:
            points.append(
                ServiceMetricPoint(
                    timestamp=row["timestamp"],
                    service=row["service"],
                    p95_latency_ms=float(row["p95_latency_ms"]),
                    error_rate_pct=float(row["error_rate_pct"]),
                    http_503_count=int(row["http_503_count"]),
                    db_pool_active=int(row["db_pool_active"]),
                    db_pool_max=int(row["db_pool_max"]),
                    requests_per_min=int(row["requests_per_min"]),
                )
            )

    if points:
        sorted_lat = sorted(p.p95_latency_ms for p in points)
        baseline_p95 = sorted_lat[len(sorted_lat) // 2]
        peak_point = max(points, key=lambda p: p.p95_latency_ms)
        peak_503 = max(p.error_rate_pct for p in points)
        peak_p95 = peak_point.p95_latency_ms
        peak_ts = peak_point.timestamp
    else:
        baseline_p95 = 0.0
        peak_p95 = 0.0
        peak_ts = ""
        peak_503 = 0.0

    target_label = service or "all-services"
    snippet = (
        f"{clamped_hours}h p95 baseline: {baseline_p95:.0f} ms. "
        f"Peak p95: {peak_p95:.0f} ms at {peak_ts}; max 503 rate: {peak_503:.1f}%."
    )

    return ServiceMetricsQueryResult(
        service=target_label,
        hours=clamped_hours,
        baseline_p95_ms=round(baseline_p95, 2),
        peak_p95_ms=round(peak_p95, 2),
        peak_timestamp=peak_ts,
        peak_503_rate_pct=round(peak_503, 2),
        points=points,
        citation=CitationMetadata(
            chunk_id=f"sqlite_metrics_{target_label}_{clamped_hours}h",
            doc_id="sqlite-service-metrics",
            filename="latency-metrics-24h.json",
            page="Page 1 · SQLite Telemetry",
            score=1.0,
            snippet=snippet,
        ),
    )


def fetch_recent_errors(
    service: str | None = None,
    limit: int = 5,
    hours: int = 24,
    db_path: Path | None = None,
) -> RecentErrorsResult:
    """Fetch the most recent service errors from the read-only SQLite telemetry store.

    Args:
        service: Optional service name filter (e.g. 'checkout-api').
        limit: Maximum number of error records to return (1 to 50). Defaults to 5.
        hours: Lookback window in hours (1 to 168). Defaults to 24.
        db_path: Optional override path to the SQLite database.
    """
    clamped_limit = max(1, min(limit, 50))
    clamped_hours = max(1, min(hours, 168))
    resolved_path = _resolve_db_path(db_path)

    with get_readonly_connection(resolved_path) as conn:
        if service:
            rows = conn.execute(
                """
                SELECT id, timestamp, service, status_code, error_code, message, severity
                FROM service_errors
                WHERE service = ?
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                (service, clamped_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, timestamp, service, status_code, error_code, message, severity
                FROM service_errors
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                (clamped_limit,),
            ).fetchall()

    errors = [
        ServiceErrorRecord(
            id=int(row["id"]),
            timestamp=row["timestamp"],
            service=row["service"],
            status_code=int(row["status_code"]),
            error_code=row["error_code"],
            message=row["message"],
            severity=row["severity"],
        )
        for row in rows
    ]

    codes = ", ".join(e.error_code for e in errors[:5]) or "none"
    target_label = service or "all-services"
    return RecentErrorsResult(
        service=target_label,
        hours=clamped_hours,
        total_returned=len(errors),
        errors=errors,
        citation=CitationMetadata(
            chunk_id=f"sqlite_errors_{target_label}_{clamped_limit}",
            doc_id="sqlite-service-errors",
            filename="service-errors-top5.sql",
            page="Page 2 · fetch_recent_errors",
            score=1.0,
            snippet=f"Top {len(errors)} error events over {clamped_hours}h: {codes}.",
        ),
    )


def resolve_recent_errors(
    service: str | None = None,
    limit: int = 5,
    hours: int = 24,
    *,
    start_utc=None,
    end_utc=None,
    settings: Settings | None = None,
) -> RecentErrorsResult:
    """Single routing boundary selecting Loki vs SQLite for error telemetry."""
    cfg = settings or get_settings()
    use_loki = False
    if cfg.telemetry_source == "loki":
        use_loki = True
    elif cfg.telemetry_source == "hybrid" and cfg.loki_configured:
        use_loki = service is None or service not in SQLITE_SERVICES

    if use_loki:
        from app.tools.loki_tools import fetch_loki_errors

        err_kwargs: dict = {
            "service": service,
            "limit": limit,
            "hours": hours,
            "settings": cfg,
        }
        if start_utc is not None:
            err_kwargs["start_utc"] = start_utc
        if end_utc is not None:
            err_kwargs["end_utc"] = end_utc
        return fetch_loki_errors(**err_kwargs)

    return fetch_recent_errors(
        service=service,
        limit=limit,
        hours=hours,
        db_path=cfg.sqlite_db_path,
    )
