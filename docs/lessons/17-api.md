# Lesson 17: API

Plan step 17. Stories 4.1 (ask and get the answer), 4.3 (keep past chats) and 4.4 (pick the model). ADR 0008.

By the end of this lesson `knowledge_assistant serve` starts a small HTTP server on `127.0.0.1:8000`. `POST /api/chat` answers a question with the whole answer, its sources and its details as JSON and saves it in the chat store of step 16.
`GET /api/chats`, `GET /api/chats/{id}` and `DELETE /api/chats/{id}` read and delete chats, `GET /api/models` lists the models installed in Ollama, `GET /api/health` says what runs. When the client hangs up (the Stop button of step 18),
the server stops the model. There is no UI yet: this step builds the layer under it and checks it with `curl`.

All numbers were measured on this laptop on 2026-12-15 (`ornith:35b`, the real library, Postgres 18.7).

## Theory in short

**The problem.** The answer takes 60 to 120 seconds. During that time the browser must show that work goes on, and a Stop button must really stop the work: a model that goes on writing for a minute after Stop keeps the GPU busy, and the next
question waits behind it. Also the models (bge-m3, the reranker) take seconds to load, so a server must load them once, not per question.

**HTTP API.** A program that other programs call over HTTP. We use **FastAPI**: the routes are Python functions, the JSON in and out is described by pydantic classes (the same library as our settings), and FastAPI writes the OpenAPI description by itself
(open `/docs` while the server runs). Uvicorn is the server that runs it.

**Decision (ADR 0008, confirmed with Ihor).** V1 returns the whole answer as one JSON, not a stream of words. Streaming (Server-Sent Events) is V1.1, as a new endpoint over the same functions. Inside, the model is still read piece by piece, which gives the time to the first token.

**Cancellation.** The client hangs up; the server sees the disconnect; the server cancels the work; the work closes the connection to Ollama; Ollama stops generating. Every link must work or the model keeps going. The surprise of this step is the last link:
**closing an HTTP client from another thread does not wake the thread that waits for the model** (measured, below). So the model call in the API is `async`, and cancelling an asyncio task does close the connection.

**What we decided.** One question at a time (the model and the GPU are shared; a second one gets `429` at once, after a short grace). A question that is stopped or fails saves nothing (Ihor's choice): the chat has no question without an answer. The shared steps
of the answer (`prepare`, `finish` in `answer/ask.py`) serve both `ask` and the API. The API listens on the laptop only: a setting that is not `127.0.0.1`, `localhost` or `::1` is an error at start, because there is no login.

## Theory in detail

### Sync, async and why Stop needs async

A synchronous function that waits for a socket holds its thread until data arrives. Nothing can interrupt it from outside except the socket itself closing in a way the operating system reports to that read. We tried the obvious thing: a timer thread
calls `client.close()` on the OpenAI client while the main thread waits. On this Mac the waiting thread did **not** wake up; it ended with the client's own 60 s timeout, in both cases we tried (the headers had come, and the headers had not come). The server
on the other side did see the connection close, but the reader did not.

An asyncio task does not hold a thread. It waits at an `await`, and `task.cancel()` raises `CancelledError` at that `await`; the `async with` of the client then closes the connection. That works in the middle of the 4 to 50 s wait for the first token as
well as while words arrive. So `llm.astream_chat` is the cancellable twin of `stream_chat`. Both read the chunks with one small class (`_Reader`), so the numbers (time to first token, thinking characters, usage) are counted in one place; the tests check that the two give
the same `Generation` for the same chunks.

The search (embedding, Kiwix, reranker) is synchronous PyTorch and network code. The API runs it with `asyncio.to_thread`, so the event loop stays free to see a disconnect. A running thread cannot be cancelled: after a Stop during the search the task ends at once, but the
search thread finishes its few seconds on its own and its result is dropped. Only the model call is stopped in the middle.

### How the server notices that the client left

The request handler starts the work as a task and waits for it in short steps (0.25 s). Between the steps it asks `request.is_disconnected()`, which looks for the `http.disconnect` message of the ASGI protocol (the way a server tells an app that the client is gone).
When it is there, the task is cancelled and the handler returns without a body (status 499, which nobody reads). The test does this without a network: it calls the app through ASGI with its own `receive` function that answers `http.disconnect` after half a second.
(A first version of the test never ended; its `receive` waited instead of answering. A real server returns the message at once, and Starlette's `is_disconnected` cancels any wait, so the fake must answer at once too.)

### One question at a time, and the grace

While a question is answered, a second `POST /api/chat` would run a second model call on the same GPU, and both would be slower. So there is a `busy` flag and the second request gets `429`. A real run found a race: after Stop, the next question arrived
before the server had noticed the disconnect and got `429`. So a request that finds the flag set waits up to 2 s (`BUSY_GRACE_SECONDS`) for it to clear. A test covers the race and another the plain `429`.

### Nothing is saved for a stopped or failed question

The question and the answer are saved together after the answer is complete (`_save`), as `ask --save` does. A stopped question, an Ollama that is down (`502`, with the message of step 2: "Is it running? ... ollama serve"), a search that failed
(`502`) or a model that is not installed (`502`, "ollama pull ...") leave the chat store as it was. The UI knows the question it sent and can show it again. If saving itself fails after the answer is made, the answer is lost and the reply is `503` with the reason; this is rare
(the store is opened and migrated at start) and is the price of the simple rule.

### The endpoints

| Method and path | What it does | Story |
| --- | --- | --- |
| `POST /api/chat` | body `question`, optional `chat_id`, `model`, `thinking`, `top`; returns `chat_id`, `title`, the saved `question` and `answer` messages | 4.1 |
| `GET /api/chats` | the chats, the one used last first | 4.3 |
| `GET /api/chats/{id}` | the chat with every message; an answer carries `model`, `keywords`, `cited`, `sources`, `details` | 4.3, 4.2 |
| `DELETE /api/chats/{id}` | delete; `204`, or `404` | 4.3 |
| `GET /api/models` | `default` (the config's) and the names installed in Ollama | 4.4 |
| `GET /api/health` | Qdrant, Kiwix, Postgres and Ollama (and the answer model) with a hint for each failure | 8.3 |

`PUT /api/answers/{id}/rating` of ADR 0008 is step 20. A bad body is `422` (a blank question, an unknown thinking level, `top` below 1) and nothing is asked. A chat id that does not exist is `404` **before** the search starts, so a typo does not cost 60 seconds.
The model picker of story 4.4 is the `model` field: the answer is written by that model and recorded with it. The keywords for Wikipedia still come from the model the server was started with, so a pick does not make Ollama load two models.

### Tracing and the loaded server

`serve` starts tracing like the other commands (`[tracing] enabled`). Each question is one trace, `ask`, in environment `chat`, with the search steps and the `answer` generation inside it, as for `ask`. `asyncio.to_thread` copies the context, so the spans of the search thread join the trace
(a test checks it). The server loads the embedding model and the reranker once (2.7 to 4.1 s) and asks Ollama to load the answer model (9.6 s the first time, 0.0 s when it is already there), so the first question does not pay for it. Ollama unloads an idle model after 5 minutes by default.

## What the code does

- `api/app.py`: `create_app(settings, search, store)` builds the routes. It gets the search function and the store from outside, so tests give fakes. `_answer` is the task (search in a thread, then `astream_chat`), `_until_the_client_leaves` the wait and the cancel, `_save` the one place that writes.
- `api/schemas.py`: the request and the replies as pydantic classes, built from the store's dataclasses.
- `api/server.py`: `serve` checks the port is free (if not, it says how to find what holds it), opens the store, loads the models once, warms the answer model and runs uvicorn.
- `answer/ask.py`: `prepare(question, found)` numbers the passages and builds the messages; `finish(model, found, prompt, generation)` checks the citation marks and builds the details. `ask` in `cli.py` now uses them too, so the command line and the API cannot drift apart.
- `llm.py`: `astream_chat`, `list_models`, and `_Reader` shared by both streams.
- `config.py`: `[api] host, port` (`KA_API__PORT=8001` to change). `knowledge_assistant serve --port N` overrides it.

## Measured on this laptop

A real question, `POST /api/chat` with "How do I make water safe to drink in the wild?": **62.9 s** for the request. The search 5.2 s (keywords 0.5, books 0.3, Wikipedia 3.2, rerank 1.4), the model 57.7 s (3,170 prompt tokens, 3.9 s to the first token,
2,268 tokens written, about 7,600 characters of thinking), the sum 62.9 s: the API adds nothing measurable. The answer cited passages 1, 3, 6, 7, 8 and was saved as a chat.

The other routes: chat list 10 ms, one chat 10 ms, models 26 ms, health 29 ms, `/docs` 1 ms.

Stop, with `curl --max-time 25` hanging up in the middle of the answer: no chat was saved, and the next question (`thinking none`, 2 passages) was answered in **8.9 s**, so Ollama was free again at once. Before the grace was added, the same
next question came back `429` in 0.05 s.

The first measurement of the cancellation that failed: closing the client from a timer thread left the waiting thread blocked for 60.5 s and 60.0 s (its timeout), while the fake server saw the connection close after 0.5 s and 3.1 s.

Tests: 629 before, **673** now (44 new: 31 in `test_api.py`, 5 in `test_llm.py`, 8 in `test_config.py`, counting each parameter of a parametrized test); the suite takes 27 s with Postgres running.

## What this does not do

- **No streaming.** The chat shows a working indicator and the seconds passed (step 18); the words appear all at once. V1.1 adds a stream over the same functions.
- **Stop does not interrupt the search.** It ends the request at once and stops the model, but the search thread (about 5 s) runs to its end.
- **No queue.** A second question during an answer is refused with `429`, not kept waiting.
- **Messages are not given to the model.** As in step 16, each question stands alone, also with `chat_id`.
- **No login, no HTTPS.** The server listens on the laptop only, by a check in the settings.
- **No ratings route**, no link to the trace, and the UI is step 18.
- **The keywords model is the one the server started with**, whatever `model` a request names.
- **Not measured:** a trace of an API question in a running Langfuse (a test checks the spans; the real server was run with tracing off).

## Check

The tests of this step (the chat tests need `docker compose up -d`):

```bash
uv run pytest -q tests/test_api.py tests/test_llm.py tests/test_config.py
```

The whole suite:

```bash
uv run pytest -q
```

Start the server (Ollama, Qdrant, Kiwix and Postgres must run; it prints three lines and then `listening on ...`):

```bash
uv run knowledge_assistant serve
```

In another terminal: the models and the health, then open `http://127.0.0.1:8000/docs` in a browser.

```bash
curl -s localhost:8000/api/models
curl -s localhost:8000/api/health | python3 -m json.tool
```

Ask a question (about a minute):

```bash
curl -s -X POST localhost:8000/api/chat -H 'content-type: application/json' -d '{"question":"How do I make river water safe to drink?"}' | python3 -m json.tool | head -40
```

The chats:

```bash
curl -s localhost:8000/api/chats
curl -s localhost:8000/api/chats/1 | python3 -m json.tool | head -40
```

Stop: hang up after 20 seconds, see that no chat was added, and that the next question is answered without waiting for the first:

```bash
curl -s --max-time 20 -X POST localhost:8000/api/chat -H 'content-type: application/json' -d '{"question":"Explain in detail how to treat a deep cut in the field."}'
curl -s localhost:8000/api/chats
curl -s -X POST localhost:8000/api/chat -H 'content-type: application/json' -d '{"question":"What is the boiling point of water?","thinking":"none","top":2}' | python3 -m json.tool | head -8
```

Delete a chat:

```bash
curl -s -X DELETE localhost:8000/api/chats/2 -w "%{http_code}\n"
```

## Interview angle

**How does Stop reach the model?**

The browser aborts the request, the server sees the ASGI `http.disconnect`, cancels the asyncio task, and the task's `async with` closes the connection to Ollama, which stops generating. Each link was tested: the disconnect with a fake ASGI client, the closed connection with a fake Ollama that records the hang-up.
A thread blocked in a synchronous read cannot be woken by closing its client from another thread (we measured 60 s), which is why the model call is async.

**Why is the answer one JSON and not a stream?**

A decision in ADR 0008 to keep V1 about answer quality: a stream needs a format and a chat library that fits it. The costs are a wait with no text and steps shown only at the end. The answer function still reads the model piece by piece, so SSE later is a new route, not a rewrite.

**How do you keep a sync pipeline from blocking an async server?**

`asyncio.to_thread` for the sync parts (search, store), so the event loop can still serve a disconnect, a health check or a chat list. The price is that a thread cannot be cancelled, so a Stop during the search lets that thread finish.

**Why one question at a time?**

The GPU and the model memory are shared; two parallel answers are slower for both and risk running out of memory. Refusing the second with `429` is honest and simple. A short grace avoids a false `429` when a new question follows a Stop at once.

**How do you test cancellation without a browser?**

Call the ASGI app directly with a hand-made `receive` that returns `http.disconnect`, and point the app at a fake Ollama that holds the request and records when the client hangs up. The test fails if the connection is not closed within 5 s.

**Why bind to 127.0.0.1 and refuse other hosts?**

The API has no login, and it can read private books and delete chats. The brief has one user on one laptop, so the safest default is a setting that cannot be made wrong by mistake; the validator rejects `0.0.0.0`.
