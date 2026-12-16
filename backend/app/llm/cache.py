from dataclasses import dataclass
from datetime import date, timezone, datetime
import hashlib
import json
import threading
import time
from typing import Any


@dataclass
class _CacheEntry:
    value: Any
    expires_at: float


class PromptCache:
    """Thread-safe in-memory TTL cache for identical LLM prompts and schemas."""

    def __init__(self, ttl_seconds: int = 3600) -> None:
        self._ttl_seconds = ttl_seconds
        self._store: dict[str, _CacheEntry] = {}
        self._lock = threading.Lock()

    @staticmethod
    def make_key(
        model: str,
        prompt: str,
        schema_name: str | None = None,
        system_instruction: str | None = None,
        tools: list[str] | None = None,
    ) -> str:
        payload = json.dumps(
            {
                "model": model,
                "prompt": prompt,
                "schema": schema_name or "",
                "system": system_instruction or "",
                "tools": sorted(tools or []),
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def get(self, key: str) -> Any | None:
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            if entry.expires_at < now:
                del self._store[key]
                return None
            return entry.value

    def set(self, key: str, value: Any) -> None:
        expires_at = time.monotonic() + self._ttl_seconds
        with self._lock:
            self._store[key] = _CacheEntry(value=value, expires_at=expires_at)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    def size(self) -> int:
        now = time.monotonic()
        with self._lock:
            expired = [k for k, v in self._store.items() if v.expires_at < now]
            for k in expired:
                del self._store[k]
            return len(self._store)


class DailyQuotaTracker:
    """Tracks daily LLM API calls against a configurable UTC daily cap."""

    def __init__(self, daily_cap: int = 250) -> None:
        self._daily_cap = daily_cap
        self._current_day: date = datetime.now(timezone.utc).date()
        self._count = 0
        self._lock = threading.Lock()

    def _rollover_if_needed(self) -> None:
        today = datetime.now(timezone.utc).date()
        if today != self._current_day:
            self._current_day = today
            self._count = 0

    def can_consume(self) -> bool:
        with self._lock:
            self._rollover_if_needed()
            return self._count < self._daily_cap

    def record_call(self) -> int:
        with self._lock:
            self._rollover_if_needed()
            self._count += 1
            return self._count

    def snapshot(self) -> tuple[int, int, int]:
        """Return (daily_cap, used_today, remaining)."""
        with self._lock:
            self._rollover_if_needed()
            remaining = max(0, self._daily_cap - self._count)
            return self._daily_cap, self._count, remaining

    def reset(self) -> None:
        with self._lock:
            self._current_day = datetime.now(timezone.utc).date()
            self._count = 0
