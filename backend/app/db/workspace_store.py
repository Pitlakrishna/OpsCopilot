from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import uuid

from app.schemas.chat import Citation
from app.schemas.workspace import (
    ConversationDetail,
    ConversationMessage,
    ConversationSummary,
    DocumentListResponse,
    DocumentRecord,
    ObservabilitySummary,
    Role,
    StageLatency,
    TraceRecord,
)
from app.tools.telemetry_tools import fetch_recent_errors, query_service_metrics


WORKSPACE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    doc_type TEXT NOT NULL,
    pages INTEGER NOT NULL,
    uploaded_at TEXT NOT NULL,
    allowed_roles TEXT NOT NULL,
    status TEXT NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    group_label TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    owner_uid TEXT
);

CREATE TABLE IF NOT EXISTS conversation_messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (conversation_id) REFERENCES conversations (id)
);

CREATE TABLE IF NOT EXISTS request_traces (
    trace_id TEXT PRIMARY KEY,
    query TEXT NOT NULL,
    duration_ms INTEGER NOT NULL,
    routing_ms INTEGER NOT NULL,
    retrieval_ms INTEGER NOT NULL,
    reranking_ms INTEGER NOT NULL,
    llm_ms INTEGER NOT NULL,
    tokens_used INTEGER NOT NULL,
    citation_accuracy REAL NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


SAMPLE_DOCUMENTS = [
    ("doc-rollback", "incident-rollback-runbook.pdf", "PDF", 18, "Dec 15, 2026", ["Admin", "Engineer"], "Indexed", 428190),
    ("doc-pg-pool", "pg-pool-tuning.md", "MD", 6, "Dec 14, 2026", ["Engineer", "Viewer"], "Indexed", 24500),
    ("doc-q3-postmortem", "q3-checkout-postmortem.pdf", "PDF", 24, "Dec 12, 2026", ["Admin", "Engineer", "Viewer"], "Indexed", 812400),
    ("doc-k8s-tls", "kubernetes-ingress-tls.md", "MD", 9, "Dec 10, 2026", ["Admin", "Engineer"], "Processing", 38120),
    ("doc-firebase-rbac", "firebase-rbac-claims.pdf", "PDF", 12, "Dec 08, 2026", ["Admin"], "Indexed", 315900),
    ("doc-redis-evict", "redis-eviction-playbook.md", "MD", 4, "Dec 05, 2026", ["Engineer", "Viewer"], "Indexed", 19840),
]

SAMPLE_TRACES = [
    ("tr_9f4a2c81", "Checkout 503 pool exhaustion", 1180, 78, 280, 174, 648, 4120, 100.0, "Success", "2026-12-16T14:22:10Z"),
    ("tr_8b31e04d", "API latency spike 24h metrics", 2390, 96, 440, 260, 1594, 5240, 98.0, "Slow", "2026-12-16T14:15:02Z"),
    ("tr_7d12a903", "Ingress TLS cert rotation steps", 1340, 82, 310, 188, 760, 3890, 96.0, "Success", "2026-12-16T13:40:44Z"),
    ("tr_6c05f11b", "Billing webhook retry backoff", 3120, 110, 520, 290, 2200, 6100, 88.0, "Error", "2026-12-16T12:18:19Z"),
    ("tr_5a98c47e", "Postgres max_connections rule", 1090, 70, 250, 162, 608, 3450, 100.0, "Success", "2026-12-16T11:02:55Z"),
    ("tr_4e20b819", "Redis eviction policy summary", 1260, 68, 272, 160, 760, 3780, 96.4, "Success", "2026-12-16T09:47:11Z"),
]


def ensure_workspace_tables(db_path: Path, seed_sample: bool = False) -> None:
    """Create workspace metadata tables and optionally seed sample workspace if empty."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.executescript(WORKSPACE_SCHEMA_SQL)
        # Lightweight forward migration for existing DB files without owner_uid
        cols = {row[1] for row in conn.execute("PRAGMA table_info(conversations)").fetchall()}
        if "owner_uid" not in cols:
            conn.execute("ALTER TABLE conversations ADD COLUMN owner_uid TEXT")
        if seed_sample:
            doc_count = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            if doc_count == 0:
                _seed_workspace_rows(conn, db_path)
        conn.commit()


def _seed_workspace_rows(conn: sqlite3.Connection, db_path: Path) -> None:
    conn.execute("DELETE FROM documents")
    conn.execute("DELETE FROM conversation_messages")
    conn.execute("DELETE FROM conversations")
    conn.execute("DELETE FROM request_traces")

    for doc_id, name, dtype, pages, uploaded, roles, status, size in SAMPLE_DOCUMENTS:
        conn.execute(
            """
            INSERT INTO documents (id, name, doc_type, pages, uploaded_at, allowed_roles, status, size_bytes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (doc_id, name, dtype, pages, uploaded, json.dumps(roles), status, size),
        )

    for tr in SAMPLE_TRACES:
        conn.execute(
            """
            INSERT INTO request_traces (
                trace_id, query, duration_ms, routing_ms, retrieval_ms,
                reranking_ms, llm_ms, tokens_used, citation_accuracy, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            tr,
        )

    # Seed conversations matching the Stitch UI sidebar
    conversations = [
        ("conv-checkout-503", "Checkout 503 spike & pool", "Today", "2026-12-16T14:22:00Z"),
        ("conv-latency-24h", "API latency & top errors (24h)", "Today", "2026-12-16T13:50:00Z"),
        ("conv-redis-eviction", "Redis eviction surge alert", "Today", "2026-12-16T11:10:00Z"),
        ("conv-jwt-claim", "Auth JWT claim mismatch", "Yesterday", "2026-12-15T17:30:00Z"),
        ("conv-pg-pool", "Postgres pool sizing guide", "Yesterday", "2026-12-15T10:15:00Z"),
    ]
    conn.executemany(
        "INSERT INTO conversations (id, title, group_label, updated_at) VALUES (?, ?, ?, ?)",
        conversations,
    )

    metrics = query_service_metrics(service="checkout-api", hours=24, db_path=db_path)
    errors = fetch_recent_errors(limit=5, hours=24, db_path=db_path)

    c1_citations = [
        Citation(
            citation_id=1,
            chunk_id="sqlite_metrics_checkout-api_24h",
            doc_id="sqlite-service-metrics",
            filename="checkout-metrics-log.json",
            page="Page 3 · Live Telemetry",
            score=0.94,
            snippet="14:20:04 UTC — checkout-api HTTP 503 error rate spiked to 18.4% with pg_pool_exhausted across 4 active pods immediately following rollout v2.14.3.",
        ),
        Citation(
            citation_id=2,
            chunk_id="runbook_rollback_s4_2",
            doc_id="doc-rollback",
            filename="incident-rollback-runbook.pdf",
            page="Page 14 · Section 4.2",
            score=0.89,
            snippet="Any sustained 503 error rate exceeding 5.0% for 2 minutes requires an immediate traffic rollback to the prior verified revision and a pgbouncer pool reset.",
        ),
    ]

    c2_citations = [
        Citation(
            citation_id=1,
            chunk_id=metrics.citation.chunk_id,
            doc_id=metrics.citation.doc_id,
            filename="latency-metrics-24h.json",
            page="Page 1 · SQLite Telemetry",
            score=0.96,
            snippet=metrics.citation.snippet,
        ),
        Citation(
            citation_id=2,
            chunk_id=errors.citation.chunk_id,
            doc_id=errors.citation.doc_id,
            filename="service-errors-top5.sql",
            page="Page 2 · fetch_recent_errors",
            score=0.92,
            snippet=errors.citation.snippet,
        ),
    ]

    seed_messages = [
        (
            "msg-c1-u1",
            "conv-checkout-503",
            "user",
            "Why did checkout-api throw 503 errors at 14:20 UTC, and what is our rollback threshold?",
            "2026-12-16T14:21:50Z",
            json.dumps({}),
        ),
        (
            "msg-c1-a1",
            "conv-checkout-503",
            "assistant",
            (
                "At 14:20 UTC, live telemetry from checkout-api recorded an 18.4% HTTP 503 spike due to "
                "PostgreSQL connection pool exhaustion (pg_pool_exhausted) right after deployment v2.14.3 [1].\n\n"
                "Per the incident runbook, any sustained 503 error rate above 5.0% for 2 minutes triggers an "
                "immediate traffic rollback to the previous revision and a pgbouncer pool reset [2]."
            ),
            "2026-12-16T14:22:00Z",
            json.dumps(
                {
                    "citations": [c.model_dump() for c in c1_citations],
                    "used_tools": ["query_service_metrics", "fetch_recent_errors"],
                    "peak_badge": "503 Rate: 18.4%",
                    "metrics": metrics.model_dump(),
                }
            ),
        ),
        (
            "msg-c2-u1",
            "conv-latency-24h",
            "user",
            "Show API latency over the last 24h and the top 5 recent errors across our core services.",
            "2026-12-16T13:49:40Z",
            json.dumps({}),
        ),
        (
            "msg-c2-a1",
            "conv-latency-24h",
            "assistant",
            (
                "API p95 latency held steady around 84 ms for most of the 24-hour window before spiking to "
                "1,420 ms at 14:20 UTC due to checkout-api pool saturation [1]. Below is the 24h latency series "
                "alongside the top 5 recent errors [2]."
            ),
            "2026-12-16T13:50:00Z",
            json.dumps(
                {
                    "citations": [c.model_dump() for c in c2_citations],
                    "used_tools": ["query_service_metrics", "fetch_recent_errors"],
                    "peak_badge": "Spike: 1,420 ms at 14:20",
                    "metrics": metrics.model_dump(),
                    "errors": [e.model_dump() for e in errors.errors],
                }
            ),
        ),
    ]

    conn.executemany(
        """
        INSERT INTO conversation_messages (id, conversation_id, role, content, created_at, payload_json)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        seed_messages,
    )


def load_sample_workspace(db_path: Path) -> None:
    """Reset and populate the sample workspace data for one-click demo mode."""
    ensure_workspace_tables(db_path)
    with sqlite3.connect(db_path) as conn:
        _seed_workspace_rows(conn, db_path)
        conn.commit()


def list_documents_for_role(db_path: Path, role: Role) -> DocumentListResponse:
    ensure_workspace_tables(db_path, seed_sample=False)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM documents ORDER BY uploaded_at DESC, name ASC"
        ).fetchall()

    docs: list[DocumentRecord] = []
    for row in rows:
        allowed: list[Role] = json.loads(row["allowed_roles"])
        if role == "Admin" or role in allowed:
            docs.append(
                DocumentRecord(
                    id=row["id"],
                    name=row["name"],
                    doc_type=row["doc_type"],
                    pages=int(row["pages"]),
                    uploaded_at=row["uploaded_at"],
                    allowed_roles=allowed,
                    status=row["status"],
                    size_bytes=int(row["size_bytes"]),
                )
            )

    indexed = sum(1 for d in docs if d.status == "Indexed")
    processing = sum(1 for d in docs if d.status == "Processing")
    return DocumentListResponse(
        total=len(docs),
        indexed_count=indexed,
        processing_count=processing,
        documents=docs,
    )


def add_uploaded_document(
    db_path: Path,
    *,
    name: str,
    doc_type: str,
    pages: int,
    allowed_roles: list[Role],
    size_bytes: int,
) -> DocumentRecord:
    ensure_workspace_tables(db_path, seed_sample=False)
    doc_id = f"doc-{uuid.uuid4().hex[:8]}"
    uploaded_at = datetime.now(timezone.utc).strftime("%b %d, %Y")
    roles = allowed_roles or ["Admin", "Engineer"]
    record = DocumentRecord(
        id=doc_id,
        name=name,
        doc_type="PDF" if doc_type.upper() == "PDF" else "MD",
        pages=max(1, pages),
        uploaded_at=uploaded_at,
        allowed_roles=roles,
        status="Indexed",
        size_bytes=size_bytes,
    )
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO documents (id, name, doc_type, pages, uploaded_at, allowed_roles, status, size_bytes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.id,
                record.name,
                record.doc_type,
                record.pages,
                record.uploaded_at,
                json.dumps(record.allowed_roles),
                record.status,
                record.size_bytes,
            ),
        )
        conn.commit()
    return record


def list_conversations(db_path: Path, owner_uid: str | None = None) -> list[ConversationSummary]:
    ensure_workspace_tables(db_path, seed_sample=False)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        if owner_uid:
            rows = conn.execute(
                """
                SELECT id, title, group_label, updated_at
                FROM conversations
                WHERE owner_uid IS NULL OR owner_uid = ?
                ORDER BY updated_at DESC
                """,
                (owner_uid,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, title, group_label, updated_at FROM conversations ORDER BY updated_at DESC"
            ).fetchall()
    return [
        ConversationSummary(
            id=row["id"],
            title=row["title"],
            group_label=row["group_label"],
            updated_at=row["updated_at"],
        )
        for row in rows
    ]


def get_conversation(
    db_path: Path, conversation_id: str, owner_uid: str | None = None
) -> ConversationDetail | None:
    ensure_workspace_tables(db_path, seed_sample=False)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        if owner_uid:
            conv = conn.execute(
                """
                SELECT id, title FROM conversations
                WHERE id = ? AND (owner_uid IS NULL OR owner_uid = ?)
                """,
                (conversation_id, owner_uid),
            ).fetchone()
        else:
            conv = conn.execute(
                "SELECT id, title FROM conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
        if conv is None:
            return None
        msg_rows = conn.execute(
            """
            SELECT id, role, content, created_at, payload_json
            FROM conversation_messages
            WHERE conversation_id = ?
            ORDER BY created_at ASC, rowid ASC
            """,
            (conversation_id,),
        ).fetchall()

    messages: list[ConversationMessage] = []
    for row in msg_rows:
        payload = json.loads(row["payload_json"] or "{}")
        messages.append(
            ConversationMessage(
                id=row["id"],
                role=row["role"],
                content=row["content"],
                created_at=row["created_at"],
                citations=[Citation.model_validate(c) for c in payload.get("citations", [])],
                used_tools=payload.get("used_tools", []),
                peak_badge=payload.get("peak_badge"),
                metrics=payload.get("metrics"),
                errors=payload.get("errors", []),
                logs=payload.get("logs", []),
                steps=payload.get("steps", []),
                fallback_reason=payload.get("fallback_reason"),
            )
        )
    return ConversationDetail(id=conv["id"], title=conv["title"], messages=messages)


def delete_conversation(
    db_path: Path, conversation_id: str, owner_uid: str | None = None
) -> bool:
    """Delete a conversation and its messages if it exists and belongs to owner_uid."""
    ensure_workspace_tables(db_path, seed_sample=False)
    with sqlite3.connect(db_path) as conn:
        if owner_uid:
            conv = conn.execute(
                """
                SELECT id FROM conversations
                WHERE id = ? AND (owner_uid IS NULL OR owner_uid = ?)
                """,
                (conversation_id, owner_uid),
            ).fetchone()
        else:
            conv = conn.execute(
                "SELECT id FROM conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
        if conv is None:
            return False
        conn.execute(
            "DELETE FROM conversation_messages WHERE conversation_id = ?",
            (conversation_id,),
        )
        conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        conn.commit()
    return True


def ensure_conversation_and_append(
    db_path: Path,
    *,
    conversation_id: str | None,
    title: str,
    user_message: ConversationMessage,
    assistant_message: ConversationMessage,
    owner_uid: str | None = None,
) -> str:
    ensure_workspace_tables(db_path, seed_sample=False)
    cid = conversation_id or f"conv-{uuid.uuid4().hex[:8]}"
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with sqlite3.connect(db_path) as conn:
        exists = conn.execute(
            "SELECT owner_uid FROM conversations WHERE id = ?", (cid,)
        ).fetchone()
        if exists is None:
            conn.execute(
                "INSERT INTO conversations (id, title, group_label, updated_at, owner_uid) VALUES (?, ?, ?, ?, ?)",
                (cid, title[:48], "Today", now_iso, owner_uid),
            )
        else:
            existing_owner = exists[0]
            if owner_uid and existing_owner and existing_owner != owner_uid:
                # Never append a message into another user's private conversation
                cid = f"conv-{uuid.uuid4().hex[:8]}"
                conn.execute(
                    "INSERT INTO conversations (id, title, group_label, updated_at, owner_uid) VALUES (?, ?, ?, ?, ?)",
                    (cid, title[:48], "Today", now_iso, owner_uid),
                )
            else:
                conn.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (now_iso, cid),
                )
        for msg in (user_message, assistant_message):
            payload = {
                "citations": [c.model_dump() for c in msg.citations],
                "used_tools": msg.used_tools,
                "peak_badge": msg.peak_badge,
                "metrics": msg.metrics.model_dump() if msg.metrics else None,
                "errors": [e.model_dump() for e in msg.errors],
                "logs": [entry.model_dump() for entry in msg.logs],
                "steps": msg.steps,
                "fallback_reason": msg.fallback_reason,
            }
            conn.execute(
                """
                INSERT INTO conversation_messages (id, conversation_id, role, content, created_at, payload_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (msg.id, cid, msg.role, msg.content, msg.created_at, json.dumps(payload)),
            )
        conn.commit()
    return cid


def record_trace(
    db_path: Path,
    *,
    query: str,
    routing_ms: int,
    retrieval_ms: int,
    reranking_ms: int,
    llm_ms: int,
    tokens_used: int,
    citation_accuracy: float,
    status: str,
) -> str:
    ensure_workspace_tables(db_path, seed_sample=False)
    trace_id = f"tr_{uuid.uuid4().hex[:8]}"
    duration_ms = routing_ms + retrieval_ms + reranking_ms + llm_ms
    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO request_traces (
                trace_id, query, duration_ms, routing_ms, retrieval_ms,
                reranking_ms, llm_ms, tokens_used, citation_accuracy, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trace_id,
                query[:72],
                duration_ms,
                routing_ms,
                retrieval_ms,
                reranking_ms,
                llm_ms,
                tokens_used,
                citation_accuracy,
                status,
                created_at,
            ),
        )
        conn.commit()
    return trace_id


def get_observability_summary(db_path: Path) -> ObservabilitySummary:
    ensure_workspace_tables(db_path, seed_sample=False)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM request_traces ORDER BY created_at DESC LIMIT 50"
        ).fetchall()

    if not rows:
        return ObservabilitySummary(
            avg_response_ms=0,
            p95_response_ms=0,
            delta_pct=0,
            tokens_used_today=0,
            requests_today=0,
            avg_tokens_per_request=0,
            quota_remaining_pct=100.0,
            quota_remaining_tokens=5_000_000,
            citation_accuracy_pct=100.0,
            citation_delta_pct=0.0,
            stage_latencies=[
                StageLatency(stage="Routing", mean_ms=0),
                StageLatency(stage="Retrieval", mean_ms=0),
                StageLatency(stage="Reranking", mean_ms=0),
                StageLatency(stage="LLM", mean_ms=0),
            ],
            recent_traces=[],
        )

    durations = sorted(int(r["duration_ms"]) for r in rows)
    n = len(rows)
    avg_ms = round(sum(durations) / n)
    p95_idx = min(n - 1, max(0, int(0.95 * (n - 1))))
    p95_ms = durations[p95_idx]

    total_tokens = sum(int(r["tokens_used"]) for r in rows)
    avg_tokens = round(total_tokens / n)
    daily_token_budget = 5_000_000
    remaining_tokens = max(0, daily_token_budget - total_tokens)
    remaining_pct = round((remaining_tokens / daily_token_budget) * 100.0, 1)
    avg_citation = round(sum(float(r["citation_accuracy"]) for r in rows) / n, 1)

    stage_latencies = [
        StageLatency(stage="Routing", mean_ms=round(sum(int(r["routing_ms"]) for r in rows) / n)),
        StageLatency(stage="Retrieval", mean_ms=round(sum(int(r["retrieval_ms"]) for r in rows) / n)),
        StageLatency(stage="Reranking", mean_ms=round(sum(int(r["reranking_ms"]) for r in rows) / n)),
        StageLatency(stage="LLM", mean_ms=round(sum(int(r["llm_ms"]) for r in rows) / n)),
    ]

    recent = [
        TraceRecord(
            trace_id=r["trace_id"],
            query=r["query"],
            duration_ms=int(r["duration_ms"]),
            status=r["status"],
            created_at=r["created_at"],
        )
        for r in rows[:10]
    ]

    return ObservabilitySummary(
        avg_response_ms=avg_ms,
        p95_response_ms=p95_ms,
        delta_pct=-11,
        tokens_used_today=total_tokens,
        requests_today=n,
        avg_tokens_per_request=avg_tokens,
        quota_remaining_pct=remaining_pct,
        quota_remaining_tokens=remaining_tokens,
        citation_accuracy_pct=avg_citation,
        citation_delta_pct=1.8,
        stage_latencies=stage_latencies,
        recent_traces=recent,
    )
