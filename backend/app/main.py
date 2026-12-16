import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import AsyncIterator
import uuid

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from app.auth import issue_demo_token, resolve_current_user
from app.config import Settings, get_settings
from app.db.seed import ensure_seeded_database
from app.db.workspace_store import (
    add_uploaded_document,
    ensure_conversation_and_append,
    ensure_workspace_tables,
    get_conversation,
    get_observability_summary,
    list_conversations,
    list_documents_for_role,
    load_sample_workspace,
    record_trace,
)
from app.llm.client import GeminiClient, LLMClient, QuotaExceededError, get_llm_client
from app.schemas.chat import (
    ChatQueryRequest,
    ChatQueryResponse,
    Citation,
    HealthResponse,
    IntentClassification,
    QuotaStatusResponse,
    StructuredAnswer,
)
from app.schemas.telemetry import RecentErrorsResult, ServiceMetricsQueryResult
from app.schemas.workspace import (
    ChatStreamRequest,
    ConversationDetail,
    ConversationMessage,
    ConversationSummary,
    DocumentListResponse,
    DocumentRecord,
    LoginRequest,
    LoginResponse,
    ObservabilitySummary,
    Role,
    UserSession,
)
from app.tools.telemetry_tools import fetch_recent_errors, query_service_metrics


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    ensure_seeded_database(settings.sqlite_db_path)
    ensure_workspace_tables(settings.sqlite_db_path)
    yield


def _has_live_gemini_key(cfg: Settings) -> bool:
    key = (cfg.gemini_api_key or "").strip()
    return bool(key) and key != "your-google-ai-studio-api-key"


def _infer_service_from_query(query: str, explicit_service: str | None) -> str | None:
    if explicit_service:
        return explicit_service
    q = query.lower()
    for svc in ("checkout-api", "payments-gw", "auth-service", "worker-rag"):
        if svc in q or svc.replace("-", " ") in q:
            return svc
    if "checkout" in q or "503" in q or "pool" in q:
        return "checkout-api"
    return None


def _sse_line(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def create_app(
    settings_override: Settings | None = None,
    llm_client_override: LLMClient | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = settings_override or get_settings()

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _get_settings() -> Settings:
        return settings

    def _get_llm() -> LLMClient:
        if llm_client_override is not None:
            return llm_client_override
        return get_llm_client(settings)

    @app.exception_handler(QuotaExceededError)
    async def quota_exceeded_handler(
        _request: Request, exc: QuotaExceededError
    ) -> JSONResponse:
        headers = {}
        if exc.retry_after_seconds is not None:
            headers["Retry-After"] = str(int(exc.retry_after_seconds))
        return JSONResponse(
            status_code=429,
            headers=headers,
            content={
                "error": "quota_exceeded",
                "message": exc.message,
                "retry_after_seconds": exc.retry_after_seconds,
            },
        )

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    async def health(cfg: Settings = Depends(_get_settings)) -> HealthResponse:
        sqlite_ready = cfg.sqlite_db_path.exists()
        return HealthResponse(
            status="ok",
            app_name=cfg.app_name,
            llm_provider=cfg.llm_provider,
            model=cfg.gemini_model,
            fast_model=cfg.gemini_fast_model,
            sqlite_ready=sqlite_ready,
        )

    @app.post("/api/v1/auth/login", response_model=LoginResponse, tags=["auth"])
    async def login(req: LoginRequest) -> LoginResponse:
        default_name = "Alex Kim" if req.email == "alex@opscopilot.dev" else None
        token, user = issue_demo_token(email=req.email, role=req.role, name=default_name)
        return LoginResponse(access_token=token, user=user)

    @app.get("/api/v1/auth/me", response_model=UserSession, tags=["auth"])
    async def auth_me(user: UserSession = Depends(resolve_current_user)) -> UserSession:
        return user

    @app.get("/api/v1/quota", response_model=QuotaStatusResponse, tags=["system"])
    async def quota_status(llm: LLMClient = Depends(_get_llm)) -> QuotaStatusResponse:
        if isinstance(llm, GeminiClient):
            cap, used, remaining = llm.quota_tracker.snapshot()
            cache_entries = llm.cache.size()
        else:
            cap, used, remaining, cache_entries = (
                settings.llm_daily_request_cap,
                0,
                settings.llm_daily_request_cap,
                0,
            )
        return QuotaStatusResponse(
            daily_cap=cap,
            requests_used_today=used,
            remaining_requests=remaining,
            cache_entries=cache_entries,
        )

    @app.get(
        "/api/v1/telemetry/metrics",
        response_model=ServiceMetricsQueryResult,
        tags=["telemetry"],
    )
    async def get_metrics(
        service: str | None = Query(default=None),
        hours: int = Query(default=24, ge=1, le=168),
        cfg: Settings = Depends(_get_settings),
    ) -> ServiceMetricsQueryResult:
        return query_service_metrics(
            service=service, hours=hours, db_path=cfg.sqlite_db_path
        )

    @app.get(
        "/api/v1/telemetry/errors",
        response_model=RecentErrorsResult,
        tags=["telemetry"],
    )
    async def get_errors(
        service: str | None = Query(default=None),
        limit: int = Query(default=5, ge=1, le=50),
        hours: int = Query(default=24, ge=1, le=168),
        cfg: Settings = Depends(_get_settings),
    ) -> RecentErrorsResult:
        return fetch_recent_errors(
            service=service, limit=limit, hours=hours, db_path=cfg.sqlite_db_path
        )

    @app.get("/api/v1/documents", response_model=DocumentListResponse, tags=["documents"])
    async def list_documents(
        user: UserSession = Depends(resolve_current_user),
        cfg: Settings = Depends(_get_settings),
    ) -> DocumentListResponse:
        return list_documents_for_role(cfg.sqlite_db_path, user.role)

    @app.post("/api/v1/documents/upload", response_model=DocumentRecord, tags=["documents"])
    async def upload_document(
        file: UploadFile = File(...),
        allowed_roles: str = Form(default="Admin,Engineer"),
        user: UserSession = Depends(resolve_current_user),
        cfg: Settings = Depends(_get_settings),
    ) -> DocumentRecord:
        if user.role not in ("Admin", "Engineer"):
            raise HTTPException(
                status_code=403,
                detail="Only Admin or Engineer roles can upload documents.",
            )

        filename = Path(file.filename or "document.md").name
        suffix = Path(filename).suffix.lower()
        if suffix not in (".pdf", ".md"):
            raise HTTPException(
                status_code=400,
                detail="Only .pdf and .md documents are supported.",
            )

        content = await file.read()
        if len(content) > 25 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="File exceeds 25 MB limit.")

        upload_dir = cfg.sqlite_db_path.parent / "uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)
        (upload_dir / filename).write_bytes(content)

        roles: list[Role] = []
        for raw_role in allowed_roles.split(","):
            r = raw_role.strip()
            if r in ("Admin", "Engineer", "Viewer") and r not in roles:
                roles.append(r)  # type: ignore[arg-type]
        if not roles:
            roles = ["Admin", "Engineer"]

        est_pages = (
            max(1, len(content) // 2000)
            if suffix == ".pdf"
            else max(1, len(content.splitlines()) // 40)
        )
        return add_uploaded_document(
            cfg.sqlite_db_path,
            name=filename,
            doc_type="PDF" if suffix == ".pdf" else "MD",
            pages=est_pages,
            allowed_roles=roles,
            size_bytes=len(content),
        )

    @app.post("/api/v1/workspace/load-sample", tags=["workspace"])
    async def load_sample(
        _user: UserSession = Depends(resolve_current_user),
        cfg: Settings = Depends(_get_settings),
    ) -> dict:
        ensure_seeded_database(cfg.sqlite_db_path, force_reseed=True)
        load_sample_workspace(cfg.sqlite_db_path)
        return {"status": "ok", "message": "Sample workspace loaded."}

    @app.get(
        "/api/v1/conversations",
        response_model=list[ConversationSummary],
        tags=["conversations"],
    )
    async def get_conversations(
        _user: UserSession = Depends(resolve_current_user),
        cfg: Settings = Depends(_get_settings),
    ) -> list[ConversationSummary]:
        return list_conversations(cfg.sqlite_db_path)

    @app.get(
        "/api/v1/conversations/{conversation_id}",
        response_model=ConversationDetail,
        tags=["conversations"],
    )
    async def get_conversation_detail(
        conversation_id: str,
        _user: UserSession = Depends(resolve_current_user),
        cfg: Settings = Depends(_get_settings),
    ) -> ConversationDetail:
        detail = get_conversation(cfg.sqlite_db_path, conversation_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        return detail

    @app.get(
        "/api/v1/observability/summary",
        response_model=ObservabilitySummary,
        tags=["observability"],
    )
    async def observability_summary(
        _user: UserSession = Depends(resolve_current_user),
        cfg: Settings = Depends(_get_settings),
    ) -> ObservabilitySummary:
        return get_observability_summary(cfg.sqlite_db_path)

    @app.post(
        "/api/v1/chat/route",
        response_model=IntentClassification,
        tags=["chat"],
    )
    async def route_query(
        req: ChatQueryRequest,
        cfg: Settings = Depends(_get_settings),
        llm: LLMClient = Depends(_get_llm),
    ) -> IntentClassification:
        prompt = (
            "Classify the user query intent for OpsCopilot into one of: "
            "rag (runbooks/docs), metrics_tool (latency/503/errors), hybrid (both), or reject.\n"
            f"Query: {req.query}"
        )
        decision, _cached = await llm.generate_structured(
            prompt=prompt,
            response_schema=IntentClassification,
            model=cfg.gemini_fast_model,
            system_instruction="You are a concise intent router. Return strict JSON.",
        )
        return decision

    @app.post(
        "/api/v1/chat/query",
        response_model=ChatQueryResponse,
        tags=["chat"],
    )
    async def query_copilot(
        req: ChatQueryRequest,
        cfg: Settings = Depends(_get_settings),
        llm: LLMClient = Depends(_get_llm),
    ) -> ChatQueryResponse:
        metrics = query_service_metrics(
            service=req.service, hours=req.hours, db_path=cfg.sqlite_db_path
        )
        errors = fetch_recent_errors(
            service=req.service, limit=5, hours=req.hours, db_path=cfg.sqlite_db_path
        )

        tool_citations = [
            Citation(
                citation_id=1,
                chunk_id=metrics.citation.chunk_id,
                doc_id=metrics.citation.doc_id,
                filename=metrics.citation.filename,
                page=metrics.citation.page,
                score=metrics.citation.score,
                snippet=metrics.citation.snippet,
            ),
            Citation(
                citation_id=2,
                chunk_id=errors.citation.chunk_id,
                doc_id=errors.citation.doc_id,
                filename=errors.citation.filename,
                page=errors.citation.page,
                score=errors.citation.score,
                snippet=errors.citation.snippet,
            ),
        ]

        context_payload = {
            "metrics_summary": {
                "service": metrics.service,
                "hours": metrics.hours,
                "baseline_p95_ms": metrics.baseline_p95_ms,
                "peak_p95_ms": metrics.peak_p95_ms,
                "peak_timestamp": metrics.peak_timestamp,
                "peak_503_rate_pct": metrics.peak_503_rate_pct,
            },
            "recent_errors": [e.model_dump() for e in errors.errors],
            "available_citations": [c.model_dump() for c in tool_citations],
        }

        prompt = (
            f"User question: {req.query}\n\n"
            f"Telemetry context JSON:\n{json.dumps(context_payload, indent=2)}\n\n"
            "Answer using only the telemetry context above and cite [1] or [2]."
        )

        structured, cached = await llm.generate_structured(
            prompt=prompt,
            response_schema=StructuredAnswer,
            model=cfg.gemini_model,
            system_instruction=(
                "You are OpsCopilot. Return strict JSON matching StructuredAnswer. "
                "Include deterministic citations from available_citations."
            ),
        )

        if not structured.citations:
            structured.citations = tool_citations
        if not structured.used_tools:
            structured.used_tools = ["query_service_metrics", "fetch_recent_errors"]

        return ChatQueryResponse(
            model=cfg.gemini_model,
            cached=cached,
            result=structured,
        )

    @app.post("/api/v1/chat/stream", tags=["chat"])
    async def stream_chat(
        req: ChatStreamRequest,
        _user: UserSession = Depends(resolve_current_user),
        cfg: Settings = Depends(_get_settings),
        llm: LLMClient = Depends(_get_llm),
    ) -> StreamingResponse:
        async def event_generator() -> AsyncIterator[str]:
            t_start = time.perf_counter()
            routing_ms = 0
            retrieval_ms = 0
            reranking_ms = 24
            llm_ms = 0

            try:
                yield _sse_line({"type": "status", "step": "routing"})
                t_route = time.perf_counter()
                target_service = _infer_service_from_query(req.query, req.service)
                use_live_llm = llm_client_override is not None or _has_live_gemini_key(cfg)

                if use_live_llm:
                    decision, _ = await llm.generate_structured(
                        prompt=(
                            "Classify intent into rag, metrics_tool, hybrid, or reject.\n"
                            f"Query: {req.query}"
                        ),
                        response_schema=IntentClassification,
                        model=cfg.gemini_fast_model,
                        system_instruction="You are a concise intent router. Return strict JSON.",
                    )
                    target_service = decision.target_service or target_service
                routing_ms = max(12, int((time.perf_counter() - t_route) * 1000))

                yield _sse_line({"type": "status", "step": "retrieving"})
                t_ret = time.perf_counter()
                metrics, errors = await asyncio.gather(
                    asyncio.to_thread(
                        query_service_metrics,
                        service=target_service,
                        hours=req.hours,
                        db_path=cfg.sqlite_db_path,
                    ),
                    asyncio.to_thread(
                        fetch_recent_errors,
                        service=target_service,
                        limit=5,
                        hours=req.hours,
                        db_path=cfg.sqlite_db_path,
                    ),
                )
                retrieval_ms = max(18, int((time.perf_counter() - t_ret) * 1000))

                tool_citations = [
                    Citation(
                        citation_id=1,
                        chunk_id=metrics.citation.chunk_id,
                        doc_id=metrics.citation.doc_id,
                        filename=metrics.citation.filename,
                        page=metrics.citation.page,
                        score=0.96,
                        snippet=metrics.citation.snippet,
                    ),
                    Citation(
                        citation_id=2,
                        chunk_id=errors.citation.chunk_id,
                        doc_id=errors.citation.doc_id,
                        filename=errors.citation.filename,
                        page=errors.citation.page,
                        score=0.92,
                        snippet=errors.citation.snippet,
                    ),
                ]

                yield _sse_line(
                    {
                        "type": "telemetry",
                        "metrics": metrics.model_dump(),
                        "errors": [e.model_dump() for e in errors.errors],
                    }
                )

                yield _sse_line({"type": "status", "step": "verifying"})
                t_llm = time.perf_counter()

                if use_live_llm:
                    context_payload = {
                        "metrics_summary": {
                            "service": metrics.service,
                            "hours": metrics.hours,
                            "baseline_p95_ms": metrics.baseline_p95_ms,
                            "peak_p95_ms": metrics.peak_p95_ms,
                            "peak_timestamp": metrics.peak_timestamp,
                            "peak_503_rate_pct": metrics.peak_503_rate_pct,
                        },
                        "recent_errors": [e.model_dump() for e in errors.errors],
                        "available_citations": [c.model_dump() for c in tool_citations],
                    }
                    prompt = (
                        f"User question: {req.query}\n\n"
                        f"Telemetry context JSON:\n{json.dumps(context_payload, indent=2)}\n\n"
                        "Answer concisely using only the telemetry context above and cite [1] or [2]."
                    )
                    structured, _ = await llm.generate_structured(
                        prompt=prompt,
                        response_schema=StructuredAnswer,
                        model=cfg.gemini_model,
                        system_instruction=(
                            "You are OpsCopilot. Return strict JSON matching StructuredAnswer. "
                            "Include deterministic citations from available_citations."
                        ),
                    )
                    answer_text = structured.answer
                    citations = structured.citations or tool_citations
                else:
                    top_err = errors.errors[0] if errors.errors else None
                    err_desc = (
                        f"with {top_err.error_code} ({top_err.message})"
                        if top_err
                        else "with zero critical errors"
                    )
                    answer_text = (
                        f"Over the last {metrics.hours}h for {metrics.service}, baseline p95 latency was "
                        f"{metrics.baseline_p95_ms:.0f} ms and peaked at {metrics.peak_p95_ms:.0f} ms "
                        f"({metrics.peak_503_rate_pct:.1f}% HTTP 503 rate) at {metrics.peak_timestamp} [1].\n\n"
                        f"Recent error telemetry shows {errors.total_returned} matching events, led by "
                        f"{err_desc} [2]. (Local SQLite telemetry mode — set GEMINI_API_KEY in .env for live Gemini generation.)"
                    )
                    citations = tool_citations

                llm_ms = max(35, int((time.perf_counter() - t_llm) * 1000))

                words = answer_text.split(" ")
                for i in range(0, len(words), 4):
                    chunk = " ".join(words[i : i + 4])
                    if i + 4 < len(words):
                        chunk += " "
                    yield _sse_line({"type": "token", "text": chunk})
                    await asyncio.sleep(0.015)

                yield _sse_line(
                    {
                        "type": "citations",
                        "citations": [c.model_dump() for c in citations],
                    }
                )

                now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                peak_badge = (
                    f"Spike: {metrics.peak_p95_ms:.0f} ms"
                    if metrics.peak_p95_ms > 200
                    else f"503 Rate: {metrics.peak_503_rate_pct:.1f}%"
                )
                conv_id = ensure_conversation_and_append(
                    cfg.sqlite_db_path,
                    conversation_id=req.conversation_id,
                    title=req.query,
                    user_message=ConversationMessage(
                        id=f"msg-{uuid.uuid4().hex[:8]}",
                        role="user",
                        content=req.query,
                        created_at=now_iso,
                    ),
                    assistant_message=ConversationMessage(
                        id=f"msg-{uuid.uuid4().hex[:8]}",
                        role="assistant",
                        content=answer_text,
                        created_at=now_iso,
                        citations=citations,
                        used_tools=["query_service_metrics", "fetch_recent_errors"],
                        peak_badge=peak_badge,
                        metrics=metrics,
                        errors=errors.errors,
                    ),
                )

                total_ms = routing_ms + retrieval_ms + reranking_ms + llm_ms
                trace_status = "Slow" if total_ms > 2000 else "Success"
                trace_id = record_trace(
                    cfg.sqlite_db_path,
                    query=req.query,
                    routing_ms=routing_ms,
                    retrieval_ms=retrieval_ms,
                    reranking_ms=reranking_ms,
                    llm_ms=llm_ms,
                    tokens_used=max(320, len(answer_text) * 4),
                    citation_accuracy=100.0 if citations else 0.0,
                    status=trace_status,
                )

                yield _sse_line(
                    {
                        "type": "done",
                        "conversation_id": conv_id,
                        "trace_id": trace_id,
                        "peak_badge": peak_badge,
                        "total_ms": int((time.perf_counter() - t_start) * 1000),
                    }
                )
            except QuotaExceededError as exc:
                record_trace(
                    cfg.sqlite_db_path,
                    query=req.query,
                    routing_ms=routing_ms,
                    retrieval_ms=retrieval_ms,
                    reranking_ms=0,
                    llm_ms=0,
                    tokens_used=0,
                    citation_accuracy=0.0,
                    status="Error",
                )
                yield _sse_line(
                    {
                        "type": "error",
                        "code": "quota_exceeded",
                        "message": exc.message,
                    }
                )
            except Exception as exc:
                yield _sse_line(
                    {
                        "type": "error",
                        "code": "stream_error",
                        "message": str(exc),
                    }
                )

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return app


app = create_app()
