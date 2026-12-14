"""Tests for tracing (plan step 14): spans go to an in-memory exporter, never to a real server."""

import json
import threading
import time

import pytest
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from knowledge_assistant import tracing
from knowledge_assistant.config import load_settings


@pytest.fixture
def exporter():
    memory = InMemorySpanExporter()
    tracing.start(processor=SimpleSpanProcessor(memory))
    yield memory
    tracing.stop()


def by_name(exporter) -> dict:
    return {s.name: s for s in exporter.get_finished_spans()}


def test_off_by_default():
    assert load_settings().tracing.enabled is False


def test_a_span_with_nothing_started_does_nothing():
    tracing.stop()
    with tracing.span("step", input="in") as step:
        step.output("out")  # no error, nothing recorded
    assert tracing.active() is False


def test_start_from_settings_is_a_no_op_when_off():
    tracing.start_from_settings(load_settings())
    assert tracing.active() is False


def test_a_span_keeps_input_output_and_the_parent(exporter):
    with tracing.span("ask", input="why?") as root:
        with tracing.span("search", input={"top": 8}) as child:
            child.output(["a", "b"])
        root.output("because")
    spans = by_name(exporter)
    assert spans["search"].parent.span_id == spans["ask"].context.span_id
    assert spans["search"].context.trace_id == spans["ask"].context.trace_id
    assert spans["ask"].attributes["langfuse.observation.input"] == "why?"
    assert spans["ask"].attributes["langfuse.observation.output"] == "because"
    assert json.loads(spans["search"].attributes["langfuse.observation.input"]) == {"top": 8}
    assert json.loads(spans["search"].attributes["langfuse.observation.output"]) == ["a", "b"]


def test_a_failed_step_is_marked_and_the_error_still_goes_up(exporter):
    with pytest.raises(ValueError, match="boom"):
        with tracing.span("ask"):
            with tracing.span("rerank"):
                raise ValueError("boom")
    spans = by_name(exporter)
    for name in ("rerank", "ask"):
        assert spans[name].attributes["langfuse.observation.level"] == "ERROR"
        assert "boom" in spans[name].attributes["langfuse.observation.status_message"]
        assert spans[name].status.status_code.name == "ERROR"


def test_a_generation_keeps_the_model_the_numbers_and_the_first_token(exporter):
    with tracing.span("llm", kind="generation", model="m1", input=[{"role": "user", "content": "hi"}]) as step:
        step.usage(prompt_tokens=100, completion_tokens=7)
        step.first_token_after(1.5)
        step.output("hello")
    span = by_name(exporter)["llm"]
    attrs = span.attributes
    assert attrs["langfuse.observation.type"] == "generation"
    assert attrs["langfuse.observation.model.name"] == "m1"
    assert json.loads(attrs["langfuse.observation.usage_details"]) == {"input": 100, "output": 7, "total": 107}
    started = span.start_time / 1e9
    assert attrs["langfuse.observation.completion_start_time"].startswith(time.strftime("%Y-", time.gmtime(started)))


def test_unknown_usage_is_left_out(exporter):
    with tracing.span("llm", kind="generation", model="m1") as step:
        step.usage(prompt_tokens=None, completion_tokens=None)
    assert "langfuse.observation.usage_details" not in by_name(exporter)["llm"].attributes


def test_trace_tags_and_session_are_on_every_span(exporter):
    with tracing.span("ask", tags=["eval"], session="run-1", environment="eval", trace_name="eval q01"):
        with tracing.span("search"):
            pass
    for span in exporter.get_finished_spans():
        assert list(span.attributes["langfuse.trace.tags"]) == ["eval"]
        assert span.attributes["langfuse.session.id"] == "run-1"
        assert span.attributes["langfuse.environment"] == "eval"
        assert span.attributes["langfuse.trace.name"] == "eval q01"


def test_a_thread_started_with_the_context_joins_the_trace(exporter):
    from concurrent.futures import ThreadPoolExecutor

    def work():
        with tracing.span("keywords") as step:
            step.output("x")

    with tracing.span("ask"):
        with ThreadPoolExecutor(1) as pool:
            pool.submit(tracing.in_context(work)).result()
    spans = by_name(exporter)
    assert spans["keywords"].parent.span_id == spans["ask"].context.span_id


def test_a_value_that_cannot_be_made_into_json_does_not_break_the_step(exporter):
    with tracing.span("odd", input=object()) as step:
        step.output({"x": {1, 2}})
    assert "langfuse.observation.input" in by_name(exporter)["odd"].attributes


def test_a_broken_exporter_never_breaks_the_code(free_port):
    class Broken(InMemorySpanExporter):
        def export(self, spans):
            raise RuntimeError("the tracing server is down")

    tracing.start(processor=SimpleSpanProcessor(Broken()))
    try:
        with tracing.span("ask") as step:
            step.output("answer")
        tracing.flush()
    finally:
        tracing.stop()


def test_tracing_to_a_server_that_is_down_costs_little_and_breaks_nothing(free_port, monkeypatch):
    monkeypatch.setenv("KA_TRACING__ENABLED", "true")
    monkeypatch.setenv("KA_TRACING__URL", f"http://127.0.0.1:{free_port}")
    settings = load_settings()
    tracing.start_from_settings(settings)
    try:
        assert tracing.active()
        started = time.perf_counter()
        with tracing.span("ask", input="q") as step:
            step.output("a")
        tracing.flush()
        assert time.perf_counter() - started < 10
    finally:
        tracing.stop()


def test_the_exporter_posts_to_the_otlp_path_with_the_keys(monkeypatch):
    seen: dict = {}
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"] = self.path
            seen["headers"] = dict(self.headers)
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("KA_TRACING__ENABLED", "true")
    monkeypatch.setenv("KA_TRACING__URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("KA_TRACING__PUBLIC_KEY", "pk-x")
    monkeypatch.setenv("KA_TRACING__SECRET_KEY", "sk-x")
    tracing.start_from_settings(load_settings())
    try:
        with tracing.span("ask"):
            pass
        tracing.flush()
    finally:
        tracing.stop()
        server.shutdown()
    assert seen["path"] == "/api/public/otel/v1/traces"
    import base64

    headers = {k.lower(): v for k, v in seen["headers"].items()}
    assert headers["authorization"] == "Basic " + base64.b64encode(b"pk-x:sk-x").decode()
    assert headers["x-langfuse-ingestion-version"] == "4"


def test_settings_reject_an_unknown_key(monkeypatch):
    monkeypatch.setenv("KA_TRACING__NOPE", "1")
    with pytest.raises(Exception):
        load_settings()


# --- the pipeline is traced (step 14) ------------------------------------------------------------------------------


def test_ask_leaves_one_trace_with_a_step_for_each_stage(
    exporter, capsys, monkeypatch, fake_ollama, fake_qdrant, fake_kiwix
):
    from test_cli import use_answering

    from knowledge_assistant.cli import main

    use_answering(monkeypatch, fake_ollama, fake_qdrant, fake_kiwix, answer="Boil the water [1].")
    capsys.readouterr()
    exporter.clear()  # the set-up made its own spans (the catalog asks the model)

    assert main(["ask", "How do I boil water?"]) == 0

    spans = by_name(exporter)
    assert {"ask", "search", "keywords", "keywords llm", "books", "wiki", "rerank", "prompt", "answer"} <= set(spans)
    assert len({s.context.trace_id for s in spans.values()}) == 1
    parent = {name: s.parent.span_id if s.parent else None for name, s in spans.items()}
    root = spans["ask"].context.span_id
    assert parent["ask"] is None
    assert parent["search"] == parent["prompt"] == parent["answer"] == root
    inside_search = spans["search"].context.span_id
    assert parent["keywords"] == parent["books"] == parent["wiki"] == parent["rerank"] == inside_search
    assert parent["keywords llm"] == spans["keywords"].context.span_id

    answer = spans["answer"].attributes
    assert answer["langfuse.observation.type"] == "generation"
    assert answer["langfuse.observation.model.name"] == "test-model"
    assert json.loads(answer["langfuse.observation.usage_details"]) == {"input": 900, "output": 12, "total": 912}
    assert answer["langfuse.observation.output"] == "Boil the water [1]."
    assert "<passage number=" in answer["langfuse.observation.input"]  # the full prompt is kept
    assert spans["ask"].attributes["langfuse.environment"] == "chat"
    assert spans["ask"].attributes["langfuse.observation.output"] == "Boil the water [1]."
    assert "river" in spans["keywords"].attributes["langfuse.observation.output"]


def test_a_model_that_is_down_marks_the_answer_step_as_failed(exporter, capsys, monkeypatch, free_port):
    from knowledge_assistant.cli import main

    monkeypatch.setenv("KA_OLLAMA__BASE_URL", f"http://127.0.0.1:{free_port}/v1")

    assert main(["ask", "--no-search", "Say hello."]) == 1

    answer = by_name(exporter)["answer"]
    assert answer.attributes["langfuse.observation.level"] == "ERROR"
    assert "cannot reach Ollama" in answer.attributes["langfuse.observation.status_message"]


def test_ask_gives_the_same_answer_when_the_tracing_server_is_down(capsys, monkeypatch, fake_ollama, free_port):
    from conftest import chat_chunk, usage_chunk

    from knowledge_assistant.cli import main

    server = fake_ollama(chunks=[chat_chunk("Hello"), usage_chunk(5, 1)])
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", server.base_url)
    monkeypatch.setenv("KA_TRACING__ENABLED", "true")
    monkeypatch.setenv("KA_TRACING__URL", f"http://127.0.0.1:{free_port}")
    try:
        assert main(["ask", "--no-search", "Say hello."]) == 0
        tracing.flush()
    finally:
        tracing.stop()
    assert capsys.readouterr().out == "Hello\n"


def test_an_eval_question_is_one_trace_tagged_eval_with_the_run_as_its_session(exporter, tmp_path):
    from test_eval_runner import PLANTED, QUESTION, pipeline

    from knowledge_assistant.evals.runner import run_answers

    run_answers([QUESTION, PLANTED], pipeline(), tmp_path, top=8, depth=20, trace_session="first")

    roots = [s for s in exporter.get_finished_spans() if s.parent is None]
    assert sorted(s.attributes["langfuse.trace.name"] for s in roots) == ["eval q01", "eval q02"]
    for root in roots:
        assert list(root.attributes["langfuse.trace.tags"]) == ["eval", "rag"]
        assert root.attributes["langfuse.environment"] == "eval"
        assert root.attributes["langfuse.session.id"] == "first"
    assert {s.name for s in exporter.get_finished_spans()} >= {"eval question", "prompt"}


def test_a_failed_eval_question_is_marked_failed_in_its_trace(exporter, tmp_path):
    from test_eval_runner import QUESTION, pipeline

    from knowledge_assistant.evals.runner import run_answers

    boom = QUESTION.__class__(**{**QUESTION.__dict__, "id": "q09", "question": "boom"})
    run_answers([boom], pipeline(), tmp_path, top=8, depth=20)

    (root,) = [s for s in exporter.get_finished_spans() if s.parent is None]
    assert root.attributes["langfuse.observation.level"] == "ERROR"
    assert "neither source could be searched" in root.attributes["langfuse.observation.status_message"]


def test_a_server_that_is_down_is_named_once_in_plain_words(free_port, monkeypatch, capsys):
    monkeypatch.setenv("KA_TRACING__ENABLED", "true")
    monkeypatch.setenv("KA_TRACING__URL", f"http://127.0.0.1:{free_port}")
    tracing.start_from_settings(load_settings())
    try:
        for _ in range(2):
            with tracing.span("ask"):
                pass
            tracing.flush()
    finally:
        tracing.stop()
    err = capsys.readouterr().err
    assert err.count("does not take the traces") == 1 and "going on without tracing" in err


def test_a_step_knows_its_trace_id_as_langfuse_writes_it(exporter):
    with tracing.span("ask") as root:
        with tracing.span("search") as child:
            inside = (root.trace_id, child.trace_id)

    spans = by_name(exporter)
    assert inside[0] == inside[1] == format(spans["ask"].context.trace_id, "032x")
    assert len(inside[0]) == 32


def test_a_step_has_no_trace_id_while_tracing_is_off():
    tracing.stop()
    with tracing.span("ask") as step:
        assert step.trace_id is None
