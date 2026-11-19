"""Export metadata-only spans; customer narratives never enter trace attributes."""

import os

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

_ready = False


def configure() -> None:
    global _ready
    if _ready:
        return
    provider = TracerProvider(resource=Resource.create({"service.name": "dispute-agent-evals"}))
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if endpoint:
        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, timeout=3))
        )
    trace.set_tracer_provider(provider)
    _ready = True


def tracer():
    configure()
    return trace.get_tracer("dispute_evals")
