from typing import Any
from pydantic import BaseModel, Field


class ServiceMetricPoint(BaseModel):
    """Single time-series telemetry bucket for a backend service."""

    timestamp: str = Field(description="ISO-8601 UTC timestamp for the bucket")
    service: str = Field(description="Service identifier, e.g. checkout-api")
    p95_latency_ms: float = Field(description="95th percentile latency in milliseconds")
    error_rate_pct: float = Field(description="HTTP 5xx error percentage")
    http_503_count: int = Field(description="Number of HTTP 503 responses in bucket")
    db_pool_active: int = Field(description="Active DB connections during bucket")
    db_pool_max: int = Field(description="Configured max DB pool connections")
    requests_per_min: int = Field(description="Request throughput per minute")


class CitationMetadata(BaseModel):
    """Deterministic citation metadata attached to tool results."""

    chunk_id: str
    doc_id: str
    filename: str
    page: str
    score: float = 1.0
    snippet: str


class ServiceMetricsQueryResult(BaseModel):
    """Structured result returned by query_service_metrics."""

    service: str
    hours: int
    baseline_p95_ms: float
    peak_p95_ms: float
    peak_timestamp: str
    peak_503_rate_pct: float
    points: list[ServiceMetricPoint]
    citation: CitationMetadata


class ServiceErrorRecord(BaseModel):
    """Single structured error log entry from service telemetry."""

    id: int
    timestamp: str
    service: str
    status_code: int
    error_code: str
    message: str
    severity: str


class RecentErrorsResult(BaseModel):
    """Structured result returned by fetch_recent_errors."""

    service: str
    hours: int
    total_returned: int
    errors: list[ServiceErrorRecord]
    citation: CitationMetadata


class LokiLogEntry(BaseModel):
    """Single normalized log entry returned by Grafana Loki."""

    timestamp: str
    service: str
    level: str
    message: str
    status_code: int | None = None
    error_code: str | None = None
    labels: dict[str, str] = Field(default_factory=dict)
    raw_fields: dict[str, Any] = Field(default_factory=dict)


class LokiLogsResult(BaseModel):
    """Structured result returned by fetch_loki_logs."""

    service: str
    hours: int
    query: str
    total_returned: int
    logs: list[LokiLogEntry]
    citation: CitationMetadata
