# ADR 0008: API, no streaming in V1

Status: accepted, 2026-11-19

## Context

The chat needs the answer, its sources and its details (stories 4.1, 4.2), and a Stop button that ends
the work at once. Streaming the answer word by word was planned, but it adds a stream format to design
and keep in step with the chat library. V1 is about answer quality, so Ihor moved streaming to V1.1 as
an improvement.

## Options

| Option | For | Against |
| --- | --- | --- |
| A. FastAPI with Server-Sent Events | the answer appears as it is written; the steps show live | a stream format to design and keep in step with the chat library |
| B. FastAPI with WebSockets | two-way | two-way is not needed; more to handle |
| C. FastAPI, plain request and response | the simplest to build, test and explain | a wait with no text; the steps are shown only after the answer |

## Decision

C in V1, A in V1.1.

- FastAPI returns the whole answer as JSON: the text with its citation marks, the sources and the details.
- While it waits, the chat shows a working indicator and the seconds passed.
- Stop cancels the request; the server notices, cancels the call to Ollama and stops.
- Inside, the answer function still reads the model's output piece by piece and the steps report as
  they run, so streaming in V1.1 is a new endpoint over the same function, not a rewrite.
- The API listens only on the laptop (127.0.0.1) and has no login, as the brief has one user.

## Endpoints

| Method and path | What it does | Story |
| --- | --- | --- |
| `POST /api/chat` | ask a question; returns the answer | 4.1 |
| `GET /api/chats`, `GET /api/chats/{id}`, `DELETE /api/chats/{id}` | list, open, delete chats | 4.3 |
| `PUT /api/answers/{id}/rating` | set, change or remove a rating and its comment | 5.1 |
| `GET /api/models` | models installed in Ollama | 4.4 |
| `GET /api/health` | what is running and what is missing | 8.3 |

## Consequences

- The same answer function serves the chat and the eval runs; the evals call it directly, without HTTP.
- FastAPI writes the API description (OpenAPI) by itself, which the course can show.
- The chat library (ADR 0009) must work with a plain request, not only with a stream.
