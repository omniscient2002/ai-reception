"""OpenTelemetry setup (doc 11): tracing + metrics, OTLP export.

Vendor-neutral by construction: everything exports over OTLP; swapping
backends (Grafana Cloud, Jaeger, anyone) is an endpoint change. When no
OTLP endpoint is configured the SDK still runs (in-process, zero export)
so spans/metrics remain testable and nothing crashes.
"""
from typing import Any

from opentelemetry import metrics, trace
from opentelemetry.metrics import Counter, Histogram
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Tracer, get_current_span

from receptionist.config import Settings

_initialized = False

booking_total: Counter
tool_executions_total: Counter
tool_latency_ms: Histogram
webhook_processing_ms: Histogram
webhook_failures_total: Counter
security_events_total: Counter

# Streaming-STT latency/health metrics (Priority #1). Initialized to None so
# downstream code is safe even before ``setup_telemetry`` runs (e.g. the
# synthetic benchmark); the guarded helpers below no-op in that case.
stt_eot_to_final_ms: Histogram | None = None
stt_interim_latency_ms: Histogram | None = None
stt_stream_failure_total: Counter | None = None
stt_stream_drop_total: Counter | None = None
fmr_ms: Histogram | None = None
tts_ttfb_ms: Histogram | None = None
tts_total_ms: Histogram | None = None


def setup_telemetry(
    settings: Settings,
    *,
    force: bool = False,
    extra_span_processors: tuple[Any, ...] = (),
    extra_metric_readers: tuple[Any, ...] = (),
) -> None:
    global _initialized, booking_total, tool_executions_total, tool_latency_ms
    global webhook_processing_ms, webhook_failures_total, security_events_total
    global stt_eot_to_final_ms, stt_interim_latency_ms, stt_stream_failure_total
    global stt_stream_drop_total, fmr_ms, tts_ttfb_ms, tts_total_ms
    if _initialized and not force:
        return
    _initialized = True

    resource = Resource.create({
        "service.name": settings.otel_service_name,
        "deployment.environment": settings.app_env,
    })

    tracer_provider = TracerProvider(resource=resource)
    metric_readers: list[Any] = list(extra_metric_readers)
    endpoint = settings.otel_exporter_otlp_endpoint
    if endpoint:
        from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

        tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
        metric_readers.append(PeriodicExportingMetricReader(OTLPMetricExporter(endpoint=endpoint)))
    for processor in extra_span_processors:
        tracer_provider.add_span_processor(processor)

    trace.set_tracer_provider(tracer_provider)
    metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=metric_readers))

    meter = metrics.get_meter(settings.otel_service_name)
    booking_total = meter.create_counter(
        "booking_total", description="Booking attempts by terminal status",
    )
    tool_executions_total = meter.create_counter(
        "tool_executions_total", description="Tool executions by tool and status",
    )
    tool_latency_ms = meter.create_histogram(
        "tool_latency_ms", description="Tool execution latency in milliseconds",
    )
    webhook_processing_ms = meter.create_histogram(
        "webhook_processing_ms", description="Webhook handler latency in milliseconds",
    )
    webhook_failures_total = meter.create_counter(
        "webhook_failures_total", description="Webhook failures by provider and code",
    )
    security_events_total = meter.create_counter(
        "security_events_total", description="Security events by kind",
    )
    stt_eot_to_final_ms = meter.create_histogram(
        "stt_eot_to_final_ms", description="End-of-turn → final STT transcript latency (ms)",
    )
    stt_interim_latency_ms = meter.create_histogram(
        "stt_interim_latency_ms", description="Speech start → first STT partial latency (ms)",
    )
    stt_stream_failure_total = meter.create_counter(
        "stt_stream_failure_total", description="Streaming STT session failures by reason",
    )
    stt_stream_drop_total = meter.create_counter(
        "stt_stream_drop_total", description="Streaming STT chunks dropped under backpressure",
    )
    fmr_ms = meter.create_histogram(
        "fmr_ms", description="First meaningful response latency from end-of-speech (ms)",
    )
    tts_ttfb_ms = meter.create_histogram(
        "tts_ttfb_ms", description="TTS time-to-first-audio (request start → first chunk, ms)",
    )
    tts_total_ms = meter.create_histogram(
        "tts_total_ms", description="TTS total synthesis latency (ms)",
    )


def record_fmr(ms: float) -> None:
    if fmr_ms is not None:
        fmr_ms.record(ms)


def record_stt_eot_to_final(ms: float) -> None:
    if stt_eot_to_final_ms is not None:
        stt_eot_to_final_ms.record(ms)


def record_stt_interim_latency(ms: float) -> None:
    if stt_interim_latency_ms is not None:
        stt_interim_latency_ms.record(ms)


def count_stt_stream_failure(reason: str) -> None:
    if stt_stream_failure_total is not None:
        stt_stream_failure_total.add(1, {"reason": reason})


def count_stt_stream_drop(n: int) -> None:
    if stt_stream_drop_total is not None:
        stt_stream_drop_total.add(n)


def record_tts_ttfb(ms: float) -> None:
    if tts_ttfb_ms is not None:
        tts_ttfb_ms.record(ms)


def record_tts_total(ms: float) -> None:
    if tts_total_ms is not None:
        tts_total_ms.record(ms)


def tracer() -> Tracer:
    return trace.get_tracer("receptionist")


def current_trace_id() -> str | None:
    ctx = get_current_span().get_span_context()
    if not ctx or not ctx.trace_id:
        return None
    return format(ctx.trace_id, "032x")


def instrument_sqlalchemy(engine: Any) -> None:
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

    SQLAlchemyInstrumentor().instrument(engine=engine.sync_engine)


def instrument_fastapi(app: Any) -> None:
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

    FastAPIInstrumentor.instrument_app(app)


def instrument_httpx() -> None:
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

    HTTPXClientInstrumentor().instrument()


def instrument_redis() -> None:
    from opentelemetry.instrumentation.redis import RedisInstrumentor

    RedisInstrumentor().instrument()
