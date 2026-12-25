from typing import Literal
from pydantic import BaseModel, Field


class Citation(BaseModel):
    """Verified citation attached to an assistant response."""

    citation_id: int = Field(description="1-based inline reference number")
    chunk_id: str = Field(description="Source chunk or tool record ID")
    doc_id: str = Field(description="Document or telemetry source identifier")
    filename: str = Field(description="Human-readable source filename")
    page: str = Field(description="Page number or telemetry section label")
    score: float = Field(ge=0.0, le=1.0, description="Normalized relevance score (0-1)")
    snippet: str = Field(description="Exact verbatim excerpt supporting the claim")


class StructuredAnswer(BaseModel):
    """Structured JSON schema returned by Gemini for grounded answers."""

    intent: Literal["rag", "metrics_tool", "hybrid", "reject"] = Field(
        description="Classified intent for the query"
    )
    answer: str = Field(
        description="Concise technical answer with inline [chunk_id] or [n] references"
    )
    citations: list[Citation] = Field(
        default_factory=list,
        description="Deterministic list of citations referenced in the answer",
    )
    used_tools: list[str] = Field(
        default_factory=list,
        description="Names of read-only telemetry tools invoked",
    )


class IntentClassification(BaseModel):
    """Cheap structured routing decision meant for Flash-Lite."""

    intent: Literal["rag", "metrics_tool", "hybrid", "reject"]
    reason: str
    target_service: str | None = None
    log_level: Literal["info", "warning", "error", "critical", "debug"] | None = None
    log_limit: int | None = Field(default=None, ge=1, le=100)
    wants_chart: bool = False


class ChatQueryRequest(BaseModel):
    """Phase 1 synchronous structured query request."""

    query: str = Field(min_length=1, max_length=2000)
    service: str | None = Field(default=None, description="Optional service filter")
    hours: int = Field(default=24, ge=1, le=168)
    user_timezone: str | None = Field(default=None, description="Optional IANA timezone (e.g. Asia/Kolkata)")
    tz_offset_minutes: int | None = Field(
        default=None,
        ge=-840,
        le=840,
        description="Optional JS getTimezoneOffset() value (UTC - local, in minutes)",
    )


class ChatQueryResponse(BaseModel):
    """Response returned by the Phase 1 structured query endpoint."""

    model: str
    cached: bool = False
    result: StructuredAnswer


class HealthResponse(BaseModel):
    """Service health and active configuration summary."""

    status: Literal["ok"] = "ok"
    app_name: str
    llm_provider: str
    model: str
    fast_model: str
    sqlite_ready: bool


class QuotaStatusResponse(BaseModel):
    """Daily LLM request budget and cache counters."""

    daily_cap: int
    requests_used_today: int
    remaining_requests: int
    cache_entries: int
