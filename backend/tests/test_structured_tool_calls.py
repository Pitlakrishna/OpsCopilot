from pathlib import Path
from types import SimpleNamespace
from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.db.seed import ensure_seeded_database
from app.llm.client import GeminiClient
from app.main import create_app
from app.schemas.chat import IntentClassification, StructuredAnswer
from app.tools.telemetry_tools import fetch_recent_errors, query_service_metrics


class _FakeToolModels:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self.calls: list[dict] = []

    def generate_content(self, *, model: str, contents, config=None):
        self.calls.append({"model": model, "contents": contents, "config": config})
        step = len(self.calls)

        # Simulate tool-calling round-trip for stream_with_tools
        if config and getattr(config, "tools", None):
            if step == 1:
                call = SimpleNamespace(
                    name="query_service_metrics",
                    args={"service": "checkout-api", "hours": 24},
                )
                return SimpleNamespace(
                    function_calls=[call],
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    text="",
                )
            return SimpleNamespace(
                function_calls=[],
                candidates=[],
                text="checkout-api peaked at 1420 ms with 18.4% 503 errors [sqlite_metrics_checkout-api_24h].",
            )

        # Simulate structured JSON responses
        schema = getattr(config, "response_schema", None)
        if schema is IntentClassification:
            return SimpleNamespace(
                parsed=IntentClassification(
                    intent="metrics_tool",
                    reason="Query asks about latency and errors",
                    target_service="checkout-api",
                ),
                text="",
            )

        return SimpleNamespace(
            parsed=StructuredAnswer(
                intent="metrics_tool",
                answer="checkout-api hit 1,420 ms p95 latency and 18.4% 503s at 14:20 UTC [1], matching pg_pool_exhausted errors [2].",
                citations=[],
                used_tools=[],
            ),
            text="",
        )


class _FakeToolGenAIClient:
    def __init__(self, db_path: Path) -> None:
        self.models = _FakeToolModels(db_path)


@pytest.mark.asyncio
async def test_stream_with_tools_executes_sqlite_tool(tmp_path: Path) -> None:
    db_path = ensure_seeded_database(tmp_path / "telemetry.db")
    cfg = Settings(
        sqlite_db_path=db_path,
        gemini_api_key="test-key",
        gemini_model="gemini-test-flash",
    )
    fake_sdk = _FakeToolGenAIClient(db_path)
    llm_client = GeminiClient(settings=cfg, genai_client=fake_sdk)

    def _query_metrics(service: str | None = None, hours: int = 24):
        return query_service_metrics(service=service, hours=hours, db_path=db_path)

    _query_metrics.__name__ = "query_service_metrics"

    events = []
    async for ev in llm_client.stream_with_tools(
        "Check checkout-api metrics",
        tools=[_query_metrics, fetch_recent_errors],
    ):
        events.append(ev)

    types = [e.type for e in events]
    assert types == ["tool_call", "tool_result", "token", "done"]
    assert events[0].tool_name == "query_service_metrics"
    assert "1420.0" in (events[1].result_summary or "")
    assert "1420 ms" in events[2].text


def test_chat_route_and_structured_query_endpoints(tmp_path: Path) -> None:
    db_path = ensure_seeded_database(tmp_path / "telemetry.db", seed_errors=True)
    cfg = Settings(
        sqlite_db_path=db_path,
        gemini_api_key="test-key",
        gemini_model="gemini-test-flash",
        gemini_fast_model="gemini-test-flash-lite",
        qdrant_url=":memory:",
        rag_use_local_models=False,
        otel_enabled=False,
        telemetry_source="sqlite",
    )
    fake_sdk = _FakeToolGenAIClient(db_path)
    llm_client = GeminiClient(settings=cfg, genai_client=fake_sdk)
    app = create_app(settings_override=cfg, llm_client_override=llm_client)
    http = TestClient(app)

    route_resp = http.post(
        "/api/v1/chat/route",
        json={"query": "Show checkout-api latency over the last 24h"},
    )
    assert route_resp.status_code == 200
    assert route_resp.json()["intent"] == "metrics_tool"
    assert fake_sdk.models.calls[0]["model"] == "gemini-test-flash-lite"

    query_resp = http.post(
        "/api/v1/chat/query",
        json={"query": "Why did checkout-api throw 503 errors?", "service": "checkout-api"},
    )
    assert query_resp.status_code == 200
    payload = query_resp.json()
    assert payload["model"] == "gemini-test-flash"
    assert payload["result"]["used_tools"] == [
        "query_service_metrics",
        "fetch_recent_errors",
    ]
    assert len(payload["result"]["citations"]) == 2
    assert payload["result"]["citations"][0]["doc_id"] == "sqlite-service-metrics"
    assert payload["result"]["citations"][1]["doc_id"] == "sqlite-service-errors"
