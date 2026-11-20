# ADR 0012: Config, layout and how the stack starts

Status: accepted, 2026-11-19

## Context

Epic 8 asks for a README and a few commands, one config file with an example committed and the real
one not, and a setup check. ADR 0001 runs our Python code natively and the services in Docker. On the
laptop today: uv 0.12, Node.js 26, Docker 29, Ollama 0.40.

## Decision

| Area | Choice | Why |
| --- | --- | --- |
| Python and packages | uv, with a lock file | one tool for Python itself, packages and running commands; a clean clone gets the same versions |
| UI packages | npm, with a lock file | ships with Node.js; nothing extra to install |
| Config | `config.toml` read into typed settings (pydantic-settings); `config.example.toml` committed, `config.toml` ignored by Git | one readable file; a wrong value fails at start with a clear message |
| Services | one `docker-compose.yml` with every image pinned to a version | the same stack on every start |
| Our commands | one command-line tool, `knowledge_assistant`, with subcommands | the README lists a handful of commands, all in one place |

## Commands

| Command | What it does | Story |
| --- | --- | --- |
| `docker compose up -d` | starts Qdrant, Kiwix, Postgres and Langfuse | 8.1 |
| `uv run knowledge_assistant check` | checks Ollama, the models, Kiwix, the index and the services | 8.3 |
| `uv run knowledge_assistant index` | indexes new and changed books | 1.1, 1.2 |
| `uv run knowledge_assistant books`, `uv run knowledge_assistant zims` | lists what is in the library | 1.5, 2.1 |
| `uv run knowledge_assistant serve` | starts the API, which also serves the chat | 4.1 |
| `uv run knowledge_assistant eval` | runs the evals and writes a report | 6.4 |

Ollama runs as its own app; the README says to start it and pull the model.

## Repository layout

| Path | What lives there |
| --- | --- |
| `src/knowledge_assistant/` | our Python package: pipeline, API, indexer, `knowledge_assistant` |
| `ui/` | the React chat |
| `evals/` | the reference set and eval reports |
| `migrations/` | numbered SQL files for the chat store |
| `docs/` | product, architecture, library list, lessons |
| `library/` | books and ZIM files, not in Git |

## Consequences

- The first implementation step sets up uv, the package and an empty `knowledge_assistant` that prints its version.
- Every setting the code needs has a default in `config.example.toml`, so the defaults work (story 8.2).
