# Implementation plan

Approved 2026-11-19. The live working copy, with the milestone diagram, is the plan doc:
https://claude.ai/artifact/DxTkzY2uvtZfKagb9d2xE6

## How every step runs

Each step is one lesson in three parts, and its material is saved for the course as it happens.

1. **Theory.** What the tool or technique is, what it is for and what it replaces, a diagram of how it
   works, and links to official sources. Saved to `docs/lessons/NN-<name>.md`.
2. **Code.** A small piece that really runs, written test-first where it makes sense, with small commits.
3. **Check.** What must work and how Ihor sees it for himself: a command to run and what it should print.

From step 11 on, when the assistant answers, the evals run after every step and their report is kept.
A step that makes the scores worse than the baseline is fixed before it is done (story 6.5).
Measurements a step was meant to take go back into the ADR that asked for them.

Steps run on Sonnet; eval design and code review run on Opus.

## Milestones

| Phase | Steps | Gate at the end |
| --- | --- | --- |
| Answer path | 0–11 | First answer: evals can start |
| Measure | 12–15 | Baseline: model chosen |
| Product | 16–21 | Chat works: a clean clone runs |
| Release | 22 | v1.0 |

## Steps

| # | Step | What runs at the end | Theory | Stories, ADRs | Status |
| --- | --- | --- | --- | --- | --- |
| 0 | Project skeleton | `uv run knowledge_assistant --version`; settings load from `config.toml` | uv and Python packaging, typed config | 8.2; ADR 0012 | done |
| 1 | Services in Docker | `docker compose up -d` starts Qdrant, Kiwix, Postgres; `knowledge_assistant check` sees them | containers, volumes, ports; Docker on a Mac and the GPU | 8.3, 8.4; ADR 0001 | done |
| 2 | First LLM call | `knowledge_assistant ask --no-search` answers from the model; time to first token, tokens and memory printed | how inference works: tokens, prefill and decode, quantization, the context cache | ADRs 0002, 0003 | done |
| 3 | Read the books | `knowledge_assistant books --dry-run` lists each book with its text size, and the skipped files with reasons | PDF, EPUB, DOCX and TXT inside; text layers | 1.1, 1.5 | done |
| 4 | Split into passages | passages of about 400 tokens with title, author, page or chapter | chunking strategies and their trade-offs | 1.3; ADR 0004 | done |
| 5 | Embeddings | bge-m3 on the GPU turns a passage into a meaning vector and a word-weight vector; speed and memory printed | embeddings, dense and sparse vectors, similarity | ADR 0004 | done |
| 5.1 | Book catalog | every book gets a title and author for citations: a catalog you may write, and a local model that reads the first pages, checked by code, cached | data you extract vs declare, verifying LLM output, caching | 5 | done |
| 6 | Index the books | `knowledge_assistant index` fills Qdrant; a second run does only what changed | vector databases, HNSW, file fingerprints | 1.1, 1.2, 1.5 | not started |
| 7 | Hybrid book search | `knowledge_assistant search books "..."` returns passages found by meaning and by exact words | BM25 and sparse search, hybrid search, reciprocal rank fusion | 1.4 | not started |
| 8 | Wikipedia search | `knowledge_assistant zims` lists the ZIM files; `knowledge_assistant search wiki "..."` returns passages with links | ZIM files and Kiwix, full-text search, HTML to text | 2.1, 2.3; ADR 0006 | not started |
| 9 | Keywords into English | a question in any language gives English keywords as JSON | structured output, prompt design (Ollama's mlx engine has no structured output: prompt for JSON and parse, see `llm.chat_json`) | 2.2 | not started |
| 10 | Rerank both sources | `knowledge_assistant search "..."` returns the top 8 from books and Wikipedia together, within 15 s | bi-encoders and cross-encoders, why rerank | ADR 0005 | not started |
| 11 | Answer with sources | `knowledge_assistant ask "..."` answers in the question's language with citations, or says "I don't know" | RAG prompting, grounding, prompt injection | 3.1–3.5; ADR 0007 | not started |
| 12 | Evals: the lesson and the set | the evals lesson; 25 reference questions built by Claude, a sample checked by Ihor | evals for interviews (story 6.6) | 6.1, 6.6 | not started |
| 13 | Eval runner and baseline | `knowledge_assistant eval` scores search and answers, writes a report, compares runs; the first baseline is saved | hit@k, faithfulness, LLM-as-a-judge, regression gates | 6.2–6.5 | not started |
| 14 | Tracing | every `knowledge_assistant ask` leaves a trace in Langfuse; its memory measured, or Phoenix instead | observability for interviews (story 7.5), OpenTelemetry | 7.1, 7.2, 7.4; ADR 0011 | not started |
| 15 | Model comparison | every shortlisted model on both Ollama engines; the smallest that passes the gate is chosen. Also measure prefill on long prompts: in step 2 a 2,799-token prompt took 39.45 s to the first token on the mlx engine (about 71 tokens/s), and a RAG prompt is 3,000 to 4,000 tokens | comparing models fairly | ADRs 0002, 0003 | not started |
| 16 | Chat store | chats and answers saved in Postgres through numbered SQL migrations | relational modelling, migrations | 4.3; ADR 0010 | not started |
| 17 | API | `knowledge_assistant serve` answers `POST /api/chat` and the chat endpoints; Stop cancels the model | HTTP APIs with FastAPI, cancellation | 4.1, 4.3, 4.4; ADR 0008 | not started |
| 18 | Chat UI | the chat in the browser: ask, Stop, past chats, model picker | React, TypeScript, assistant-ui | 4.1, 4.3, 4.4; ADR 0009 | not started |
| 19 | Sources and details in the chat | the source list and the details panel under each answer, with a link to its trace | showing provenance in a UI | 3.3, 4.2, 7.3 | not started |
| 20 | Rating | thumbs up and down with a comment, the rating guide, scores in the trace, an export | user feedback as eval data | 5.1–5.3 | not started |
| 21 | Setup and README | a clean clone runs from the README; `knowledge_assistant check` covers everything | reproducible setups | 8.1–8.4 | not started |
| 22 | V1 release | the full eval run, the numbers for the CV, a retro, tag `v1.0` | reading results honestly | all | not started |
