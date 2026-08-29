import pytest

from receptionist import telemetry


@pytest.fixture
def in_memory_telemetry():
    from tests.conftest import TEST_METRIC_READER, TEST_SPAN_EXPORTER

    TEST_SPAN_EXPORTER.clear()
    yield TEST_SPAN_EXPORTER, TEST_METRIC_READER
    TEST_SPAN_EXPORTER.clear()


def test_spans_are_exported(in_memory_telemetry):
    span_exporter, _ = in_memory_telemetry
    with telemetry.tracer().start_as_current_span("unit.test_span") as span:
        span.set_attribute("test.attr", "value")
    spans = span_exporter.get_finished_spans()
    names = [s.name for s in spans]
    assert "unit.test_span" in names


def test_current_trace_id_inside_and_outside_span(in_memory_telemetry):
    assert telemetry.current_trace_id() is None or len(telemetry.current_trace_id() or "") == 32
    with telemetry.tracer().start_as_current_span("unit.trace_probe"):
        trace_id = telemetry.current_trace_id()
        assert trace_id is not None
        assert len(trace_id) == 32


def test_business_metrics_recorded(in_memory_telemetry):
    _, metric_reader = in_memory_telemetry
    telemetry.booking_total.add(1, {"status": "success"})
    telemetry.tool_executions_total.add(1, {"tool": "book_appointment", "status": "success"})
    telemetry.tool_latency_ms.record(42.0, {"tool": "book_appointment"})

    metrics_by_name = {}
    for resource_metrics in metric_reader.get_metrics_data().resource_metrics:
        for scope_metrics in resource_metrics.scope_metrics:
            for metric in scope_metrics.metrics:
                metrics_by_name[metric.name] = metric

    assert "booking_total" in metrics_by_name
    assert "tool_executions_total" in metrics_by_name
    assert "tool_latency_ms" in metrics_by_name
    points = list(metrics_by_name["booking_total"].data.data_points)
    # Cumulative temporality: earlier suites may have recorded bookings too.
    assert any(p.attributes.get("status") == "success" and p.value >= 1 for p in points)


def test_streaming_stt_metrics_recorded(in_memory_telemetry):
    _, metric_reader = in_memory_telemetry
    telemetry.record_fmr(123.0)
    telemetry.record_stt_eot_to_final(45.0)
    telemetry.record_stt_interim_latency(10.0)
    telemetry.count_stt_stream_failure("session_failed")
    telemetry.count_stt_stream_drop(2)

    metrics_by_name = {}
    for resource_metrics in metric_reader.get_metrics_data().resource_metrics:
        for scope_metrics in resource_metrics.scope_metrics:
            for metric in scope_metrics.metrics:
                metrics_by_name[metric.name] = metric

    assert "fmr_ms" in metrics_by_name
    assert "stt_eot_to_final_ms" in metrics_by_name
    assert "stt_interim_latency_ms" in metrics_by_name
    assert "stt_stream_failure_total" in metrics_by_name
    assert "stt_stream_drop_total" in metrics_by_name


def test_log_correlation_injects_trace_id(in_memory_telemetry):
    from receptionist.logging import trace_context_processor

    with telemetry.tracer().start_as_current_span("unit.log_probe"):
        event_dict = trace_context_processor(None, "info", {"event": "hello"})  # type: ignore[arg-type]
        assert "trace_id" in event_dict
        assert len(event_dict["trace_id"]) == 32


@pytest.mark.asyncio
async def test_request_produces_spans(client, in_memory_telemetry):
    span_exporter, _ = in_memory_telemetry
    span_exporter.clear()
    response = await client.get("/health/live")
    assert response.status_code == 200
    names = [s.name for s in span_exporter.get_finished_spans()]
    assert any(name.startswith("GET") or "health" in name.lower() for name in names)


@pytest.mark.asyncio
async def test_webhook_tool_call_produces_tool_span(client, seeded, in_memory_telemetry):
    from receptionist.config import get_settings

    span_exporter, _ = in_memory_telemetry
    span_exporter.clear()
    secret = get_settings().vapi_webhook_secret.get_secret_value()
    response = await client.post(
        "/webhooks/vapi",
        headers={"Authorization": f"Bearer {secret}"},
        json={"message": {
            "type": "tool-calls",
            "call": {"id": "trace-probe-call", "phoneNumber": {"number": "+14055550100"}},
            "toolCallList": [{"id": "tc", "name": "get_business_hours", "arguments": {}}],
        }},
    )
    assert response.status_code == 200
    names = [s.name for s in span_exporter.get_finished_spans()]
    assert "webhook.resolve_tenant" in names
    assert "tool.get_business_hours" in names
