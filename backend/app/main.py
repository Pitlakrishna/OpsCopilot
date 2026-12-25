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

from app.agents.graph import _has_live_gemini_key, build_copilot_graph
from app.auth import issue_demo_token, resolve_current_user
from app.config import Settings, get_settings
from app.db.firestore_store import FirestoreMirror
from app.db.seed import ensure_seeded_database
from app.db.workspace_store import (
    add_uploaded_document,
    delete_conversation,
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
from app.observability.otel import setup_opentelemetry
from app.rag.chunker import parse_and_chunk_bytes
from app.rag.qdrant_store import QdrantHybridStore
from app.rag.sample_corpus import ensure_sample_corpus_indexed
from app.schemas.chat import (
    ChatQueryRequest,
    ChatQueryResponse,
    HealthResponse,
    IntentClassification,
    QuotaStatusResponse,
    StructuredAnswer,
)
from app.schemas.telemetry import (
    LokiLogsResult,
    RecentErrorsResult,
    ServiceMetricsQueryResult,
)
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
from app.security.guardrails import mask_pii
from app.tools.loki_tools import LokiClientError, fetch_loki_logs
from app.tools.telemetry_tools import query_service_metrics, resolve_recent_errors


def _sse_line(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def create_app(
    settings_override: Settings | None = None,
    llm_client_override: LLMClient | None = None,
    qdrant_store_override: QdrantHybridStore | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = settings_override or get_settings()
    qdrant_store = qdrant_store_override or QdrantHybridStore(settings=settings)
    firestore_mirror = FirestoreMirror(settings=settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        ensure_seeded_database(settings.sqlite_db_path, seed_errors=False)
        ensure_workspace_tables(settings.sqlite_db_path, seed_sample=False)
        if settings.telemetry_source != "loki":
            try:
                await asyncio.to_thread(ensure_sample_corpus_indexed, qdrant_store, False)
            except Exception:
                # Allow API startup even if remote Qdrant is temporarily unreachable
                pass
        yield

    app = FastAPI(
        title=settings.app_name,
        version="0.2.0",
        lifespan=lifespan,
    )

    if settings_override is not None:
        app.dependency_overrides[get_settings] = lambda: settings

    setup_opentelemetry(app, settings)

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

    @app.exception_handler(LokiClientError)
    async def loki_error_handler(
        _request: Request, exc: LokiClientError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": "loki_error",
                "message": exc.message,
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
    async def login(
        req: LoginRequest,
        cfg: Settings = Depends(_get_settings),
    ) -> LoginResponse:
        if not cfg.allow_demo_auth:
            raise HTTPException(
                status_code=403,
                detail="Demo login is disabled; sign in with Firebase Auth.",
            )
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
        return await asyncio.to_thread(
            resolve_recent_errors,
            service=service,
            limit=limit,
            hours=hours,
            settings=cfg,
        )

    @app.get(
        "/api/v1/telemetry/logs",
        response_model=LokiLogsResult,
        tags=["telemetry"],
    )
    async def get_logs(
        service: str | None = Query(default=None),
        level: str | None = Query(default=None),
        search: str | None = Query(default=None),
        limit: int = Query(default=20, ge=1, le=100),
        hours: int = Query(default=24, ge=1, le=168),
        cfg: Settings = Depends(_get_settings),
    ) -> LokiLogsResult:
        return await asyncio.to_thread(
            fetch_loki_logs,
            service=service,
            level=level,
            search=search,
            limit=limit,
            hours=hours,
            settings=cfg,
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

        doc_id = f"doc-{uuid.uuid4().hex[:8]}"
        chunks, page_count = parse_and_chunk_bytes(
            content,
            doc_id=doc_id,
            filename=filename,
            allowed_roles=roles,
        )
        await asyncio.to_thread(qdrant_store.upsert_chunks, chunks)

        record = add_uploaded_document(
            cfg.sqlite_db_path,
            name=filename,
            doc_type="PDF" if suffix == ".pdf" else "MD",
            pages=page_count,
            allowed_roles=roles,
            size_bytes=len(content),
        )
        await asyncio.to_thread(firestore_mirror.save_document, record)
        return record

    @app.post("/api/v1/workspace/load-sample", tags=["workspace"])
    async def load_sample(
        _user: UserSession = Depends(resolve_current_user),
        cfg: Settings = Depends(_get_settings),
    ) -> dict:
        ensure_seeded_database(
            cfg.sqlite_db_path,
            force_reseed=True,
            seed_errors=(cfg.telemetry_source != "loki"),
        )
        load_sample_workspace(cfg.sqlite_db_path)
        indexed_chunks = await asyncio.to_thread(
            ensure_sample_corpus_indexed, qdrant_store, True
        )
        return {
            "status": "ok",
            "message": "Sample workspace loaded.",
            "indexed_chunks": indexed_chunks,
        }

    @app.get(
        "/api/v1/conversations",
        response_model=list[ConversationSummary],
        tags=["conversations"],
    )
    async def get_conversations(
        user: UserSession = Depends(resolve_current_user),
        cfg: Settings = Depends(_get_settings),
    ) -> list[ConversationSummary]:
        return list_conversations(cfg.sqlite_db_path, owner_uid=user.uid)

    @app.get(
        "/api/v1/conversations/{conversation_id}",
        response_model=ConversationDetail,
        tags=["conversations"],
    )
    async def get_conversation_detail(
        conversation_id: str,
        user: UserSession = Depends(resolve_current_user),
        cfg: Settings = Depends(_get_settings),
    ) -> ConversationDetail:
        detail = get_conversation(cfg.sqlite_db_path, conversation_id, owner_uid=user.uid)
        if detail is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        return detail

    @app.delete(
        "/api/v1/conversations/{conversation_id}",
        tags=["conversations"],
    )
    async def remove_conversation(
        conversation_id: str,
        user: UserSession = Depends(resolve_current_user),
        cfg: Settings = Depends(_get_settings),
    ) -> dict[str, str]:
        deleted = delete_conversation(
            cfg.sqlite_db_path, conversation_id, owner_uid=user.uid
        )
        if not deleted:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        return {"status": "deleted", "id": conversation_id}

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
            f"Query: {mask_pii(req.query)}"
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
        user: UserSession = Depends(resolve_current_user),
        cfg: Settings = Depends(_get_settings),
        llm: LLMClient = Depends(_get_llm),
    ) -> ChatQueryResponse:
        use_live_llm = llm_client_override is not None or _has_live_gemini_key(cfg)
        graph = build_copilot_graph(
            settings=cfg,
            llm=llm,
            qdrant_store=qdrant_store,
            use_live_llm=use_live_llm,
        )
        state = await graph.ainvoke(
            {
                "query": req.query,
                "user_role": user.role,
                "service": req.service,
                "hours": req.hours,
                "user_timezone": req.user_timezone,
                "tz_offset_minutes": req.tz_offset_minutes,
            }
        )
        structured = StructuredAnswer(
            intent=state.get("intent", "hybrid"),
            answer=state.get("verified_answer", ""),
            citations=state.get("verified_citations", []),
            used_tools=state.get("used_tools", []),
        )
        return ChatQueryResponse(
            model=cfg.gemini_model,
            cached=False,
            result=structured,
        )

    @app.post("/api/v1/chat/stream", tags=["chat"])
    async def stream_chat(
        req: ChatStreamRequest,
        user: UserSession = Depends(resolve_current_user),
        cfg: Settings = Depends(_get_settings),
        llm: LLMClient = Depends(_get_llm),
    ) -> StreamingResponse:
        async def event_generator() -> AsyncIterator[str]:
            t_start = time.perf_counter()
            queue: asyncio.Queue[dict | None] = asyncio.Queue()
            emitted_steps: list[str] = []

            async def _on_step(step: str) -> None:
                if step in emitted_steps:
                    return
                emitted_steps.append(step)
                await queue.put({"type": "status", "step": step})

            use_live_llm = llm_client_override is not None or _has_live_gemini_key(cfg)
            graph = build_copilot_graph(
                settings=cfg,
                llm=llm,
                qdrant_store=qdrant_store,
                use_live_llm=use_live_llm,
                on_step=_on_step,
            )

            async def _run_graph():
                try:
                    return await graph.ainvoke(
                        {
                            "query": req.query,
                            "user_role": user.role,
                            "service": req.service,
                            "hours": req.hours,
                            "user_timezone": req.user_timezone,
                            "tz_offset_minutes": req.tz_offset_minutes,
                        }
                    )
                finally:
                    await queue.put(None)

            task = asyncio.create_task(_run_graph())
            try:
                while True:
                    ev = await queue.get()
                    if ev is None:
                        break
                    yield _sse_line(ev)

                final_state = await task
                metrics = final_state.get("metrics")
                errors = final_state.get("errors")
                loki_logs = final_state.get("loki_logs")
                log_entries = loki_logs.logs if loki_logs else []
                if metrics is not None or errors is not None or log_entries:
                    yield _sse_line(
                        {
                            "type": "telemetry",
                            "metrics": metrics.model_dump() if metrics else None,
                            "errors": [e.model_dump() for e in errors.errors] if errors else [],
                            "logs": [entry.model_dump() for entry in log_entries],
                        }
                    )

                answer_text = final_state.get("verified_answer", "")
                citations = final_state.get("verified_citations", [])
                used_tools = final_state.get("used_tools", [])

                words = answer_text.split(" ")
                for i in range(0, len(words), 4):
                    chunk = " ".join(words[i : i + 4])
                    if i + 4 < len(words):
                        chunk += " "
                    yield _sse_line({"type": "token", "text": chunk})
                    await asyncio.sleep(0.012)

                yield _sse_line(
                    {
                        "type": "citations",
                        "citations": [c.model_dump() for c in citations],
                    }
                )

                now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                peak_badge = None
                if metrics is not None:
                    if metrics.citation.doc_id == "grafana-loki-volume":
                        peak_badge = f"Peak: {metrics.peak_p95_ms:.0f} logs/min"
                    else:
                        peak_badge = (
                            f"Spike: {metrics.peak_p95_ms:.0f} ms"
                            if metrics.peak_p95_ms > 200
                            else f"503 Rate: {metrics.peak_503_rate_pct:.1f}%"
                        )

                user_msg = ConversationMessage(
                    id=f"msg-{uuid.uuid4().hex[:8]}",
                    role="user",
                    content=req.query,
                    created_at=now_iso,
                )
                assistant_msg = ConversationMessage(
                    id=f"msg-{uuid.uuid4().hex[:8]}",
                    role="assistant",
                    content=answer_text,
                    created_at=now_iso,
                    citations=citations,
                    used_tools=used_tools,
                    peak_badge=peak_badge,
                    metrics=metrics,
                    errors=errors.errors if errors else [],
                    logs=log_entries,
                    steps=emitted_steps,
                    fallback_reason=final_state.get("fallback_reason"),
                )
                conv_id = ensure_conversation_and_append(
                    cfg.sqlite_db_path,
                    conversation_id=req.conversation_id,
                    title=mask_pii(req.query),
                    user_message=user_msg,
                    assistant_message=assistant_msg,
                    owner_uid=user.uid,
                )
                await asyncio.to_thread(
                    firestore_mirror.save_message, conv_id, mask_pii(req.query), user_msg
                )
                await asyncio.to_thread(
                    firestore_mirror.save_message, conv_id, mask_pii(req.query), assistant_msg
                )

                routing_ms = int(final_state.get("routing_ms", 0))
                retrieval_ms = int(final_state.get("retrieval_ms", 0))
                reranking_ms = int(final_state.get("reranking_ms", 0))
                llm_ms = int(final_state.get("llm_ms", 0))
                total_ms = routing_ms + retrieval_ms + reranking_ms + llm_ms
                trace_status = "Slow" if total_ms > 2000 else "Success"

                trace_id = record_trace(
                    cfg.sqlite_db_path,
                    query=mask_pii(req.query),
                    routing_ms=routing_ms,
                    retrieval_ms=retrieval_ms,
                    reranking_ms=reranking_ms,
                    llm_ms=llm_ms,
                    tokens_used=int(final_state.get("tokens_used", 0)),
                    citation_accuracy=float(final_state.get("citation_accuracy", 100.0)),
                    status=trace_status,
                )

                yield _sse_line(
                    {
                        "type": "done",
                        "conversation_id": conv_id,
                        "trace_id": trace_id,
                        "peak_badge": peak_badge or "",
                        "total_ms": int((time.perf_counter() - t_start) * 1000),
                        "used_tools": used_tools,
                        "steps": emitted_steps,
                        "fallback_reason": final_state.get("fallback_reason"),
                    }
                )
            except QuotaExceededError as exc:
                record_trace(
                    cfg.sqlite_db_path,
                    query=mask_pii(req.query),
                    routing_ms=0,
                    retrieval_ms=0,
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
                        "message": mask_pii(str(exc)),
                    }
                )

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return app


app = create_app()
