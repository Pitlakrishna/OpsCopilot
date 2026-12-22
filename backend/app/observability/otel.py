from contextlib import contextmanager
import time
from typing import Any, Iterator

from app.config import Settings, get_settings
from app.security.guardrails import mask_pii


_OTEL_INITIALIZED = False


def setup_opentelemetry(app=None, settings: Settings | None = None) -> None:
    """Configure OpenTelemetry TracerProvider and optional Arize Phoenix OTLP export."""
    global _OTEL_INITIALIZED
    cfg = settings or get_settings()
    if not cfg.otel_enabled:
        return

    from opentelemetry import trace
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider

    if not _OTEL_INITIALIZED:
        resource = Resource.create({"service.name": cfg.otel_service_name})
        provider = TracerProvider(resource=resource)

        if cfg.phoenix_collector_endpoint:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                OTLPSpanExporter,
            )
            from opentelemetry.sdk.trace.export import BatchSpanProcessor

            headers: dict[str, str] = {}
            if cfg.phoenix_api_key:
                headers["api_key"] = cfg.phoenix_api_key
                headers["Authorization"] = f"Bearer {cfg.phoenix_api_key}"

            endpoint = cfg.phoenix_collector_endpoint.rstrip("/")
            if not endpoint.endswith("/v1/traces"):
                endpoint = f"{endpoint}/v1/traces"

            exporter = OTLPSpanExporter(endpoint=endpoint, headers=headers)
            provider.add_span_processor(BatchSpanProcessor(exporter))

        trace.set_tracer_provider(provider)
        _OTEL_INITIALIZED = True

    if app is not None:
        try:
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

            FastAPIInstrumentor.instrument_app(app)
        except Exception:
            pass


@contextmanager
def trace_agent_span(
    span_name: str,
    attributes: dict[str, Any] | None = None,
) -> Iterator[dict[str, Any]]:
    """Open an OpenTelemetry span capturing latency_ms, tokens_used, and masked attributes."""
    from opentelemetry import trace

    tracer = trace.get_tracer("opscopilot.agents")
    span_meta: dict[str, Any] = {"tokens_used": 0, "error": None}
    t0 = time.perf_counter()

    with tracer.start_as_current_span(span_name) as span:
        if attributes:
            for key, val in attributes.items():
                clean_val = mask_pii(val) if isinstance(val, str) else val
                span.set_attribute(key, clean_val)
        try:
            yield span_meta
        except Exception as exc:
            span_meta["error"] = mask_pii(str(exc))
            span.set_attribute("error", True)
            span.set_attribute("error.message", mask_pii(str(exc)))
            raise
        finally:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            span.set_attribute("latency_ms", latency_ms)
            span.set_attribute("tokens_used", int(span_meta.get("tokens_used", 0)))
            if span_meta.get("error"):
                span.set_attribute("error.detail", mask_pii(str(span_meta["error"])))
