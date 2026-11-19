# ADR 0001: Where our code and the models run

Status: accepted, 2026-11-19

## Context

Docker on a Mac cannot use the Apple GPU. The brief already keeps Ollama outside Docker for this reason.
But the answer model is not the only neural network: the embedding model (bge-m3) and the reranker
(bge-reranker-v2-m3) also run on every question, and the embedding model runs over every passage when
the books are indexed. Inside Docker they would run on the CPU, which is likely to cost seconds per
question against the 15 s search limit and much longer indexing; the real numbers are measured in the
first steps.

## Options

| Option | What runs where | For | Against |
| --- | --- | --- | --- |
| A. Everything in Docker except Ollama | our code and both small models in containers, on the CPU | one `docker compose up` for all our code | embeddings and reranking on the CPU; risks the 15 s limit and slow indexing |
| B. Embeddings in Ollama, reranker in Docker | Ollama serves bge-m3; the reranker stays on the CPU | the embedding model gets the GPU | the reranker, the heavier per-question step, stays slow; two ways of running models |
| C. Our code native, services in Docker | agent-api and the indexer run natively with the small models on the GPU; Docker holds Qdrant, Kiwix, Postgres and Langfuse | every model on the GPU; our code is easy to debug and to change step by step | one more command to start; Python is set up on the Mac |
| D. A separate native model service | a small native service serves embeddings and reranking; our code stays in Docker | our code stays in containers | one more service to build and run, for little gain |

## Decision

C. Our own code runs natively, so every model can use the GPU and each learning step is run and
debugged directly. Docker Compose runs only the ready-made services, which we do not change.

## Consequences

- Starting the stack takes a few commands: Ollama, `docker compose up` for the services, and our API;
  the README (Epic 8) lists them.
- Python and its packages are managed with one tool on the Mac (chosen in ADR 0012), so a clean clone
  still works.
- The services in Docker reach nothing outside the laptop; our API talks to them on local ports.
- If a later version moves to a server, our code can be put in a container then; nothing in it depends
  on running natively.
