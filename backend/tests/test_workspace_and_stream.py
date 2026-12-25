from pathlib import Path
from fastapi.testclient import TestClient

from app.config import Settings
from app.db.seed import ensure_seeded_database
from app.db.workspace_store import ensure_workspace_tables
from app.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    db_path = ensure_seeded_database(tmp_path / "telemetry.db", seed_errors=True)
    ensure_workspace_tables(db_path, seed_sample=True)
    cfg = Settings(
        sqlite_db_path=db_path,
        gemini_api_key="",
        app_env="development",
        qdrant_url=":memory:",
        rag_use_local_models=False,
        otel_enabled=False,
        telemetry_source="sqlite",
    )
    app = create_app(settings_override=cfg)
    return TestClient(app)


def test_auth_rbac_and_document_upload(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    # Login as Viewer -> should not see Admin-only docs and cannot upload
    viewer_login = client.post(
        "/api/v1/auth/login",
        json={"email": "viewer@opscopilot.dev", "role": "Viewer", "provider": "demo"},
    )
    assert viewer_login.status_code == 200
    viewer_token = viewer_login.json()["access_token"]

    viewer_docs = client.get(
        "/api/v1/documents",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert viewer_docs.status_code == 200
    names = [d["name"] for d in viewer_docs.json()["documents"]]
    assert "firebase-rbac-claims.pdf" not in names

    forbidden_upload = client.post(
        "/api/v1/documents/upload",
        headers={"Authorization": f"Bearer {viewer_token}"},
        files={"file": ("note.md", b"# Hello", "text/markdown")},
        data={"allowed_roles": "Viewer"},
    )
    assert forbidden_upload.status_code == 403

    # Login as Engineer -> can upload .md and see it
    eng_login = client.post(
        "/api/v1/auth/login",
        json={"email": "alex@opscopilot.dev", "role": "Engineer", "provider": "demo"},
    )
    eng_token = eng_login.json()["access_token"]
    ok_upload = client.post(
        "/api/v1/documents/upload",
        headers={"Authorization": f"Bearer {eng_token}"},
        files={"file": ("runbook-note.md", b"# Runbook\nCheck pool", "text/markdown")},
        data={"allowed_roles": "Admin,Engineer"},
    )
    assert ok_upload.status_code == 200
    assert ok_upload.json()["name"] == "runbook-note.md"
    assert ok_upload.json()["doc_type"] == "MD"


def test_conversations_observability_and_sse_stream(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "alex@opscopilot.dev", "role": "Engineer", "provider": "demo"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    convs = client.get("/api/v1/conversations", headers=headers)
    assert convs.status_code == 200
    assert len(convs.json()) >= 2

    obs = client.get("/api/v1/observability/summary", headers=headers)
    assert obs.status_code == 200
    assert len(obs.json()["stage_latencies"]) == 4

    with client.stream(
        "POST",
        "/api/v1/chat/stream",
        headers=headers,
        json={"query": "Show checkout-api latency and recent errors", "hours": 24},
    ) as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())

    assert '"type": "status", "step": "routing"' in body
    assert '"type": "status", "step": "retrieving"' in body
    assert '"type": "status", "step": "verifying"' in body
    assert '"type": "telemetry"' in body
    assert '"type": "citations"' in body
    assert '"type": "done"' in body

    # Delete the newly created conversation and confirm it returns 404 afterward
    updated_convs = client.get("/api/v1/conversations", headers=headers).json()
    target_id = updated_convs[0]["id"]
    del_resp = client.delete(f"/api/v1/conversations/{target_id}", headers=headers)
    assert del_resp.status_code == 200
    assert del_resp.json() == {"status": "deleted", "id": target_id}

    after_convs = client.get("/api/v1/conversations", headers=headers).json()
    assert all(c["id"] != target_id for c in after_convs)

    missing_resp = client.delete(f"/api/v1/conversations/{target_id}", headers=headers)
    assert missing_resp.status_code == 404
