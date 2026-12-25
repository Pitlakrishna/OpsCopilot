from typing import Literal
from pydantic import BaseModel, Field

from app.schemas.chat import Citation
from app.schemas.telemetry import (
    LokiLogEntry,
    ServiceErrorRecord,
    ServiceMetricsQueryResult,
)


Role = Literal["Admin", "Engineer", "Viewer"]


class UserSession(BaseModel):
    """Authenticated user profile and server-resolved RBAC role."""

    uid: str
    name: str
    email: str
    initials: str
    role: Role
    auth_mode: Literal["firebase", "demo"] = "demo"


class LoginRequest(BaseModel):
    """Email or demo role login payload."""

    email: str = "alex@opscopilot.dev"
    password: str | None = None
    role: Role = "Engineer"
    provider: Literal["email", "google", "demo"] = "demo"


class LoginResponse(BaseModel):
    """Issued session token and user metadata."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserSession


class DocumentRecord(BaseModel):
    """Metadata for an uploaded or seeded knowledge base document."""

    id: str
    name: str
    doc_type: Literal["PDF", "MD"]
    pages: int
    uploaded_at: str
    allowed_roles: list[Role]
    status: Literal["Indexed", "Processing"]
    size_bytes: int = 0


class DocumentListResponse(BaseModel):
    """Document library summary filtered by the caller's RBAC role."""

    total: int
    indexed_count: int
    processing_count: int
    documents: list[DocumentRecord]


class ConversationMessage(BaseModel):
    """Single chat message stored in workspace history."""

    id: str
    role: Literal["user", "assistant"]
    content: str
    created_at: str
    citations: list[Citation] = Field(default_factory=list)
    used_tools: list[str] = Field(default_factory=list)
    peak_badge: str | None = None
    metrics: ServiceMetricsQueryResult | None = None
    errors: list[ServiceErrorRecord] = Field(default_factory=list)
    logs: list[LokiLogEntry] = Field(default_factory=list)
    steps: list[Literal["routing", "retrieving", "verifying"]] = Field(default_factory=list)
    fallback_reason: str | None = None


class ConversationSummary(BaseModel):
    """Sidebar conversation list entry."""

    id: str
    title: str
    group_label: Literal["Today", "Yesterday"]
    updated_at: str


class ConversationDetail(BaseModel):
    """Full conversation thread with messages."""

    id: str
    title: str
    messages: list[ConversationMessage]


class ChatStreamRequest(BaseModel):
    """Request payload for SSE chat streaming."""

    query: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None
    service: str | None = None
    hours: int = Field(default=24, ge=1, le=168)
    user_timezone: str | None = None
    tz_offset_minutes: int | None = Field(default=None, ge=-840, le=840)


class StageLatency(BaseModel):
    """Mean latency per agent pipeline stage."""

    stage: str
    mean_ms: int


class TraceRecord(BaseModel):
    """Recent agent execution trace displayed in Observability."""

    trace_id: str
    query: str
    duration_ms: int
    status: Literal["Success", "Slow", "Error"]
    created_at: str


class ObservabilitySummary(BaseModel):
    """Live observability KPIs, stage latencies, and recent request traces."""

    avg_response_ms: int
    p95_response_ms: int
    delta_pct: int
    tokens_used_today: int
    requests_today: int
    avg_tokens_per_request: int
    quota_remaining_pct: float
    quota_remaining_tokens: int
    citation_accuracy_pct: float
    citation_delta_pct: float
    stage_latencies: list[StageLatency]
    recent_traces: list[TraceRecord]
