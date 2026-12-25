from functools import lru_cache
from pathlib import Path
from typing import Literal
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "OpsCopilot API"
    app_env: str = "development"
    log_level: str = "INFO"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://localhost:3000"]
    )

    # Provider boundary so Gemini AI Studio can swap to Vertex AI later
    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_fast_model: str = "gemini-3.5-flash-lite"
    llm_max_retries: int = 3
    llm_cache_ttl_seconds: int = 3600
    llm_daily_request_cap: int = 250

    # Hybrid RAG & Reranker
    qdrant_url: str = ":memory:"
    qdrant_api_key: str = ""
    qdrant_collection: str = "opscopilot_docs"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    sparse_embedding_model: str = "Qdrant/bm25"
    reranker_model: str = "BAAI/bge-reranker-base"
    rerank_threshold: float = 0.35
    rag_use_local_models: bool = True

    # Auth & Persistence
    allow_demo_auth: bool = True
    firebase_project_id: str = ""
    firebase_credentials_json: str = ""
    use_firestore: bool = False
    sqlite_db_path: Path = BASE_DIR / "data" / "telemetry.db"

    # OpenTelemetry & Arize Phoenix
    otel_enabled: bool = True
    otel_service_name: str = "opscopilot-api"
    phoenix_collector_endpoint: str = ""
    phoenix_api_key: str = ""

    # Telemetry Source & Grafana Cloud Loki
    telemetry_source: Literal["sqlite", "loki", "hybrid"] = "sqlite"
    grafana_loki_url: str = ""
    grafana_loki_user: str = ""
    grafana_loki_token: str = ""
    grafana_loki_app: str = "soft-drink-portal"
    grafana_loki_label: str = "app"
    grafana_loki_timeout_seconds: float = 15.0

    @field_validator("sqlite_db_path", mode="after")
    @classmethod
    def _resolve_sqlite_path(cls, value: Path) -> Path:
        """Resolve relative SQLite paths against backend/ so cwd never creates duplicate DBs."""
        return value if value.is_absolute() else (BASE_DIR / value).resolve()

    @property
    def loki_configured(self) -> bool:
        """Return True when Grafana Loki connection credentials are present."""
        return bool(
            self.grafana_loki_url.strip()
            and self.grafana_loki_user.strip()
            and self.grafana_loki_token.strip()
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
