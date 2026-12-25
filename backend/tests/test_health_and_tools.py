from pathlib import Path
import sqlite3
from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.db.seed import ensure_seeded_database, get_readonly_connection
from app.main import create_app
from app.tools.telemetry_tools import fetch_recent_errors, query_service_metrics


def test_seeded_database_is_read_only(tmp_path: Path) -> None:
    db_path = ensure_seeded_database(tmp_path / "telemetry.db")
    with get_readonly_connection(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM service_metrics").fetchone()[0]
        assert count > 0
        with pytest.raises(sqlite3.OperationalError):
            conn.execute(
                "DELETE FROM service_errors"
            )


def test_query_service_metrics_returns_checkout_spike(tmp_path: Path) -> None:
    db_path = ensure_seeded_database(tmp_path / "telemetry.db")
    result = query_service_metrics(service="checkout-api", hours=24, db_path=db_path)

    assert result.service == "checkout-api"
    assert result.peak_p95_ms == 1420.0
    assert result.peak_503_rate_pct == 18.4
    assert "14:20:00Z" in result.peak_timestamp
    assert result.baseline_p95_ms < 100.0
    assert len(result.points) > 10
    assert result.citation.doc_id == "sqlite-service-metrics"


def test_fetch_recent_errors_returns_top_5(tmp_path: Path) -> None:
    db_path = ensure_seeded_database(tmp_path / "telemetry.db", seed_errors=True)
    result = fetch_recent_errors(limit=5, hours=24, db_path=db_path)

    assert result.total_returned == 5
    assert result.errors[0].error_code == "pg_pool_exhausted"
    assert result.errors[0].service == "checkout-api"
    assert result.citation.doc_id == "sqlite-service-errors"


def test_health_and_telemetry_endpoints(tmp_path: Path) -> None:
    db_path = ensure_seeded_database(tmp_path / "telemetry.db", seed_errors=True)
    cfg = Settings(
        sqlite_db_path=db_path,
        gemini_model="gemini-3.7-flash-test",
        gemini_fast_model="gemini-3.7-flash-lite-test",
        qdrant_url=":memory:",
        rag_use_local_models=False,
        otel_enabled=False,
        telemetry_source="sqlite",
    )
    app = create_app(settings_override=cfg)
    client = TestClient(app)

    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    body = health_resp.json()
    assert body["status"] == "ok"
    assert body["model"] == "gemini-3.7-flash-test"
    assert body["fast_model"] == "gemini-3.7-flash-lite-test"
    assert body["sqlite_ready"] is True

    metrics_resp = client.get("/api/v1/telemetry/metrics?service=checkout-api&hours=24")
    assert metrics_resp.status_code == 200
    assert metrics_resp.json()["peak_p95_ms"] == 1420.0

    errors_resp = client.get("/api/v1/telemetry/errors?limit=5")
    assert errors_resp.status_code == 200
    assert errors_resp.json()["total_returned"] == 5

    quota_resp = client.get("/api/v1/quota")
    assert quota_resp.status_code == 200
    assert quota_resp.json()["daily_cap"] == cfg.llm_daily_request_cap
