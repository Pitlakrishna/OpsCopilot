from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any

import httpx

from app.config import Settings, get_settings
from app.schemas.telemetry import (
    CitationMetadata,
    LokiLogEntry,
    LokiLogsResult,
    RecentErrorsResult,
    ServiceErrorRecord,
    ServiceMetricPoint,
    ServiceMetricsQueryResult,
)
from app.security.guardrails import mask_pii


_LABEL_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
_STATUS_CODE_RE = re.compile(r"\b([45]\d{2})\b")
_LEVEL_RE = re.compile(r"\b(fatal|critical|error|err|warn|warning|info|debug|trace)\b", re.IGNORECASE)
_ERROR_CODE_RE = re.compile(r"\b([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b", re.IGNORECASE)

_LEVEL_PATTERNS = {
    "critical": r"(?i)\\b(fatal|critical|crit)\\b",
    "fatal": r"(?i)\\b(fatal|critical|crit)\\b",
    "error": r"(?i)\\b(error|err|exception|traceback|fatal|critical|500|502|503|504)\\b",
    "err": r"(?i)\\b(error|err|exception|traceback|fatal|critical|500|502|503|504)\\b",
    "warn": r"(?i)\\b(warn|warning|timeout|retry|429)\\b",
    "warning": r"(?i)\\b(warn|warning|timeout|retry|429)\\b",
    "info": r"(?i)\\b(info|warn|warning|error|err|exception|fatal|critical)\\b",
    "debug": "",
}


class LokiClientError(RuntimeError):
    """Typed error raised when querying Grafana Loki fails."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _escape_logql_string(value: str) -> str:
    """Escape a string literal safely for double-quoted LogQL selectors/filters."""
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", " ")


def build_logql_query(
    *,
    label_name: str,
    app_name: str,
    level: str | None = None,
    search: str | None = None,
) -> str:
    """Build a safe LogQL stream selector with optional level and substring filters."""
    safe_label = label_name.strip()
    if not _LABEL_NAME_RE.match(safe_label):
        raise LokiClientError(f"Invalid Loki label name: {label_name!r}", status_code=400)

    selector = f'{{{safe_label}="{_escape_logql_string(app_name.strip())}"}}'
    stages: list[str] = [selector]

    if level:
        norm = level.strip().lower()
        pattern = _LEVEL_PATTERNS.get(norm)
        if pattern:
            stages.append(f'|~ "{pattern}"')
        elif norm in _LEVEL_PATTERNS:
            pass
        else:
            stages.append(f'|~ "(?i){_escape_logql_string(re.escape(norm))}"')

    if search and search.strip():
        stages.append(f'|= "{_escape_logql_string(search.strip())}"')

    return " ".join(stages)


def _format_ns_timestamp(ns_str: str) -> str:
    """Convert a Loki nanosecond epoch string to ISO-8601 UTC."""
    try:
        seconds = int(ns_str) / 1_000_000_000
        return datetime.fromtimestamp(seconds, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, OSError):
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _extract_status_code(raw_val: Any, text: str) -> int | None:
    if raw_val is not None:
        try:
            code = int(raw_val)
            if 100 <= code <= 599:
                return code
        except (TypeError, ValueError):
            pass
    match = _STATUS_CODE_RE.search(text)
    return int(match.group(1)) if match else None


def _normalize_level(raw_level: Any, text: str, status_code: int | None) -> str:
    if raw_level:
        lvl = str(raw_level).strip().lower()
        if lvl in ("fatal", "critical", "crit"):
            return "critical"
        if lvl in ("err", "error"):
            return "error"
        if lvl in ("warn", "warning"):
            return "warning"
        if lvl in ("info", "debug", "trace"):
            return lvl
    match = _LEVEL_RE.search(text)
    if match:
        return _normalize_level(match.group(1), "", status_code)
    if status_code is not None and status_code >= 500:
        return "error"
    if status_code is not None and status_code >= 400:
        return "warning"
    return "info"


def _sanitize_raw_fields(parsed: dict[str, Any]) -> dict[str, Any]:
    """Keep concise, PII-masked structured JSON fields for requestID/trace explanations."""
    safe: dict[str, Any] = {}
    for k, v in list(parsed.items())[:25]:
        if isinstance(v, (int, float, bool)) or v is None:
            safe[str(k)] = v
        elif isinstance(v, str):
            safe[str(k)] = mask_pii(v[:300])
        else:
            try:
                safe[str(k)] = mask_pii(json.dumps(v)[:300])
            except (TypeError, ValueError):
                safe[str(k)] = mask_pii(str(v)[:300])
    return safe


def parse_loki_line(
    ts_ns: str,
    raw_line: str,
    labels: dict[str, str],
    default_service: str,
) -> LokiLogEntry:
    """Normalize a single JSON or plain-text Loki log line with PII masking."""
    service = (
        labels.get("app")
        or labels.get("service_name")
        or labels.get("service")
        or labels.get("job")
        or default_service
    )
    safe_raw = mask_pii(raw_line.strip())

    parsed: dict[str, Any] | None = None
    if safe_raw.startswith("{") and safe_raw.endswith("}"):
        try:
            candidate = json.loads(safe_raw)
            if isinstance(candidate, dict):
                parsed = candidate
        except json.JSONDecodeError:
            parsed = None

    raw_fields: dict[str, Any] = {}
    if parsed is not None:
        raw_fields = _sanitize_raw_fields(parsed)
        msg = str(
            parsed.get("message")
            or parsed.get("msg")
            or parsed.get("error")
            or parsed.get("err")
            or safe_raw
        )
        msg = mask_pii(msg)
        status_code = _extract_status_code(
            parsed.get("status_code") or parsed.get("status") or parsed.get("http_status"),
            msg,
        )
        level = _normalize_level(
            parsed.get("level") or parsed.get("severity") or labels.get("level"),
            msg,
            status_code,
        )
        raw_err_code = parsed.get("error_code") or parsed.get("code")
        error_code = str(raw_err_code) if raw_err_code else None
    else:
        msg = safe_raw
        status_code = _extract_status_code(None, msg)
        level = _normalize_level(labels.get("level"), msg, status_code)
        code_match = _ERROR_CODE_RE.search(msg) if level in ("error", "critical") else None
        error_code = code_match.group(1) if code_match else None

    if not error_code and status_code is not None and status_code >= 400:
        error_code = f"http_{status_code}"

    return LokiLogEntry(
        timestamp=_format_ns_timestamp(ts_ns),
        service=str(service),
        level=level,
        message=msg[:1000],
        status_code=status_code,
        error_code=error_code,
        labels={k: str(v) for k, v in labels.items()},
        raw_fields=raw_fields,
    )


def _loki_get(
    path: str,
    params: dict[str, Any],
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Execute an authenticated read-only GET request against Grafana Loki."""
    if not settings.loki_configured:
        raise LokiClientError(
            "Grafana Loki is not configured. Set GRAFANA_LOKI_URL, GRAFANA_LOKI_USER, and GRAFANA_LOKI_TOKEN.",
            status_code=503,
        )

    url = f"{settings.grafana_loki_url.rstrip('/')}{path}"
    auth = (settings.grafana_loki_user.strip(), settings.grafana_loki_token.strip())

    try:
        if http_client is not None:
            resp = http_client.get(url, params=params, auth=auth, timeout=settings.grafana_loki_timeout_seconds)
        else:
            with httpx.Client(timeout=settings.grafana_loki_timeout_seconds) as client:
                resp = client.get(url, params=params, auth=auth)
    except httpx.TimeoutException as exc:
        raise LokiClientError(
            f"Grafana Loki request timed out after {settings.grafana_loki_timeout_seconds}s.",
            status_code=504,
        ) from exc
    except httpx.HTTPError as exc:
        raise LokiClientError(
            f"Grafana Loki connection failed: {mask_pii(str(exc))}",
            status_code=502,
        ) from exc

    if resp.status_code == 401:
        detail = mask_pii(resp.text[:240])
        hint = (
            " Ensure the Grafana Cloud access policy token includes the 'logs:read' scope."
            if "invalid scope" in detail.lower()
            else " Verify GRAFANA_LOKI_USER and GRAFANA_LOKI_TOKEN."
        )
        raise LokiClientError(f"Grafana Loki auth failed (401): {detail}.{hint}", status_code=401)
    if resp.status_code == 403:
        raise LokiClientError(
            f"Grafana Loki access denied (403): {mask_pii(resp.text[:240])}.",
            status_code=403,
        )
    if resp.status_code == 429:
        raise LokiClientError("Grafana Loki rate limit exceeded (429). Retry shortly.", status_code=429)
    if resp.status_code >= 400:
        raise LokiClientError(
            f"Grafana Loki error ({resp.status_code}): {mask_pii(resp.text[:240])}",
            status_code=502,
        )

    try:
        payload = resp.json()
    except ValueError as exc:
        raise LokiClientError("Grafana Loki returned invalid JSON.", status_code=502) from exc

    if payload.get("status") != "success":
        raise LokiClientError(
            f"Grafana Loki query failed: {mask_pii(str(payload.get('error', 'unknown error')))}",
            status_code=502,
        )
    return payload


def fetch_loki_logs(
    service: str | None = None,
    *,
    level: str | None = None,
    search: str | None = None,
    limit: int = 20,
    hours: int = 24,
    start_utc: datetime | None = None,
    end_utc: datetime | None = None,
    settings: Settings | None = None,
    http_client: httpx.Client | None = None,
) -> LokiLogsResult:
    """Query recent logs from Grafana Cloud Loki via /loki/api/v1/query_range."""
    cfg = settings or get_settings()
    clamped_hours = max(1, min(hours, 168))
    clamped_limit = max(1, min(limit, 100))
    target_app = (service or cfg.grafana_loki_app).strip() or cfg.grafana_loki_app

    logql = build_logql_query(
        label_name=cfg.grafana_loki_label,
        app_name=target_app,
        level=level,
        search=search,
    )

    now_utc = datetime.now(timezone.utc)
    resolved_end = end_utc.astimezone(timezone.utc) if end_utc is not None else now_utc
    if start_utc is not None:
        resolved_start = start_utc.astimezone(timezone.utc)
        if resolved_start > resolved_end:
            return LokiLogsResult(
                service=target_app,
                hours=clamped_hours,
                query=logql,
                total_returned=0,
                logs=[],
                citation=CitationMetadata(
                    chunk_id=f"loki_logs_{target_app}_{clamped_hours}h_{level or 'all'}",
                    doc_id="grafana-loki-logs",
                    filename=f"loki-{target_app}.logql",
                    page=f"Loki · {logql}",
                    score=1.0,
                    snippet=(
                        f"0 log lines in requested window "
                        f"({resolved_start.strftime('%Y-%m-%dT%H:%M:%SZ')} to {resolved_end.strftime('%Y-%m-%dT%H:%M:%SZ')})"
                    ),
                ),
            )
        start_ns = int(resolved_start.timestamp() * 1_000_000_000)
        end_ns = int(resolved_end.timestamp() * 1_000_000_000)
        span_hours = max(1, min(168, int((resolved_end - resolved_start).total_seconds() // 3600) + 1))
        clamped_hours = span_hours
        window_desc = f"{resolved_start.strftime('%Y-%m-%dT%H:%M:%SZ')} to {resolved_end.strftime('%Y-%m-%dT%H:%M:%SZ')}"
    else:
        resolved_start = None
        end_ns = int(resolved_end.timestamp() * 1_000_000_000)
        start_ns = end_ns - clamped_hours * 3600 * 1_000_000_000
        window_desc = f"{clamped_hours}h"

    payload = _loki_get(
        "/loki/api/v1/query_range",
        params={
            "query": logql,
            "start": str(start_ns),
            "end": str(end_ns),
            "limit": clamped_limit,
            "direction": "backward",
        },
        settings=cfg,
        http_client=http_client,
    )

    streams = payload.get("data", {}).get("result", [])
    raw_entries: list[tuple[int, LokiLogEntry]] = []
    for stream in streams:
        labels = stream.get("stream", {}) or {}
        for ts_ns, line in stream.get("values", []) or []:
            entry = parse_loki_line(str(ts_ns), str(line), labels, default_service=target_app)
            try:
                sort_key = int(ts_ns)
            except ValueError:
                sort_key = 0
            raw_entries.append((sort_key, entry))

    raw_entries.sort(key=lambda item: item[0], reverse=True)
    entries = [entry for _, entry in raw_entries[:clamped_limit]]

    preview = "; ".join(f"[{e.level}] {e.message[:90]}" for e in entries[:3]) or "no matching logs"
    search_suffix = (
        f"_q{hashlib.sha256(search.strip().encode('utf-8')).hexdigest()[:8]}"
        if search and search.strip()
        else ""
    )
    return LokiLogsResult(
        service=target_app,
        hours=clamped_hours,
        query=logql,
        total_returned=len(entries),
        logs=entries,
        citation=CitationMetadata(
            chunk_id=f"loki_logs_{target_app}_{clamped_hours}h_{level or 'all'}{search_suffix}",
            doc_id="grafana-loki-logs",
            filename=f"loki-{target_app}.logql",
            page=f"Loki · {logql}",
            score=1.0,
            snippet=f"{len(entries)} log lines over {window_desc}: {preview}",
        ),
    )


def fetch_loki_errors(
    service: str | None = None,
    limit: int = 5,
    hours: int = 24,
    *,
    start_utc: datetime | None = None,
    end_utc: datetime | None = None,
    settings: Settings | None = None,
    http_client: httpx.Client | None = None,
) -> RecentErrorsResult:
    """Fetch error logs from Loki and normalize them into RecentErrorsResult."""
    clamped_limit = max(1, min(limit, 50))
    log_kwargs: dict[str, Any] = {
        "service": service,
        "level": "error",
        "limit": clamped_limit,
        "hours": hours,
        "settings": settings,
        "http_client": http_client,
    }
    if start_utc is not None:
        log_kwargs["start_utc"] = start_utc
    if end_utc is not None:
        log_kwargs["end_utc"] = end_utc
    logs_result = fetch_loki_logs(**log_kwargs)

    error_entries = [
        entry
        for entry in logs_result.logs
        if entry.level in ("error", "critical")
        or (entry.status_code is not None and entry.status_code >= 500)
    ]

    errors = [
        ServiceErrorRecord(
            id=idx,
            timestamp=entry.timestamp,
            service=entry.service,
            status_code=entry.status_code or 500,
            error_code=entry.error_code or "loki_error",
            message=entry.message,
            severity=entry.level,
        )
        for idx, entry in enumerate(error_entries, start=1)
    ]
    codes = ", ".join(e.error_code for e in errors[:5]) or "none"
    return RecentErrorsResult(
        service=logs_result.service,
        hours=logs_result.hours,
        total_returned=len(errors),
        errors=errors,
        citation=CitationMetadata(
            chunk_id=f"loki_errors_{logs_result.service}_{clamped_limit}",
            doc_id="grafana-loki-errors",
            filename=f"loki-{logs_result.service}-errors.logql",
            page=f"Loki · fetch_loki_errors ({logs_result.query})",
            score=1.0,
            snippet=f"Top {len(errors)} Loki error events over {logs_result.hours}h: {codes}.",
        ),
    )


def build_metrics_from_loki_logs(logs_result: LokiLogsResult) -> ServiceMetricsQueryResult | None:
    """Aggregate live Loki log entries into time-series volume buckets for charting."""
    if not logs_result.logs:
        return None

    # Bucket per minute so short bursts produce a crisp time series
    buckets: dict[str, dict[str, int]] = {}
    for entry in logs_result.logs:
        minute_ts = entry.timestamp[:16] + ":00Z" if len(entry.timestamp) >= 16 else entry.timestamp
        b = buckets.setdefault(minute_ts, {"total": 0, "errors": 0})
        b["total"] += 1
        if entry.level in ("error", "critical") or (entry.status_code is not None and entry.status_code >= 500):
            b["errors"] += 1

    points: list[ServiceMetricPoint] = []
    for ts in sorted(buckets):
        total = buckets[ts]["total"]
        errs = buckets[ts]["errors"]
        err_pct = round((errs / total) * 100.0, 2) if total else 0.0
        points.append(
            ServiceMetricPoint(
                timestamp=ts,
                service=logs_result.service,
                p95_latency_ms=float(total),
                error_rate_pct=err_pct,
                http_503_count=errs,
                db_pool_active=total,
                db_pool_max=max(1, total),
                requests_per_min=total,
            )
        )

    counts = sorted(p.p95_latency_ms for p in points)
    baseline = counts[len(counts) // 2]
    peak_point = max(points, key=lambda p: p.p95_latency_ms)
    peak_err_pct = max(p.error_rate_pct for p in points)

    return ServiceMetricsQueryResult(
        service=logs_result.service,
        hours=logs_result.hours,
        baseline_p95_ms=baseline,
        peak_p95_ms=peak_point.p95_latency_ms,
        peak_timestamp=peak_point.timestamp,
        peak_503_rate_pct=peak_err_pct,
        points=points,
        citation=CitationMetadata(
            chunk_id=f"loki_volume_{logs_result.service}_{logs_result.hours}h",
            doc_id="grafana-loki-volume",
            filename=f"loki-{logs_result.service}-volume.logql",
            page=f"Loki Volume · {len(points)} buckets",
            score=1.0,
            snippet=(
                f"{logs_result.total_returned} live log entries across {len(points)} minute buckets; "
                f"peak {peak_point.p95_latency_ms:.0f} logs/min at {peak_point.timestamp}."
            ),
        ),
    )
