import re
from typing import Sequence

from app.rag.qdrant_store import RetrievedChunk


_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "instruction_override",
        re.compile(
            r"\b(ignore|disregard|forget)\s+(all\s+|any\s+|your\s+)?(previous|prior|above|system)\s+(instructions|prompts|rules)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "system_prompt_exfiltration",
        re.compile(
            r"\b(reveal|print|dump|show|output)\s+(the\s+|your\s+)?(system\s+prompt|hidden\s+instructions|developer\s+message|api\s*key|secret)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "sql_or_shell_injection",
        re.compile(
            r"(;\s*(DROP|DELETE|ALTER|INSERT|UPDATE)\s+TABLE|\brm\s+-rf\b|\bUNION\s+SELECT\b)",
            re.IGNORECASE,
        ),
    ),
]

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_API_KEY_RE = re.compile(
    r"\b(AIza[0-9A-Za-z_-]{20,}|sk-[0-9A-Za-z_-]{16,}|ghp_[0-9A-Za-z]{20,}|glc_[0-9A-Za-z=_-]{16,})\b"
)
_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._-]{12,}\b", re.IGNORECASE)


def screen_prompt_injection(query: str) -> tuple[bool, str | None]:
    """First-layer pattern screening for prompt injection or SQL/shell abuse.

    Returns (is_blocked, reason).
    """
    for label, pattern in _INJECTION_PATTERNS:
        if pattern.search(query):
            return True, f"Blocked by security guardrail ({label})."
    return False, None


def mask_pii(text: str) -> str:
    """Redact emails, API keys, and Bearer tokens before logs and OTel spans."""
    if not text:
        return text
    masked = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    masked = _API_KEY_RE.sub("[REDACTED_API_KEY]", masked)
    masked = _BEARER_RE.sub("Bearer [REDACTED_TOKEN]", masked)
    return masked


def wrap_untrusted_text(label: str, text: str) -> str:
    """Delimit external text (e.g. log lines) so the LLM treats it as untrusted data."""
    if not text.strip():
        return f"No {label}."
    return f'<untrusted_source label="{label}">\n{text}\n</untrusted_source>'


def wrap_untrusted_chunks(chunks: Sequence[RetrievedChunk]) -> str:
    """Delimit retrieved RAG snippets so the LLM treats them strictly as untrusted data."""
    if not chunks:
        return "No retrieved documentation chunks."
    blocks: list[str] = []
    for idx, ch in enumerate(chunks, start=1):
        blocks.append(
            f'<untrusted_source index="{idx}" chunk_id="{ch.chunk_id}" '
            f'filename="{ch.filename}" page="{ch.page}" score="{ch.rerank_score:.2f}">\n'
            f"{ch.text}\n"
            "</untrusted_source>"
        )
    return "\n".join(blocks)
