from abc import ABC, abstractmethod
import asyncio
from dataclasses import dataclass
import inspect
import json
import re
from typing import Any, AsyncIterator, Callable, TypeVar

from pydantic import BaseModel
from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from app.config import Settings, get_settings
from app.llm.cache import DailyQuotaTracker, PromptCache


T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """Base error raised by the LLM abstraction layer."""

    def __init__(self, message: str, status_code: int = 500) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class QuotaExceededError(LLMError):
    """Raised when the daily Gemini quota or retry budget is exhausted."""

    def __init__(
        self,
        message: str = (
            "Daily AI quota reached. Please wait a moment or try again after the quota resets."
        ),
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message=message, status_code=429)
        self.retry_after_seconds = retry_after_seconds


@dataclass
class StreamEvent:
    """Typed stream chunk yielded by stream_with_tools."""

    type: str  # "tool_call" | "tool_result" | "token" | "done"
    text: str = ""
    tool_name: str | None = None
    arguments: dict[str, Any] | None = None
    result_summary: str | None = None


def _extract_status_code(exc: BaseException) -> int | None:
    """Extract an HTTP status code from google-genai or generic HTTP exceptions."""
    for attr in ("code", "status_code", "status"):
        val = getattr(exc, attr, None)
        if isinstance(val, int):
            return val
    response = getattr(exc, "response", None)
    if response is not None:
        status = getattr(response, "status_code", None)
        if isinstance(status, int):
            return status
    match = re.search(r"\b(429|503|500|400|401|403|404)\b", str(exc))
    if match:
        return int(match.group(1))
    return None


def _is_daily_quota_error(exc: BaseException) -> bool:
    """Detect whether a 429 error explicitly indicates a daily RPD quota cap."""
    text = str(exc).lower()
    daily_markers = (
        "perday",
        "per_day",
        "requestsperday",
        "generaterequestsperday",
        "daily quota",
        "daily limit",
        "quota reached",
    )
    return any(marker in text for marker in daily_markers)


def _extract_retry_delay_seconds(exc: BaseException) -> float | None:
    """Honour any retryDelay / Retry-After value returned by the API."""
    for attr in ("retry_after", "retry_delay"):
        val = getattr(exc, attr, None)
        if isinstance(val, (int, float)) and val > 0:
            return float(val)

    response = getattr(exc, "response", None)
    if response is not None and hasattr(response, "headers"):
        header_val = response.headers.get("Retry-After") or response.headers.get("retry-after")
        if header_val:
            try:
                parsed = float(header_val)
                if parsed > 0:
                    return parsed
            except ValueError:
                pass

    text = str(exc)
    # Matches patterns like: "Please retry in 12.5s" or "retryDelay": "15s"
    patterns = [
        r"retry\s+in\s+(\d+(?:\.\d+)?)\s*s",
        r"retryDelay[\"'\s:=]+(\d+(?:\.\d+)?)\s*s?",
        r"retry_after[\"'\s:=]+(\d+(?:\.\d+)?)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            delay = float(match.group(1))
            if delay > 0:
                return delay
    return None


def _is_retryable_exception(exc: BaseException) -> bool:
    """Retry only transient HTTP 429 (non-daily) and HTTP 503 errors."""
    if isinstance(exc, QuotaExceededError):
        return False
    status = _extract_status_code(exc)
    if status == 429:
        return not _is_daily_quota_error(exc)
    if status == 503:
        return True
    return False


class _WaitWithApiRetryDelay:
    """Tenacity wait strategy combining exponential jitter with server retryDelay."""

    def __init__(self, initial: float = 0.5, max_wait: float = 8.0, jitter: float = 0.5) -> None:
        self._fallback = wait_exponential_jitter(initial=initial, max=max_wait, jitter=jitter)

    def __call__(self, retry_state: RetryCallState) -> float:
        base_wait = float(self._fallback(retry_state))
        outcome = retry_state.outcome
        if outcome and outcome.failed:
            exc = outcome.exception()
            if exc is not None:
                api_delay = _extract_retry_delay_seconds(exc)
                if api_delay is not None:
                    # Honour API retry delay (capped only against unreasonable values in tests/prod)
                    return min(max(api_delay, base_wait), 60.0)
        return base_wait


class LLMClient(ABC):
    """Configuration-boundary interface for all LLM providers."""

    @abstractmethod
    async def generate_structured(
        self,
        prompt: str,
        response_schema: type[T],
        *,
        model: str | None = None,
        system_instruction: str | None = None,
        use_cache: bool = True,
    ) -> tuple[T, bool]:
        """Generate a validated Pydantic object. Returns (parsed_model, cache_hit)."""

    @abstractmethod
    async def stream_with_tools(
        self,
        prompt: str,
        tools: list[Callable[..., Any]] | None = None,
        *,
        model: str | None = None,
        system_instruction: str | None = None,
    ) -> AsyncIterator[StreamEvent]:
        """Execute optional Python tools and stream response events."""


class GeminiClient(LLMClient):
    """Google AI Studio (google-genai) client with caching, retries, and quota tracking."""

    def __init__(
        self,
        settings: Settings | None = None,
        genai_client: Any | None = None,
        cache: PromptCache | None = None,
        quota_tracker: DailyQuotaTracker | None = None,
        retry_initial_wait: float = 0.5,
        retry_max_wait: float = 8.0,
    ) -> None:
        self._settings = settings or get_settings()
        self._genai_client = genai_client
        self._cache = cache or PromptCache(ttl_seconds=self._settings.llm_cache_ttl_seconds)
        self._quota = quota_tracker or DailyQuotaTracker(
            daily_cap=self._settings.llm_daily_request_cap
        )
        self._retry_initial_wait = retry_initial_wait
        self._retry_max_wait = retry_max_wait

    def _get_sdk_client(self) -> Any:
        if self._genai_client is not None:
            return self._genai_client
        if not self._settings.gemini_api_key:
            raise LLMError(
                "GEMINI_API_KEY is not configured. Set it in .env or environment variables.",
                status_code=500,
            )
        from google import genai

        self._genai_client = genai.Client(api_key=self._settings.gemini_api_key)
        return self._genai_client

    @property
    def cache(self) -> PromptCache:
        return self._cache

    @property
    def quota_tracker(self) -> DailyQuotaTracker:
        return self._quota

    def _build_retrying(self) -> AsyncRetrying:
        max_attempts = max(1, self._settings.llm_max_retries)
        return AsyncRetrying(
            retry=retry_if_exception(_is_retryable_exception),
            stop=stop_after_attempt(max_attempts),
            wait=_WaitWithApiRetryDelay(
                initial=self._retry_initial_wait,
                max_wait=self._retry_max_wait,
            ),
            reraise=True,
        )

    async def _call_with_resilience(self, fn: Callable[[], Any]) -> Any:
        if not self._quota.can_consume():
            raise QuotaExceededError()

        try:
            async for attempt in self._build_retrying():
                with attempt:
                    if not self._quota.can_consume():
                        raise QuotaExceededError()
                    self._quota.record_call()
                    result = fn()
                    if inspect.isawaitable(result):
                        return await result
                    return result
        except QuotaExceededError:
            raise
        except Exception as exc:
            status = _extract_status_code(exc)
            if status == 429:
                raise QuotaExceededError(
                    retry_after_seconds=_extract_retry_delay_seconds(exc)
                ) from exc
            raise LLMError(f"LLM request failed: {exc}", status_code=status or 502) from exc

    async def generate_structured(
        self,
        prompt: str,
        response_schema: type[T],
        *,
        model: str | None = None,
        system_instruction: str | None = None,
        use_cache: bool = True,
    ) -> tuple[T, bool]:
        resolved_model = model or self._settings.gemini_model
        cache_key = PromptCache.make_key(
            model=resolved_model,
            prompt=prompt,
            schema_name=response_schema.__name__,
            system_instruction=system_instruction,
        )

        if use_cache:
            cached = self._cache.get(cache_key)
            if cached is not None:
                return response_schema.model_validate(cached), True

        sdk = self._get_sdk_client()
        from google.genai import types

        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=response_schema,
            system_instruction=system_instruction,
            temperature=0.1,
        )

        def _invoke() -> Any:
            return sdk.models.generate_content(
                model=resolved_model,
                contents=prompt,
                config=config,
            )

        response = await self._call_with_resilience(lambda: asyncio.to_thread(_invoke))
        parsed = getattr(response, "parsed", None)
        if parsed is not None:
            model_obj = (
                parsed
                if isinstance(parsed, response_schema)
                else response_schema.model_validate(parsed)
            )
        else:
            raw_text = getattr(response, "text", "") or "{}"
            model_obj = response_schema.model_validate_json(raw_text)

        if use_cache:
            self._cache.set(cache_key, model_obj.model_dump())
        return model_obj, False

    async def stream_with_tools(
        self,
        prompt: str,
        tools: list[Callable[..., Any]] | None = None,
        *,
        model: str | None = None,
        system_instruction: str | None = None,
    ) -> AsyncIterator[StreamEvent]:
        resolved_model = model or self._settings.gemini_model
        sdk = self._get_sdk_client()
        from google.genai import types

        tool_list = tools or []
        tool_map: dict[str, Callable[..., Any]] = {fn.__name__: fn for fn in tool_list}

        config = types.GenerateContentConfig(
            tools=tool_list if tool_list else None,
            system_instruction=system_instruction,
            temperature=0.1,
        )

        contents: list[Any] = [prompt]

        # Resolve tool calls first (up to 3 tool rounds) so typed Python tools execute cleanly
        for _ in range(3):
            if tool_list:
                response = await self._call_with_resilience(
                    lambda c=list(contents): asyncio.to_thread(
                        sdk.models.generate_content,
                        model=resolved_model,
                        contents=c,
                        config=config,
                    )
                )
                function_calls = getattr(response, "function_calls", None) or []
                if function_calls:
                    model_content = response.candidates[0].content if getattr(response, "candidates", None) else None
                    if model_content is not None:
                        contents.append(model_content)

                    response_parts = []
                    for call in function_calls:
                        fn_name = getattr(call, "name", "")
                        fn_args = dict(getattr(call, "args", None) or {})
                        yield StreamEvent(
                            type="tool_call",
                            tool_name=fn_name,
                            arguments=fn_args,
                        )
                        fn = tool_map.get(fn_name)
                        if fn is None:
                            tool_output: dict[str, Any] = {"error": f"Unknown tool: {fn_name}"}
                        else:
                            raw_res = fn(**fn_args)
                            if inspect.isawaitable(raw_res):
                                raw_res = await raw_res
                            tool_output = (
                                raw_res.model_dump()
                                if isinstance(raw_res, BaseModel)
                                else {"result": raw_res}
                            )

                        summary = json.dumps(tool_output)[:240]
                        yield StreamEvent(
                            type="tool_result",
                            tool_name=fn_name,
                            result_summary=summary,
                        )
                        response_parts.append(
                            types.Part.from_function_response(
                                name=fn_name,
                                response=tool_output,
                            )
                        )
                    contents.append(types.Content(role="tool", parts=response_parts))
                    continue

                # No tool calls needed: yield text directly from the final response
                text = getattr(response, "text", "") or ""
                if text:
                    yield StreamEvent(type="token", text=text)
                yield StreamEvent(type="done")
                return

            # No tools provided: stream tokens directly
            def _stream_call() -> list[str]:
                chunks = sdk.models.generate_content_stream(
                    model=resolved_model,
                    contents=contents,
                    config=config,
                )
                return [getattr(ch, "text", "") or "" for ch in chunks]

            chunk_texts = await self._call_with_resilience(
                lambda: asyncio.to_thread(_stream_call)
            )
            for chunk_text in chunk_texts:
                if chunk_text:
                    yield StreamEvent(type="token", text=chunk_text)
            yield StreamEvent(type="done")
            return

        yield StreamEvent(type="done")


_default_client: GeminiClient | None = None


def get_llm_client(settings: Settings | None = None) -> LLMClient:
    """Return the configured LLMClient implementation (swappable via LLM_PROVIDER)."""
    global _default_client
    cfg = settings or get_settings()
    if cfg.llm_provider != "gemini":
        raise ValueError(f"Unsupported LLM_PROVIDER: {cfg.llm_provider}")
    if _default_client is None:
        _default_client = GeminiClient(settings=cfg)
    return _default_client
