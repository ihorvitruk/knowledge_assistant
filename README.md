# Knowledge Assistant

A fully local assistant that answers questions from my books and offline Wikipedia, with sources.
It is a learning project: every part is built from scratch and explained in a lesson, one lesson per step.

**Status:** implementation, steps 0 to 10 of 23 are done. The search of the books and of Wikipedia works, ranked together by a reranker; the
answer with sources (step 11) comes next. The full README with setup steps is written in plan step 21.

## Where to read

- `docs/handoff.md`: where the project stands, how to set up a machine, what earlier steps found. Start here.
- `docs/plan/README.md`: the 23 steps and their status.
- `docs/lessons/`: one lesson for each step, in English (`NN-name.md`) and Ukrainian (`NN-name.uk.md`).
- `docs/architecture/adr/`: the decisions (runtime, models, index, reranker, Kiwix, pipeline, API, UI, store, tracing).
- `docs/product/`: the stories and the product description.
- `CLAUDE.md`: the rules for working on the project with Claude.

## Try it

Needs uv, a Docker runtime with compose, Ollama with `qwen3.8:27b`, and your own books and ZIM files in `library/` (not in Git).
Details are in `docs/handoff.md`.

```bash
uv sync
docker compose up -d
uv run knowledge_assistant check
uv run knowledge_assistant index
uv run knowledge_assistant search "how do I make water safe to drink?"
uv run pytest -q
```
