import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx
import pytest

from app.agents.graph import build_copilot_graph
from app.config import Settings
from app.db.seed import ensure_seeded_database
from app.main import create_app
from app.rag.embedder import LightweightDeterministicEmbedder
from app.rag.qdrant_store import QdrantHybridStore
from app.security.guardrails import mask_pii
from app.tools.loki_tools import (
    LokiClientError,
    build_logql_query,
    fetch_loki_errors,
    fetch_loki_logs,
    parse_loki_line,
)
from app.tools.telemetry_tools import resolve_recent_errors


def _loki_settings(tmp_path: Path, source: str = "loki") -> Settings:
    db_path = ensure_seeded_database(tmp_path / "telemetry.db", seed_errors=True)
    return Settings(
        sqlite_db_path=db_path,
        qdrant_url=":memory:",
        rag_use_local_models=False,
        otel_enabled=False,
        telemetry_source=source,  # type: ignore[arg-type]
        grafana_loki_url="https://logs-test.grafana.net",
        grafana_loki_user="12345",
        grafana_loki_token="glc_testtokenvalue1234567890",
        grafana_loki_app="soft-drink-portal",
        grafana_loki_label="app",
    )


def _sample_loki_response() -> dict:
    return {
        "status": "success",
        "data": {
            "resultType": "streams",
            "result": [
                {
                    "stream": {"app": "soft-drink-portal", "env": "prod"},
                    "values": [
                        [
                            "1735110002000000000",
                            json.dumps(
                                {
                                    "level": "error",
                                    "status_code": 503,
                                    "error_code": "db_timeout",
                                    "message": "Checkout timeout for user jane@example.com token glc_secretvalue1234567890",
                                }
                            ),
                        ],
                        [
                            "1735110001000000000",
                            "WARN upstream retry 502 on /api/orders",
                        ],
                    ],
                }
            ],
        },
    }


def test_build_logql_query_escapes_and_validates() -> None:
    q = build_logql_query(
        label_name="app",
        app_name='soft-drink-"portal"',
        level="error",
        search='timeout "db"',
    )
    assert q.startswith('{app="soft-drink-\\"portal\\""}')
    assert '|= "timeout \\"db\\""' in q
    assert "|~" in q

    with pytest.raises(LokiClientError):
        build_logql_query(label_name="app;drop", app_name="portal")


def test_parse_loki_line_json_and_plaintext_with_pii_masking() -> None:
    entry = parse_loki_line(
        "1735110002000000000",
        json.dumps(
            {
                "level": "ERROR",
                "status": 500,
                "error_code": "payment_failed",
                "msg": "Card failed for bob@acme.org key glc_abcdefghijklmnop12345",
            }
        ),
        {"app": "soft-drink-portal"},
        default_service="fallback",
    )
    assert entry.service == "soft-drink-portal"
    assert entry.level == "error"
    assert entry.status_code == 500
    assert entry.error_code == "payment_failed"
    assert "bob@acme.org" not in entry.message
    assert "glc_" not in entry.message
    assert "[REDACTED_EMAIL]" in entry.message
    assert "[REDACTED_API_KEY]" in entry.message

    plain = parse_loki_line(
        "1735110001000000000",
        "ERROR db_pool_exhausted HTTP 503 waiting for connection",
        {},
        default_service="soft-drink-portal",
    )
    assert plain.service == "soft-drink-portal"
    assert plain.level == "error"
    assert plain.status_code == 503
    assert plain.error_code == "db_pool_exhausted"


def test_mask_pii_redacts_grafana_cloud_token() -> None:
    masked = mask_pii("token=glc_eyJvIjoiMSIsIm4iOiJ0ZXN0In0=")
    assert "glc_" not in masked
    assert "[REDACTED_API_KEY]" in masked


def test_fetch_loki_logs_and_errors_via_mock_transport(tmp_path: Path) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json=_sample_loki_response())

    cfg = _loki_settings(tmp_path)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        logs_res = fetch_loki_logs(
            level="error",
            limit=10,
            hours=6,
            settings=cfg,
            http_client=client,
        )
        err_res = fetch_loki_errors(
            limit=5,
            hours=6,
            settings=cfg,
            http_client=client,
        )

    assert len(captured) == 2
    assert captured[0].url.path == "/loki/api/v1/query_range"
    assert captured[0].headers["authorization"].startswith("Basic ")
    assert logs_res.service == "soft-drink-portal"
    assert logs_res.total_returned == 2
    assert logs_res.citation.doc_id == "grafana-loki-logs"
    assert "jane@example.com" not in logs_res.logs[0].message
    assert "glc_" not in logs_res.logs[0].message

    assert err_res.total_returned == 2
    assert err_res.errors[0].error_code == "db_timeout"
    assert err_res.errors[0].status_code == 503
    assert err_res.citation.doc_id == "grafana-loki-errors"

    # Info logs (e.g. port 5000) must never be misclassified as errors
    info_payload = {
        "status": "success",
        "data": {
            "result": [
                {
                    "stream": {"app": "soft-drink-portal"},
                    "values": [
                        [
                            "1735110003000000000",
                            json.dumps(
                                {
                                    "level": "info",
                                    "message": "Backend server started",
                                    "port": 5000,
                                }
                            ),
                        ]
                    ],
                }
            ]
        },
    }
    with httpx.Client(
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, json=info_payload))
    ) as client:
        no_errs = fetch_loki_errors(limit=5, hours=6, settings=cfg, http_client=client)
    assert no_errs.total_returned == 0
    assert r"\b" in build_logql_query(label_name="app", app_name="soft-drink-portal", level="error")


def test_loki_error_handling_401_scope_429_and_unconfigured(tmp_path: Path) -> None:
    cfg = _loki_settings(tmp_path)

    with httpx.Client(
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(
                401, json={"status": "error", "error": "authentication error: invalid scope requested"}
            )
        )
    ) as client:
        with pytest.raises(LokiClientError) as exc_info:
            fetch_loki_logs(settings=cfg, http_client=client)
        assert exc_info.value.status_code == 401
        assert "logs:read" in exc_info.value.message

    with httpx.Client(
        transport=httpx.MockTransport(lambda _req: httpx.Response(429, text="rate limited"))
    ) as client:
        with pytest.raises(LokiClientError) as exc_info:
            fetch_loki_logs(settings=cfg, http_client=client)
        assert exc_info.value.status_code == 429

    unconfigured = Settings(sqlite_db_path=cfg.sqlite_db_path, grafana_loki_url="", otel_enabled=False)
    with pytest.raises(LokiClientError) as exc_info:
        fetch_loki_logs(settings=unconfigured)
    assert exc_info.value.status_code == 503


def test_resolve_recent_errors_hybrid_routing_and_api_endpoints(tmp_path: Path) -> None:
    cfg = _loki_settings(tmp_path, source="hybrid")

    # Local SQLite demo service stays on SQLite in hybrid mode
    sqlite_res = resolve_recent_errors(service="checkout-api", limit=3, hours=24, settings=cfg)
    assert sqlite_res.citation.doc_id == "sqlite-service-errors"
    assert sqlite_res.total_returned == 3

    # Non-SQLite service routes to Loki
    mock_logs = fetch_loki_logs(
        settings=cfg,
        http_client=httpx.Client(
            transport=httpx.MockTransport(lambda _req: httpx.Response(200, json=_sample_loki_response()))
        ),
    )
    app = create_app(settings_override=cfg)
    client = TestClient(app)

    with patch("app.main.fetch_loki_logs", return_value=mock_logs), patch(
        "app.tools.loki_tools.fetch_loki_logs", return_value=mock_logs
    ):
        logs_resp = client.get("/api/v1/telemetry/logs?service=soft-drink-portal&hours=6")
        assert logs_resp.status_code == 200
        assert logs_resp.json()["service"] == "soft-drink-portal"
        assert logs_resp.json()["total_returned"] == 2

        errs_resp = client.get("/api/v1/telemetry/errors?service=soft-drink-portal&limit=5")
        assert errs_resp.status_code == 200
        assert errs_resp.json()["citation"]["doc_id"] == "grafana-loki-errors"

    # LokiClientError translates cleanly to HTTP status via exception handler
    with patch(
        "app.tools.loki_tools._loki_get",
        side_effect=LokiClientError("invalid scope", status_code=401),
    ):
        fail_resp = client.get("/api/v1/telemetry/logs")
        assert fail_resp.status_code == 401
        assert fail_resp.json()["error"] == "loki_error"


@pytest.mark.asyncio
async def test_langgraph_routes_soft_drink_portal_to_loki(tmp_path: Path) -> None:
    cfg = _loki_settings(tmp_path, source="hybrid")
    store = QdrantHybridStore(settings=cfg, embedder=LightweightDeterministicEmbedder())
    mock_logs = fetch_loki_logs(
        settings=cfg,
        http_client=httpx.Client(
            transport=httpx.MockTransport(lambda _req: httpx.Response(200, json=_sample_loki_response()))
        ),
    )

    graph = build_copilot_graph(
        settings=cfg,
        llm=None,
        qdrant_store=store,
        use_live_llm=False,
    )

    with patch("app.tools.loki_tools.fetch_loki_logs", return_value=mock_logs), patch(
        "app.agents.graph.fetch_loki_logs", return_value=mock_logs
    ):
        state = await graph.ainvoke(
            {
                "query": "Show recent error logs for soft-drink-portal",
                "user_role": "Engineer",
                "hours": 24,
            }
        )

    assert state["target_service"] == "soft-drink-portal"
    assert state["metrics"] is None
    assert "fetch_loki_errors" in state["used_tools"]
    assert "fetch_loki_logs" in state["used_tools"]
    assert "query_service_metrics" not in state["used_tools"]
    assert any(c.doc_id == "grafana-loki-logs" for c in state["verified_citations"])
    assert state["citation_accuracy"] == 100.0

    # Loki failure returns a clean fallback message with 0.0 citation accuracy
    with patch(
        "app.tools.loki_tools._loki_get",
        side_effect=LokiClientError("auth failed (401)", status_code=401),
    ):
        err_state = await graph.ainvoke(
            {
                "query": "Show recent error logs for soft-drink-portal",
                "user_role": "Engineer",
                "hours": 24,
            }
        )

    assert err_state["fallback_reason"] == "loki_error"
    assert err_state["citation_accuracy"] == 0.0
    assert "auth failed (401)" in err_state["verified_answer"]


@pytest.mark.asyncio
async def test_router_ignores_hallucinated_target_service(tmp_path: Path) -> None:
    from app.schemas.chat import IntentClassification, StructuredAnswer

    cfg = _loki_settings(tmp_path, source="hybrid")
    store = QdrantHybridStore(settings=cfg, embedder=LightweightDeterministicEmbedder())
    mock_logs = fetch_loki_logs(
        settings=cfg,
        http_client=httpx.Client(
            transport=httpx.MockTransport(lambda _req: httpx.Response(200, json=_sample_loki_response()))
        ),
    )

    class _FakeLLM:
        async def generate_structured(self, *, response_schema, **_kwargs):
            if response_schema is IntentClassification:
                return IntentClassification(intent="metrics_tool", reason="logs", target_service="logging"), False
            return StructuredAnswer(intent="metrics_tool", answer="Latest log is db_timeout [2]."), False

    graph = build_copilot_graph(
        settings=cfg,
        llm=_FakeLLM(),  # type: ignore[arg-type]
        qdrant_store=store,
        use_live_llm=True,
    )

    with patch("app.tools.loki_tools.fetch_loki_logs", return_value=mock_logs), patch(
        "app.agents.graph.fetch_loki_logs", return_value=mock_logs
    ) as patched_logs:
        state = await graph.ainvoke(
            {"query": "check latest log", "user_role": "Engineer", "hours": 24}
        )

    assert state["target_service"] is None
    assert patched_logs.call_args.kwargs["service"] is None


@pytest.mark.asyncio
async def test_langgraph_guards_log_queries_limit_chart_and_retry(tmp_path: Path) -> None:
    from app.schemas.chat import IntentClassification, StructuredAnswer

    cfg = _loki_settings(tmp_path, source="loki")
    store = QdrantHybridStore(settings=cfg, embedder=LightweightDeterministicEmbedder())
    mock_logs = fetch_loki_logs(
        settings=cfg,
        http_client=httpx.Client(
            transport=httpx.MockTransport(lambda _req: httpx.Response(200, json=_sample_loki_response()))
        ),
    )

    synth_calls = 0

    class _FlakyLLM:
        async def generate_structured(self, *, response_schema, **_kwargs):
            nonlocal synth_calls
            if response_schema is IntentClassification:
                # Deliberately try to reject a log query — guardrail must override to metrics_tool
                return IntentClassification(intent="reject", reason="bad route"), False
            synth_calls += 1
            if synth_calls == 1:
                return StructuredAnswer(intent="metrics_tool", answer="No log tools are available."), False
            return StructuredAnswer(
                intent="metrics_tool",
                answer="Found 2 live Loki entries including db_timeout [3].",
            ), False

    graph = build_copilot_graph(
        settings=cfg,
        llm=_FlakyLLM(),  # type: ignore[arg-type]
        qdrant_store=store,
        use_live_llm=True,
    )

    with patch("app.tools.loki_tools.fetch_loki_logs", return_value=mock_logs), patch(
        "app.agents.graph.fetch_loki_logs", return_value=mock_logs
    ) as patched_logs:
        all_state = await graph.ainvoke(
            {"query": "provide all logs", "user_role": "Engineer", "hours": 24}
        )
        assert all_state["intent"] == "metrics_tool"
        assert patched_logs.call_args.kwargs["limit"] == 50
        assert synth_calls == 2  # verifier triggered self-correction retry
        assert "db_timeout" in all_state["verified_answer"]

        chart_state = await graph.ainvoke(
            {"query": "last two latest logs chart show me", "user_role": "Engineer", "hours": 24}
        )
        assert patched_logs.call_args.kwargs["limit"] == 2
        assert chart_state["metrics"] is not None
        assert chart_state["metrics"].citation.doc_id == "grafana-loki-volume"


