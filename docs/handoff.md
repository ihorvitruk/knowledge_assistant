# Handoff: where the project stands and how to continue

For a new session: read this file after `CLAUDE.md`. It holds what a session needs that is not in the code, the
lessons or the ADRs: the state, the way of working, how to set up a machine, and what earlier steps found that later
steps must use. Keep it current: at the end of every step, update the status and the findings (see "At the end of a step").

Last updated: 2026-11-24, after step 9 (commit `b88f252`).

## Where we are

- Steps 0 to 9 and 5.1 are done and committed. **The next step is 10: "Rerank both sources"** (plan table in
  `docs/plan/README.md`; ADR 0005). The answer path is steps 0 to 11; after step 11 the assistant answers and the evals start.
- 413 tests pass (`uv run pytest -q`, from the project root).
- What works now, as commands (`uv run knowledge_assistant <command>`): `config`, `check`, `catalog [--fill]`, `books --dry-run`,
  `passages`, `embed`, `index`, `search books "..."`, `zims`, `keywords "..."`, `search wiki "..."`, `ask --no-search "..."`.
  There is no `search "..."` over both sources and no answer with sources yet: that is steps 10 and 11.
- Lessons for each step are in `docs/lessons/` (`NN-name.md` in English, `NN-name.uk.md` in Ukrainian). The latest are the best
  description of how the code works: 06 (index), 07 (hybrid book search), 08 (Wikipedia search), 09 (keywords).
- The plan, the product, the architecture and the brief are also Claude Docs (links in `CLAUDE.md`). Every step's status is `done` in
  both the repository plan and the Claude Docs plan up to step 9.

## How to work with Ihor on this project

- **Language.** The chat is in Ukrainian. Everything in the repository is English, except the `.uk.md` lessons (full translations) and eval
  questions. No non-English text in any other file; check with
  `grep -rlP "[\x{0400}-\x{04FF}]" . | grep -v "^./.git/\|\.venv\|\.uk\.md\|^./library/"` (it must print nothing). Where the product's input and
  output may be in different languages, the text says "any language" and never names one.
- **A step** is one lesson and one commit: explain the design briefly, write the tests first, write the code, run it on the **real**
  data (books, ZIM files, the model), write the lesson, then tell Ihor what was built and what was measured, honestly, with the limits.
  He reviews, and tells you when to commit. Never commit or push on your own initiative. One step is one commit with everything
  together: code, tests, both lesson files, the plan status in both places.
- **Lesson format.** `Theory in short` (what and why, the concepts, what we learned, mistakes to avoid), then `Theory in detail`, then
  what the code does, what was measured, what it does not do, `Check` (each command in its own bash block), `Interview angle`
  (questions with answers). The `.uk.md` file has the same sections and the same number of code blocks.
- **Numbers in a lesson are measured, not recalled.** Verify every claim against the data before writing it, and fix claims that later steps make
  stale. When a measured result is bad, say so in the lesson and in the summary to Ihor.
- **Style he asked for.** One question at a time; small steps; explain before building. He does not want to review generated data by hand: make processes
  automatic and verified by code (the book titles are the example). When he says "go", continue to the next step.
- **Models.** Implementation steps run on Sonnet, eval design and code review on Opus (`CLAUDE.md`). Warn him if the session runs on another model.
- **Commit message.** English, a short title `Step N: ...`, a body of a few lines, and the line
  `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` (use the model the session runs on).
- **Plan status at commit.** Change `not started` to `done` on the row of the step in `docs/plan/README.md`, and in the Claude Docs plan
  (artifact `DxTkzY2uvtZfKagb9d2xE6`, the steps table). To edit the doc: read the row with the docs tools (a `search` for the row's text, then a `view` of the row),
  and `replace` the status paragraph with `"as":"text"` and the `ifHash` and `ifRev` from the read. The edit is written into the doc at once.
- **Claude Docs are a working copy.** The repository is the record; the docs are for Ihor's review and comments.

## Setting up a machine

Not in Git (copy or download): `library/books/` (21 PDFs, 1.1 GB), `library/zim/` (13 ZIM files, 60.7 GB), `library/catalog.toml` (hand-written titles and authors
of those 21 books), `models/bge-m3/` (the embedding model), `config.toml` (optional). The Qdrant index is rebuilt by `index` (about 5 minutes).
`library/catalog.auto.json` is a cache that rebuilds itself.

1. Install uv, a Docker runtime with compose (on the first laptop: Colima, started with `colima start --cpu 4 --memory 8`, not Docker Desktop), and Ollama.
   Ollama runs natively, not in Docker (the Docker VM has no GPU). Python is 3.14 (`.python-version`, uv installs it).
2. `uv sync`. Then `ollama pull qwen3.8:27b` (the answer model, ADR 0003; it is 18 GB, runs on the `mlx` engine).
3. Put the books and the ZIM files in `library/books/` and `library/zim/`, and the catalog in `library/catalog.toml` (or skip it: `catalog --fill` finds titles
   with the model, less exactly).
4. Download the embedding model files into `models/bge-m3/` (`tokenizer.json` in lesson 4, the rest with the checksum check in lesson 5).
5. `docker compose up -d`, then `uv run knowledge_assistant check` (three `ok` lines).
6. `uv run knowledge_assistant index` (the first run embeds 10,917 passages), then `uv run knowledge_assistant search books "boil water"`.
7. `uv run pytest -q` needs none of this: the tests use fakes (see below).

The memory budget in the architecture document assumes 48 GB of unified memory. A machine with less may need a smaller model or a lower context.
Do not invent facts about the new machine: ask Ihor.

## How the code is laid out

`src/knowledge_assistant/`: `config.py` (typed settings; env `KA_SECTION__NAME` over `config.toml` over defaults), `cli.py` (argparse, one function per command), `llm.py` (Ollama
through the OpenAI client; `stream_chat`, `chat_json`), `checks.py` (the three service checks), `books/` (readers for PDF, EPUB, DOCX, TXT; the catalog and the
automatic titles), `passages/` (sentence splitter, token counter, chunker), `embeddings/` (our own XLM-RoBERTa bge-m3 on the GPU: dense and sparse vectors), `index/` (Qdrant client over plain HTTP,
the sync of the index by a key per book), `search/` (hybrid search of the books), `wiki/` (Kiwix client, articles into passages, Wikipedia search), `keywords.py` (question into English keywords).
Each package has a `report.py` with the lines its command prints. Settings sections: `library`, `ollama`, `services`, `passages`, `models`, `index`, `search`, `wiki`.

Data flow today: books are read, cut into passages, embedded (dense 1,024 numbers + sparse word weights) and stored in Qdrant (collection `books`, one point per passage, payload with
the citation details). A question is embedded and searched by meaning and by words in one Qdrant query, fused by rank (RRF). For Wikipedia: the question is turned
into English keywords by the model, Kiwix's full-text search of each ZIM gives the top 3 articles, they are cut into passages, embedded at question time and ranked by meaning.

Tests: `tests/conftest.py` has fakes that the tests use instead of real services (`fake_ollama`, `fake_qdrant` with the query API, `fake_kiwix`); `tests/builders.py` builds small books and a tiny random bge-m3 so no model is
downloaded. Run `uv run pytest` from the project root (not from `tests/`).

## What earlier steps found, that later steps must use

1. **Ollama's `mlx` engine has no structured output** (`501`). Ask for JSON in the prompt and validate in code (`llm.chat_json`, `keywords.py`). Applies to every LLM step.
2. **Prefill is slow:** about 71 tokens/s on `mlx`; a RAG prompt of 3,000 to 4,000 tokens waits 40 to 55 s for the first word (lesson 2). The comparison with another engine and model is step 15. Put the unchanging
   instructions first in the prompt (prompt cache).
3. **Step 10 needs:** (a) a cap on the passages of one Wikipedia article or on the total embedded: one question once embedded 732 passages in 18.8 s (long Stack Exchange pages), over the whole 15 s limit;
   (b) removal of **duplicate articles** across ZIM files (Wikipedia and MDWiki return the same text); (c) the reranker must handle the **noise** that the word search adds for questions in other
   languages (lesson 7: a form and a passage on Pluto at the top of the fused list); (d) overlapping passages of one section fill several places of the results; (e) books and Wikipedia are scored on different scales (RRF rank score
   and cosine), so only the reranker puts them in one list. The starting values are in ADR 0005 (30 + 30 candidates, top 8) and `[search]`, `[wiki]` settings.
4. **RRF in Qdrant counts ranks from 0** (the paper from 1); `rrf_k` = 60. The fused score is a rank score, not a relevance.
5. **Kiwix:** only 5 of 13 ZIM files have a full-text index and are searched (`zims` lists them); its search is keyword-based and behaves as if all words must be present, so
   the keywords step asks for 2 to 4. The model sometimes prefers a Latin species name to the common term (the snake-bite question); the evals should count this.
6. **Index keys:** every passage stores the key of its book (file hash, title, author, cutting settings, embedding model). Changing any of them re-indexes that book on the next `index` run. The collection refuses vectors of another size.
   Qdrant's data is in a Docker volume: `docker compose down -v` destroys the index and the chats; never run it.
7. **Citations:** the page in a citation is the PDF page, not the printed one; chapter files get the chapter in the title. Titles and authors come from `catalog.toml`, then the file's metadata, then the model's answer checked against the first pages,
   then the file name (lesson 5a).
8. **Evals (steps 12 and 13):** eval questions may be in any language. The set needs questions in several languages, exact names and numbers, and questions with no answer in the library. Measure hit@k of the search, the keywords, and later the answers.
9. **Startup cost:** commands that load PyTorch take about 6.5 s to start; the API of step 17 should keep the model loaded. `--version` and the commands without a model do not import PyTorch (a test guards it).
10. The warning `Redirects are currently not supported in MacOs` from PyTorch is harmless.

## Open items and ideas (not decided, not scheduled)

- `knowledge_assistant check` verifies Qdrant, Kiwix and Postgres only; it does not check Ollama, the model files or the index. It could.
- `docs/library/reading-list.md` still says "proposed by Claude, not yet chosen by Ihor"; the ZIM files in it are downloaded.
- Lessons 3 and 4 keep some "not fixed yet" notes as history (titles in citations were fixed in lesson 5a).
- The full README with setup steps is plan step 21; the current `README.md` is short.

## At the end of a step

1. Update "Where we are" and "What earlier steps found" in this file.
2. Mark the step `done` in `docs/plan/README.md` and in the Claude Docs plan.
3. Both lesson files, tests green, no non-English text in the English files.
4. Wait for Ihor to say to commit; one commit. Push only when he asks.
