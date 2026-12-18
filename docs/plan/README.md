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
| Online models (V1.1) | 23–27 | Gemini answers beside the local model: v1.1 |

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
| 6 | Index the books | `knowledge_assistant index` fills Qdrant; a second run does only what changed | vector databases, HNSW, file fingerprints | 1.1, 1.2, 1.5 | done |
| 7 | Hybrid book search | `knowledge_assistant search books "..."` returns passages found by meaning and by exact words | BM25 and sparse search, hybrid search, reciprocal rank fusion | 1.4 | done |
| 8 | Wikipedia search | `knowledge_assistant zims` lists the ZIM files; `knowledge_assistant search wiki "..."` returns passages with links | ZIM files and Kiwix, full-text search, HTML to text | 2.1, 2.3; ADR 0006 | done |
| 9 | Keywords into English | a question in any language gives English keywords as JSON | structured output, prompt design (Ollama's mlx engine has no structured output: prompt for JSON and parse, see `llm.chat_json`) | 2.2 | done |
| 10 | Rerank both sources | `knowledge_assistant search "..."` returns the top 8 from books and Wikipedia together, within 15 s | bi-encoders and cross-encoders, why rerank | ADR 0005 | done |
| 11 | Answer with sources | `knowledge_assistant ask "..."` answers in the question's language with citations, or says "I don't know" | RAG prompting, grounding, prompt injection | 3.1–3.5; ADR 0007 | done |
| 12 | Evals: the lesson and the set | the evals lesson; 25 reference questions built by Claude, a sample checked by Ihor | evals for interviews (story 6.6) | 6.1, 6.6 | done |
| 13 | Eval runner and baseline | `knowledge_assistant eval` scores search and answers, writes a report, compares runs; the first baseline is saved | hit@k, faithfulness, LLM-as-a-judge, regression gates | 6.2–6.5 | done |
| 14 | Tracing | every `knowledge_assistant ask` leaves a trace in Langfuse; its memory measured, or Phoenix instead | observability for interviews (story 7.5), OpenTelemetry | 7.1, 7.2, 7.4; ADR 0011 | done |
| 15 | Model comparison | every shortlisted model on both Ollama engines; the smallest that passes the gate is chosen. Also measure prefill on long prompts: in step 2 a 2,799-token prompt took 39.45 s to the first token on the mlx engine (about 71 tokens/s), and a RAG prompt is 3,000 to 4,000 tokens | comparing models fairly | ADRs 0002, 0003 | done |
| 16 | Chat store | chats and answers saved in Postgres through numbered SQL migrations | relational modelling, migrations | 4.3; ADR 0010 | done |
| 17 | API | `knowledge_assistant serve` answers `POST /api/chat` and the chat endpoints; Stop cancels the model | HTTP APIs with FastAPI, cancellation | 4.1, 4.3, 4.4; ADR 0008 | done |
| 18 | Chat UI | the chat in the browser: ask, Stop, past chats, model picker | React, TypeScript, assistant-ui | 4.1, 4.3, 4.4; ADR 0009 | done |
| 19 | Sources and details in the chat | the source list and the details panel under each answer, with a link to its trace | showing provenance in a UI | 3.3, 4.2, 7.3 | done |
| 20 | Rating | thumbs up and down with a comment, the rating guide, scores in the trace, an export | user feedback as eval data | 5.1–5.3 | done |
| 21 | Setup and README | a clean clone runs from the README; `knowledge_assistant check` covers everything | reproducible setups | 8.1–8.4 | done |
| 22 | V1 release | the full eval run, the numbers for the CV, a retro, tag `v1.0` | reading results honestly | all | done |
| 23 | Model providers | every model call goes through a provider layer; Ollama is the first provider and the answers do not change; `config.toml` names the default provider and model | interfaces and adapters, the OpenAI-compatible protocol, local against hosted inference | epic 9 (new); ADR 0013 (new) | not started |
| 24 | Gemini | `knowledge_assistant ask` answers through Google AI Studio with the key from `secrets.toml` (not in Git); the keywords JSON works; the provider's models are listed from its API; the trace names the provider | hosted LLM APIs: keys and secrets, free tiers and quotas, rate limits and retries, what the provider may do with the data | epic 9; ADR 0013 | not started |
| 25 | Model picker with providers | the chat lists the local and the Gemini models; a provider without a key is greyed out with a hint saying which key goes in which file; an online model is marked: the found passages and the question go to the provider | showing availability and privacy in a UI | epic 9; ADR 0009 | not started |
| 26 | Provider comparison | the evals on Gemini against the local baseline: scores, time to the answer, free-tier limits met; the default answer, keywords and judge models chosen | comparing hosted and local models fairly | epic 6; ADRs 0003, 0013 | not started |
| 27 | V1.1 release | the README covers providers, keys and privacy; `knowledge_assistant check` covers the keys; the full eval run; tag `v1.1.0` | reading results honestly | all | not started |

Steps 23 to 27 are V1.1: an online model as a second choice beside the local one, with Google AI Studio (Gemini) as the
first provider because its free tier needs only a key. The local model stays, so the assistant still works without the
internet. Books, Wikipedia, embeddings, the reranker and every store stay local; only the question and the found passages
go to the online model. The code speaks the OpenAI-compatible protocol, so another provider (Groq, OpenRouter, Cloudflare
Workers AI) is a block in the config, not a new step.
