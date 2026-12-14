# Lesson 14: Tracing

Plan step 14. Stories 7.1 (trace every answer), 7.2 (speed and tokens across answers), 7.4 (keep traces on the laptop). ADR 0011.

By the end of this lesson every `knowledge_assistant ask` and every eval question can leave a **trace** in a Langfuse that runs on this laptop:
one tree of steps (keywords, books, Wikipedia, rerank, prompt, the model's answer) with the input, output and time of each, and for the model calls the
full prompt, the tokens and the time to the first token. Tracing is off by default, and it never breaks `ask` or the evals when the server is down.

All numbers were measured on this laptop on 2026-12-14: Langfuse 4.98.0 in Colima (8 GiB, 4 CPUs), `qwen3.8:27b` in Ollama.

## Theory in short

**The problem.** After step 13 we know *how good* the answers are (the evals), but not *where the time goes* or *what exactly the model saw*. An answer
takes 70 to 140 s; a number like "85 s" does not say whether the search, the keywords or the model is slow. A trace answers that for one run.

**Trace, span.** A *span* is one step: a name, a start and an end, an input, an output, and attributes. Spans nest (a step inside a step), and the spans of one
run, joined by a shared id, are a *trace*. A tracing tool stores traces and draws them as a tree with a timeline.

**OpenTelemetry (OTel).** The standard way to make spans and send them. Our code makes OTel spans with one small helper, `tracing.span(...)`; the exporter sends
them over HTTP (OTLP) to any backend that understands OTel. We chose Langfuse (ADR 0011) because it understands LLM calls: it shows the prompt, the tokens and
the time to the first token as such. If Langfuse had not fit the memory budget, only the address would change (to Phoenix).

**Three rules we followed.**
1. *Optional and off by default.* No `[tracing] enabled`, no spans, no OpenTelemetry import: `ask` starts as fast as before.
2. *Never break the work.* A call into OTel is guarded; spans are sent from a background thread; an exporter that fails once is switched off for the run
   and says so once. A tracing server that is down costs at most one short timeout.
3. *Nothing leaves the laptop.* Langfuse runs in six containers, only its web app is published, on `127.0.0.1`, and its own telemetry is switched off.

**What the first look showed.** In the real trace of one question, the keyword step (a small LLM call, 17 s) is most of the 23 s search, and the model needs 45 s
before its first word. Neither was visible in the printed totals.

## Theory in detail

### What a trace is made of

Take the question "How do I make river water safe to drink?". The trace has this shape (9 observations, as Langfuse counts them):

```
ask                          101 s   (the whole command, after the models loaded)
├─ search                     23 s
│  ├─ keywords                17 s   (runs in a thread, at the same time as books)
│  │  └─ keywords llm         17 s   GENERATION  qwen3.8:27b  256 tokens in, 16 out
│  ├─ books                   0.4 s
│  ├─ wiki                     4 s   (starts when the keywords are ready)
│  └─ rerank                  1.9 s
├─ prompt                     0 s    (builds the two messages)
└─ answer                     70 s   GENERATION  qwen3.8:27b  3,068 in, 412 out, first token after 45 s
```

The tree is the call tree of the code (ADR 0007: each stage is a function). A span in a thread is the only tricky part: a thread does not inherit the
current trace by itself, so the keywords step is started with `tracing.in_context(...)`, which hands the thread a copy of the context.

### Observation types

Langfuse draws a plain step as a `SPAN` and a model call as a `GENERATION`. A generation has extra fields: the model name, the tokens (`usage_details`) and
the moment the model started to write (`completion_start_time`), from which Langfuse shows the *time to first token*. We set them from the numbers `stream_chat`
already measured, so tracing adds no new measurement.

### Trace-level attributes

Some attributes describe the whole trace: its name, its tags, its session, its environment. Langfuse v4 filters on them per span, so our helper puts them on
**every** span of the trace. We use them to tell the sources apart (story 7.2): `ask` runs are environment `chat` with tags `ask` and `rag` or `no_search`;
an eval question is environment `eval`, tags `eval` and `rag`, and the **session** is the run's name, so one run's questions are grouped.

### Why the failure rules matter

A telemetry library must not be a new way to fail. Three things can go wrong, and each is handled:
- *The server is down.* The OTLP exporter retries for its timeout (3 s). Our guard turns its failure (or an exception) into one line on stderr and then skips
  every later export of the run. A run with a dead server took 0.2 s longer than one without tracing.
- *A value cannot be written as JSON* (a set, an object): `default=str` turns it into text instead of raising.
- *A bug in the tracing code.* Every attribute setter and every `__enter__`/`__exit__` is inside `try/except`; the body of a `with tracing.span(...)` is never
  touched, and an exception in it is recorded on the span (level `ERROR`, with the message) and goes on up unchanged.

### Choosing Langfuse (ADR 0011) with a measurement

The ADR asked for one measurement: does the Langfuse stack fit next to an 18 GB model? Six containers (web, worker, ClickHouse, Postgres, Redis, MinIO) take
**2.21 GiB right after start and 2.16 GiB after a traced `ask`**: web 0.96 to 1.3, ClickHouse 0.4 to 0.7, worker 0.43, Postgres 0.07, MinIO 0.07, Redis 0.01.
That is about a third of the Docker VM's 8 GiB and about 5% of the 48 GB, so Langfuse stays and Phoenix is not needed. The Langfuse docs say 16 GiB; that is for
production traffic, not for one user.

## What the code does

- `src/knowledge_assistant/tracing.py`: `span(name, input=, kind=, model=, tags=, session=, environment=, trace_name=)` gives a `Step` with `output`, `usage`,
  `first_token_after`, `metadata`; `in_context`; `start_from_settings`, `flush`, `stop`; the guarded exporter. With tracing off, `span` yields an empty `Step`.
- `config.py`: `[tracing]` with `enabled` (false), `url`, `public_key`, `secret_key` (`KA_TRACING__ENABLED=true` over `config.toml` over the defaults).
- `llm.py`: `stream_chat` and `chat_json` are generations (`answer`, `keywords llm`).
- `search/combined.py`: `search` with `keywords`, `books`, `wiki`, `rerank` inside; `answer/prompt.py`: `prompt`.
- `cli.py`: `ask` is the root span (environment `chat`); `read_settings` starts tracing, `run` flushes before the program ends.
- `evals/runner.py`: an eval question is the root span (environment `eval`, the run name as session); a failed question is an `ERROR` span.
- `docker-compose.yml`: six Langfuse services under the profile `tracing`, versions pinned (the MinIO image by digest), the project, keys and user created at the first start.

## Measured on this laptop

| What | Value |
| --- | --- |
| Langfuse memory | 2.21 GiB after start, 2.16 GiB after a traced `ask` |
| Observations of one `ask` | 9 (2 generations and 7 other steps) |
| Time added by tracing to a one-word answer | 0.87 and 0.89 s without, 1.09 and 1.03 s with (the flush at the end) |
| Server down | 1 line on stderr, answer unchanged, +0.2 s |
| After `docker compose stop` and `start` of the stack | the same 9 observations are still there |
| Eval question | 9 observations, environment `eval`, session = run name |

The real `ask`: search 23.0 s (keywords 17.0, Wikipedia 4.1, rerank 1.9, books 0.4), then 3,068 tokens in the prompt, 45.3 s to the first token, 412 tokens at 16.4 tokens/s,
70.4 s for the answer.

## What this does not do

- No scores yet: ratings and eval grades as Langfuse scores are step 20; the trace has no link from the chat (step 19).
- The `search`, `eval` and `ask` commands are traced; `index`, `embed` and the others are not.
- A trace is one process: there is no trace across the future API and the CLI.
- The P50/P95 view (story 7.2) is in Langfuse's dashboards once there are enough traces; with one run there is nothing to read. Step 15 will use it.
- Langfuse's own `TELEMETRY_ENABLED=false` and the closed ports are our settings; we did not audit the images.

## Check

The tests of this step (no network, no Langfuse):

```bash
uv run pytest -q tests/test_tracing.py tests/test_compose.py
```

Start Langfuse (the first start pulls the images and takes a few minutes):

```bash
docker compose --profile tracing up -d
```

Ask a question with tracing on:

```bash
KA_TRACING__ENABLED=true uv run knowledge_assistant ask "How do I make river water safe to drink?"
```

Open `http://localhost:3000` (login `local@localhost.localdomain`, password `knowledge-assistant`), project "Knowledge Assistant", then Tracing, and open the newest trace.
Look at the tree and at the `answer` step: the prompt, the tokens, the time to the first token.

Try the same with the server stopped; the answer must be the same, with one line about tracing on stderr:

```bash
docker compose --profile tracing stop
KA_TRACING__ENABLED=true uv run knowledge_assistant ask --no-search "Say hi."
```

To turn tracing on for good, put `[tracing]` with `enabled = true` in `config.toml` (see `config.example.toml`).

## Interview angle

**What is the difference between logs, metrics and traces?**

Logs are events, metrics are numbers over time, a trace is the path of one request through its steps, with time. For an LLM pipeline the trace is the one that says
where the time and the tokens went and what the model was given.

**Why OpenTelemetry and not the Langfuse SDK?**

OTel is the standard, so the same spans go to Langfuse, Phoenix or Jaeger by changing an address; it is also what other libraries emit. The cost is that we write
the attribute names ourselves (`langfuse.observation.*`); the SDK would do that for us.

**How do you make tracing safe in production code?**

Optional and off by default; every call guarded; export from a background thread with a short timeout; a circuit breaker after the first failure; tests that run
with a dead server and with a broken exporter and check that the answer is the same.

**Why does a thread need extra work to join a trace?**

The current span lives in a context variable, and a new thread starts with an empty context. Copy the context when you start the thread.

**What did the trace show that the totals did not?**

That the keyword step is most of the search time (17 of 23 s) and that the model needs 45 s to the first token on a 3,000-token prompt: the prefill, the thing step 15 compares.

**How did you decide between Langfuse and Phoenix?**

The ADR chose Langfuse and one measurement: the memory of its six containers next to the model. It was 2.2 GiB, so the choice stood.
