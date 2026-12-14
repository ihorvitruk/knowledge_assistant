"""Tracing: every run leaves a trace of its steps in Langfuse, over OpenTelemetry (ADR 0011, epic 7).

The rest of the code only does this:

    with tracing.span("rerank", input=question) as step:
        ...
        step.output(result)

When tracing is off (the default) `span` does nothing. When it is on, each `span` is an OpenTelemetry span, and
the spans of one run are joined into one trace by the OpenTelemetry context. The attributes are the names that
Langfuse reads (`langfuse.observation.input`, `langfuse.observation.model.name`, ...), so the same spans would
work with any other OpenTelemetry backend that ignores those names.

Tracing must never break the work. Every call into OpenTelemetry is guarded, the spans are sent from a background
thread, and an exporter that fails once is switched off for the rest of the run, so a server that is down costs
at most one short timeout.
"""

import contextvars
import json
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone

from knowledge_assistant.config import Settings

SERVICE_NAME = "knowledge_assistant"
TRACES_PATH = "/api/public/otel/v1/traces"
EXPORT_TIMEOUT_SECONDS = 3
FLUSH_TIMEOUT_MS = 5000

_provider = None  # the OpenTelemetry TracerProvider, or None while tracing is off
_tracer = None
_trace_attributes: contextvars.ContextVar[dict] = contextvars.ContextVar("ka_trace_attributes", default={})


def _json(value) -> str:
    """The text Langfuse shows for an input or an output: a string as it is, anything else as JSON."""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(value)


class Step:
    """The span that `with tracing.span(...)` gives. Every method is safe to call when tracing is off."""

    def __init__(self, span=None):
        self._span = span
        self._started = time.time()

    def _set(self, key: str, value) -> None:
        if self._span is None:
            return
        try:
            self._span.set_attribute(key, value)
        except Exception:
            pass

    @property
    def trace_id(self) -> str | None:
        """The id of the whole trace (32 hex digits, as Langfuse shows it); None while tracing is off."""
        if self._span is None:
            return None
        try:
            context = self._span.get_span_context()
            return format(context.trace_id, "032x") if context.is_valid else None
        except Exception:
            return None

    def output(self, value) -> None:
        self._set("langfuse.observation.output", _json(value))

    def metadata(self, **values) -> None:
        for key, value in values.items():
            if value is not None:
                self._set(f"langfuse.observation.metadata.{key}", _json(value))

    def usage(self, *, prompt_tokens: int | None, completion_tokens: int | None) -> None:
        if prompt_tokens is None and completion_tokens is None:
            return
        details = {"input": prompt_tokens or 0, "output": completion_tokens or 0}
        details["total"] = details["input"] + details["output"]
        self._set("langfuse.observation.usage_details", json.dumps(details))

    def first_token_after(self, seconds: float | None) -> None:
        """When the model began to write: this many seconds after the step started."""
        if seconds is None:
            return
        moment = datetime.fromtimestamp(self._started + seconds, tz=timezone.utc)
        self._set("langfuse.observation.completion_start_time", moment.isoformat())

    def fail(self, error: BaseException) -> None:
        if self._span is None:
            return
        try:
            from opentelemetry.trace import Status, StatusCode

            message = f"{type(error).__name__}: {error}"
            self._set("langfuse.observation.level", "ERROR")
            self._set("langfuse.observation.status_message", message)
            self._span.set_status(Status(StatusCode.ERROR, message))
        except Exception:
            pass


@contextmanager
def span(
    name: str,
    *,
    input=None,
    kind: str = "span",
    model: str | None = None,
    tags: list[str] | None = None,
    session: str | None = None,
    environment: str | None = None,
    trace_name: str | None = None,
) -> Iterator[Step]:
    """One step of a run. `kind="generation"` marks a call of a language model.

    `tags`, `session`, `environment` and `trace_name` describe the whole trace: give them on the first span and every
    span inside it carries them (Langfuse filters on them per span). An exception is recorded and goes on up.
    """
    tracer = _tracer
    if tracer is None:
        yield Step()
        return

    token = None
    scope = None
    step = Step()
    try:
        trace_level = {
            "langfuse.trace.tags": tags,
            "langfuse.session.id": session,
            "langfuse.environment": environment,
            "langfuse.trace.name": trace_name,
        }
        given = {key: value for key, value in trace_level.items() if value}
        if given:
            token = _trace_attributes.set(_trace_attributes.get() | given)
        scope = tracer.start_as_current_span(name, record_exception=False, set_status_on_exception=False)
        step = Step(scope.__enter__())
        for key, value in _trace_attributes.get().items():
            step._set(key, value)
        step._set("langfuse.observation.type", kind)
        if model:
            step._set("langfuse.observation.model.name", model)
        if input is not None:
            step._set("langfuse.observation.input", _json(input))
    except Exception:
        scope = None

    try:
        yield step
    except BaseException as error:
        step.fail(error)
        raise
    finally:
        if scope is not None:
            try:
                scope.__exit__(None, None, None)
            except Exception:
                pass
        if token is not None:
            _trace_attributes.reset(token)


def in_context(function: Callable) -> Callable:
    """`function`, set to run in the current trace: for a thread, which does not inherit the context by itself."""
    context = contextvars.copy_context()
    return lambda *args, **kwargs: context.run(function, *args, **kwargs)


def active() -> bool:
    return _tracer is not None


def start(*, processor=None) -> None:
    """Turn tracing on. `processor` is an OpenTelemetry span processor: tests pass one that keeps the spans in memory."""
    global _provider, _tracer
    stop()
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider

    _provider = TracerProvider(resource=Resource.create({"service.name": SERVICE_NAME}))
    if processor is not None:
        _provider.add_span_processor(processor)
    _tracer = _provider.get_tracer(SERVICE_NAME)


class _GuardedExporter:
    """Wraps the OTLP exporter: it never raises, says once that the server is not answering, then stops trying."""

    def __init__(self, exporter, url: str):
        self._exporter = exporter
        self._url = url
        self._broken = False

    def export(self, spans):
        from opentelemetry.sdk.trace.export import SpanExportResult

        if self._broken:
            return SpanExportResult.FAILURE
        try:
            result = self._exporter.export(spans)
            reason = "it did not accept them" if result == SpanExportResult.FAILURE else ""
        except Exception as error:
            result, reason = SpanExportResult.FAILURE, str(error)
        if reason:
            self._broken = True
            print(
                f"knowledge_assistant: tracing is on but {self._url} does not take the traces ({reason}); "
                "going on without tracing",
                file=sys.stderr,
            )
        return result

    def shutdown(self):
        try:
            self._exporter.shutdown()
        except Exception:
            pass

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True


def start_from_settings(settings: Settings) -> None:
    """Turn tracing on if `[tracing] enabled` is set; otherwise do nothing. Never raises."""
    config = settings.tracing
    if not config.enabled or active():
        return
    try:
        import base64
        import logging

        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        logging.getLogger("opentelemetry").setLevel(logging.CRITICAL)  # our guard says it once, in plain words
        login = base64.b64encode(f"{config.public_key}:{config.secret_key.get_secret_value()}".encode()).decode()
        url = config.url.rstrip("/")
        exporter = OTLPSpanExporter(
            endpoint=url + TRACES_PATH,
            headers={"Authorization": f"Basic {login}", "x-langfuse-ingestion-version": "4"},
            timeout=EXPORT_TIMEOUT_SECONDS,
        )
        start(processor=BatchSpanProcessor(_GuardedExporter(exporter, url)))
    except Exception as error:
        print(f"knowledge_assistant: tracing could not start ({error}); going on without it", file=sys.stderr)
        stop()


def flush() -> None:
    """Send what is waiting. A command calls this before it ends, so its trace is not lost."""
    if _provider is not None:
        try:
            _provider.force_flush(FLUSH_TIMEOUT_MS)
        except Exception:
            pass


def stop() -> None:
    global _provider, _tracer
    provider, _provider, _tracer = _provider, None, None
    if provider is not None:
        try:
            provider.shutdown()
        except Exception:
            pass
