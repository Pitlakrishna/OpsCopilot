from pathlib import Path
from types import SimpleNamespace
from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.db.seed import ensure_seeded_database
from app.llm.cache import DailyQuotaTracker, PromptCache
from app.llm.client import GeminiClient, LLMError, QuotaExceededError
from app.main import create_app
from app.schemas.chat import IntentClassification


class _FakeHttpError(Exception):
    def __init__(self, message: str, status_code: int, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        if retry_after is not None:
            self.response = SimpleNamespace(
                status_code=status_code,
                headers={"Retry-After": str(retry_after)},
            )


class _FakeModels:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: list[dict] = []

    def generate_content(self, *, model: str, contents, config=None):
        self.calls.append({"model": model, "contents": contents, "config": config})
        return self._handler(len(self.calls), model, contents, config)


class _FakeGenAIClient:
    def __init__(self, handler) -> None:
        self.models = _FakeModels(handler)


@pytest.mark.asyncio
async def test_config_driven_model_and_prompt_cache(tmp_path: Path) -> None:
    cfg = Settings(
        sqlite_db_path=tmp_path / "t.db",
        gemini_api_key="test-key",
        gemini_model="gemini-custom-flash",
        gemini_fast_model="gemini-custom-lite",
    )

    def _handler(attempt: int, model: str, _contents, _config):
        assert model == "gemini-custom-flash"
        return SimpleNamespace(
            parsed=IntentClassification(
                intent="metrics_tool",
                reason="Asks for service latency metrics.",
                target_service="checkout-api",
            ),
            text="",
        )

    fake_sdk = _FakeGenAIClient(_handler)
    client = GeminiClient(
        settings=cfg,
        genai_client=fake_sdk,
        cache=PromptCache(ttl_seconds=300),
        quota_tracker=DailyQuotaTracker(daily_cap=50),
    )

    first, cached_first = await client.generate_structured(
        "Show checkout-api latency", IntentClassification
    )
    second, cached_second = await client.generate_structured(
        "Show checkout-api latency", IntentClassification
    )

    assert first.intent == "metrics_tool"
    assert cached_first is False
    assert second == first
    assert cached_second is True
    assert len(fake_sdk.models.calls) == 1


@pytest.mark.asyncio
async def test_429_transient_retry_honours_delay_and_recovers(tmp_path: Path) -> None:
    cfg = Settings(
        sqlite_db_path=tmp_path / "t.db",
        gemini_api_key="test-key",
        gemini_model="gemini-test-flash",
        llm_max_retries=3,
    )

    def _handler(attempt: int, _model: str, _contents, _config):
        if attempt < 3:
            raise _FakeHttpError(
                "429 RESOURCE_EXHAUSTED. Please retry in 0.02s",
                status_code=429,
                retry_after=0.02,
            )
        return SimpleNamespace(
            parsed=IntentClassification(intent="rag", reason="Recovered on 3rd attempt"),
            text="",
        )

    fake_sdk = _FakeGenAIClient(_handler)
    client = GeminiClient(
        settings=cfg,
        genai_client=fake_sdk,
        retry_initial_wait=0.01,
        retry_max_wait=0.05,
    )

    res, cached = await client.generate_structured("Check runbook", IntentClassification)
    assert res.intent == "rag"
    assert cached is False
    assert len(fake_sdk.models.calls) == 3


@pytest.mark.asyncio
async def test_429_exhausted_raises_friendly_quota_reached(tmp_path: Path) -> None:
    cfg = Settings(
        sqlite_db_path=tmp_path / "t.db",
        gemini_api_key="test-key",
        gemini_model="gemini-test-flash",
        llm_max_retries=3,
    )

    def _handler(_attempt: int, _model: str, _contents, _config):
        raise _FakeHttpError(
            "429 Too Many Requests. Please retry in 0.01s",
            status_code=429,
            retry_after=0.01,
        )

    fake_sdk = _FakeGenAIClient(_handler)
    client = GeminiClient(
        settings=cfg,
        genai_client=fake_sdk,
        retry_initial_wait=0.01,
        retry_max_wait=0.02,
    )

    with pytest.raises(QuotaExceededError) as exc_info:
        await client.generate_structured("Any query", IntentClassification)

    assert exc_info.value.status_code == 429
    assert "quota reached" in exc_info.value.message.lower()
    assert len(fake_sdk.models.calls) == 3


@pytest.mark.asyncio
async def test_daily_429_quota_fails_immediately_without_retries(tmp_path: Path) -> None:
    cfg = Settings(
        sqlite_db_path=tmp_path / "t.db",
        gemini_api_key="test-key",
        gemini_model="gemini-test-flash",
        llm_max_retries=3,
    )

    def _handler(_attempt: int, _model: str, _contents, _config):
        raise _FakeHttpError(
            "429 Quota exceeded for quota metric GenerateRequestsPerDay",
            status_code=429,
        )

    fake_sdk = _FakeGenAIClient(_handler)
    client = GeminiClient(
        settings=cfg,
        genai_client=fake_sdk,
        retry_initial_wait=0.01,
        retry_max_wait=0.02,
    )

    with pytest.raises(QuotaExceededError):
        await client.generate_structured("Daily cap test", IntentClassification)

    assert len(fake_sdk.models.calls) == 1


@pytest.mark.asyncio
async def test_503_retries_and_400_does_not_retry(tmp_path: Path) -> None:
    cfg = Settings(
        sqlite_db_path=tmp_path / "t.db",
        gemini_api_key="test-key",
        gemini_model="gemini-test-flash",
        llm_max_retries=3,
    )

    def _handler_503(attempt: int, _model: str, _contents, _config):
        if attempt == 1:
            raise _FakeHttpError("503 Service Unavailable", status_code=503)
        return SimpleNamespace(
            parsed=IntentClassification(intent="hybrid", reason="OK after 503"),
            text="",
        )

    sdk_503 = _FakeGenAIClient(_handler_503)
    client_503 = GeminiClient(
        settings=cfg,
        genai_client=sdk_503,
        retry_initial_wait=0.01,
        retry_max_wait=0.02,
    )
    res, _ = await client_503.generate_structured("Hybrid query", IntentClassification)
    assert res.intent == "hybrid"
    assert len(sdk_503.models.calls) == 2

    def _handler_400(_attempt: int, _model: str, _contents, _config):
        raise _FakeHttpError("400 Bad Request", status_code=400)

    sdk_400 = _FakeGenAIClient(_handler_400)
    client_400 = GeminiClient(
        settings=cfg,
        genai_client=sdk_400,
        retry_initial_wait=0.01,
        retry_max_wait=0.02,
    )
    with pytest.raises(LLMError) as exc_info:
        await client_400.generate_structured("Bad request", IntentClassification)
    assert exc_info.value.status_code == 400
    assert len(sdk_400.models.calls) == 1


def test_fastapi_returns_friendly_429_on_quota_exhaustion(tmp_path: Path) -> None:
    db_path = ensure_seeded_database(tmp_path / "telemetry.db")
    cfg = Settings(
        sqlite_db_path=db_path,
        gemini_api_key="test-key",
        gemini_model="gemini-test-flash",
        llm_daily_request_cap=0,  # Immediate quota exhaustion
        qdrant_url=":memory:",
        rag_use_local_models=False,
        otel_enabled=False,
    )
    fake_sdk = _FakeGenAIClient(lambda *_args: None)
    llm_client = GeminiClient(
        settings=cfg,
        genai_client=fake_sdk,
        quota_tracker=DailyQuotaTracker(daily_cap=0),
    )
    app = create_app(settings_override=cfg, llm_client_override=llm_client)
    http = TestClient(app)

    resp = http.post("/api/v1/chat/query", json={"query": "Why did checkout-api spike?"})
    assert resp.status_code == 429
    payload = resp.json()
    assert payload["error"] == "quota_exceeded"
    assert "quota reached" in payload["message"].lower()
