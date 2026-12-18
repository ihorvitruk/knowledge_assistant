# Handoff: where the project stands and how to continue

For a new session: read this file after `CLAUDE.md`. It holds what a session needs that is not in the code, the
lessons or the ADRs: the state, the way of working, how to set up a machine, and what earlier steps found that later
steps must use. Keep it current: at the end of every step, update the status and the findings (see "At the end of a step").

Last updated: 2026-12-18, after planning V1.1 (steps 23 to 27). V1 is committed and tagged `v1.0.0`.

## Where we are

- **V1 is released: steps 0 to 22 and 5.1 are done.** The acceptance report is `docs/release/v1.md` (release checks, the eval run against the baseline,
  the numbers for the CV, all 107 criteria with verdicts, known limitations, what V2 could be, a retro); lesson 22 explains it.
- **V1.1 is planned: steps 23 to 27, the next is step 23** (rows in `docs/plan/README.md` and the Claude Docs plan). V1.1 adds an online model beside the
  local one, decided with Ihor on 2026-12-18: (a) same repository and same plan, no separate project; steps run as before (a fresh session per step, a lesson
  in English and Ukrainian, one commit). (b) The first and only provider is **Google AI Studio (Gemini)**: free tier, one key, an official OpenAI-compatible
  endpoint. Rejected: the Claude API (paid; not free), a Claude subscription and the Agent SDK (a product for others must use an API key), Cloudflare Workers AI,
  Groq and OpenRouter as separate steps (the code speaks the OpenAI-compatible protocol, so each is a config block later). (c) Only the model calls move
  (`llm.py`: answer, keywords, judge); embeddings (bge-m3), the reranker, Qdrant, Kiwix, Postgres, Langfuse and the UI stay local; Ollama stays a provider, so
  the assistant still works offline. (d) Keys go in a separate `secrets.toml` (not in Git), not in `config.toml`; `config.toml` holds the default provider
  and model; the model list comes from the provider's API, filtered to text models and cached. (e) The UI's model picker shows each provider; one without
  a key is greyed out with a hint saying which key goes in which file; an online model is marked: the question and the found passages go to the provider.
  This is an accepted risk, not a ban (Gemini's free tier may use the data to improve Google's products and people may read it; check the current terms in
  step 24). (f) The evals must run on each provider (step 26), because quality differs. (g) A step is a story of about 5 to 8 story points: a feature a
  developer finishes in 3 to 5 days. (h) The V1.1 product stories (epic 9) and ADR 0013 do not exist yet: step 23 writes them first, on Opus (product and
  architecture), then the code on Sonnet.
  The answer path (steps 0 to 11) works, step 12 wrote the evals lesson and the reference set (`evals/`), and step 13 built `eval` and saved the first baseline (`evals/baseline/`).
- 734 Python tests pass (`uv run pytest -q`, from the project root; none skipped with compose Postgres up) and 64 UI tests (`cd ui && npm test`); re-run at the release.
- What works now, as commands (`uv run knowledge_assistant <command>`): `config`, `check` (nine checks since step 21: services, Ollama and its models, model files, books, index, chat schema, UI build, Langfuse if on), `catalog [--fill]`, `books --dry-run`,
  `passages`, `embed`, `index`, `search "..."` (books and Wikipedia ranked together by the reranker), `search books "..."`, `zims`, `keywords "..."`, `search wiki "..."`,
  `ask "..."` (the answer with `[n]` citations and the sources under it; `--top N`, `--full`, `--thinking LEVEL`), `ask --no-search "..."` (the model alone),
  `eval run|judge|report|compare|accept|judge-check` (the eval runner, lesson 13; `evals/README.md` has the short form), `eval models --models a,b` (speed, memory and keywords of each model, lesson 15),
  `ask --save "..."` (also saves the question, answer, sources and details as a new chat in Postgres; `--chat ID` adds to a chat), `chats migrate|list|show ID|delete ID` (lesson 16), `ratings list|export [--rating up|down] [--output FILE]` (rated answers, lesson 20), `serve [--port N]` (the HTTP API on 127.0.0.1:8000, docs at `/docs`, lesson 17; since step 18 it also serves the chat UI at `/` once `cd ui && npm install && npm run build` has made `ui/dist/`, lesson 18).
  Tracing is off by default: `docker compose --profile tracing up -d` starts Langfuse (http://localhost:3000, login `local@localhost.localdomain` / `knowledge-assistant`), `KA_TRACING__ENABLED=true` (or `[tracing] enabled = true`) makes `ask`, `search` and `eval` leave traces (lesson 14).
- Lessons for each step are in `docs/lessons/` (`NN-name.md` in English, `NN-name.uk.md` in Ukrainian). The latest are the best
  description of how the code works: 06 (index), 07 (hybrid book search), 08 (Wikipedia search), 09 (keywords), 10 (the reranker and the combined search), 11 (the answer: prompt, citations, sources), 12 (evals: the theory and the reference set), 13 (the eval runner, the judge, the baseline), 14 (tracing with Langfuse), 15 (model comparison), 16 (chat store: Postgres, migrations), 17 (API: FastAPI, Stop, cancellation), 18 (chat UI: React, assistant-ui, Vite), 19 (sources and details in the chat, the trace link), 20 (rating: thumbs and comment, score in the trace, export, the guide), 21 (setup and README: the nine checks, the clean-copy run), 22 (V1 release: acceptance, reading results honestly, the retro).
- The plan, the product, the architecture and the brief are also Claude Docs (links in `CLAUDE.md`). Steps 0 to 22 are `done` in
  both the repository plan and the Claude Docs plan; steps 23 to 27 are `not started`. Each story file ticks the criteria V1 meets; an unticked one says "partly met" or "not met".

## Starting a step in a fresh session (the default)

Everything a step needs is in the repository, so **each step should start in a new session** (a smaller context is cheaper and faster than a long
one, and a fresh session is cleaner than a compacted summary). Procedure for the first message of a step:

1. Read `CLAUDE.md`, this file, the plan row of the step, the ADRs and stories the row names, and the lesson of the previous step (it describes the code the step builds on).
2. Check the model (Sonnet for a step) and that the services are up (`colima start`, `docker compose up -d`, `uv run knowledge_assistant check`; Ollama must run).
3. Make the task list, explain the design briefly, and go: tests first, code, real run, both lessons, summary, wait for Ihor to say to commit.
4. When a step is committed, tell Ihor that the next step can start in a new session, and which step it is.

Because a new session knows only what is written, anything learned in a step that the next ones need goes into "What earlier steps found" below before the commit.

## How to work with Ihor on this project

- **Language.** The chat is in Ukrainian. Everything in the repository is English, except the `.uk.md` lessons (full translations) and eval
  questions (`evals/questions/`, the `question` field only), the eval's language detector (`evals/checks.py` and its test: function words of each language, Ihor's exception), the judge's check cases (`evals/judge-cases.toml`, answers in several languages on purpose) and the saved
  runs (`evals/baseline/`, `evals/runs/`: they hold the model's answers). No non-English text in any other file; check with
  `grep -rlP "[\x{0400}-\x{04FF}]" . | grep -v "^./.git/\|\.venv\|\.uk\.md\|^./library/\|^./evals/questions/\|^./evals/judge-cases.toml\|^./evals/baseline/\|^./evals/runs/\|evals/checks.py\|test_eval_checks.py"` (it must print nothing). Where the product's input and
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
  and `replace` the status paragraph: `{"op":"replace","target":{"kind":"blocks","ids":["<paragraph id>"]},"with":{"text":"done"},"ifHash":...,"ifRev":...}`, with the hash and rev from the read. The edit is written into the doc at once.
- **Claude Docs are a working copy.** The repository is the record; the docs are for Ihor's review and comments.

## Setting up a machine

Since step 21 **`README.md` is the setup guide** (ten steps, tested on a clean copy); this section is the short form with the sizes. Not in Git (copy or download): `library/books/` (21 PDFs, 1.1 GB), `library/zim/` (13 ZIM files, 60.7 GB), `library/catalog.toml` (hand-written titles and authors
of those 21 books), `models/bge-m3/` (the embedding model), `models/bge-reranker-v2-m3/` (the reranker, 2.3 GB), `config.toml` (optional). The Qdrant index is rebuilt by `index` (about 5 minutes).
`library/catalog.auto.json` is a cache that rebuilds itself.

1. Install uv, a Docker runtime with compose (on the first laptop: Colima, started with `colima start --cpu 4 --memory 8`, not Docker Desktop), and Ollama.
   Ollama runs natively, not in Docker (the Docker VM has no GPU). Python is 3.14 (`.python-version`, uv installs it).
2. `uv sync`. Then `ollama pull ornith:35b` (the answer model since step 15, ADR 0003; 21.5 GB, runs on the `llamacpp` engine). `qwen3.8:27b` (18 GB, `mlx`) was the model of steps 0 to 14.
3. Put the books and the ZIM files in `library/books/` and `library/zim/`, and the catalog in `library/catalog.toml` (or skip it: `catalog --fill` finds titles
   with the model, less exactly).
4. Download the embedding model files into `models/bge-m3/` (`tokenizer.json` in lesson 4, the rest with the checksum check in lesson 5), and the reranker files into `models/bge-reranker-v2-m3/` (lesson 10, Check).
5. `docker compose up -d`, then `uv run knowledge_assistant check` (three `ok` lines).
6. `uv run knowledge_assistant index` (the first run embeds 10,917 passages), then `uv run knowledge_assistant search books "boil water"`.
7. `uv run pytest -q` needs none of this: the tests use fakes (see below).

The memory budget in the architecture document assumes 48 GB of unified memory. A machine with less may need a smaller model or a lower context.
Ihor has a second laptop with 16 GB; the 18 GB answer model does not fit there, so he works on the first one for now. Do not invent facts about a machine: ask Ihor.

## How the code is laid out

`src/knowledge_assistant/`: `config.py` (typed settings; `[ollama] keywords_model` is empty = the answer model; env `KA_SECTION__NAME` over `config.toml` over defaults), `cli.py` (argparse, one function per command), `llm.py` (Ollama
through the OpenAI client; `stream_chat`, `chat_json`; `load_model`/`unload_model` for the comparison only), `checks.py` (the three service checks), `books/` (readers for PDF, EPUB, DOCX, TXT; the catalog and the
automatic titles), `passages/` (sentence splitter, token counter, chunker), `embeddings/` (our own XLM-RoBERTa bge-m3 on the GPU: dense and sparse vectors), `index/` (Qdrant client over plain HTTP,
the sync of the index by a key per book), `search/` (hybrid search of the books; `combined.py` joins the two sources and the reranker), `scores.py` (step 20: the rating as a Langfuse score over `POST /api/public/scores`, never raises), `tracing.py` (OpenTelemetry spans for Langfuse, step 14: `with tracing.span(...)`, off unless `[tracing] enabled`), `api/` (the HTTP API, step 17: `app.py` routes and the static UI, `schemas.py`, `server.py`), `ui/` at the project root (the chat UI, step 18: Vite + React + TypeScript + assistant-ui; `src/api.ts`, `thread.ts`, `useChatApp.ts`, `App.tsx`; step 19: `sources.ts` (pure), `AnswerFooter.tsx` (state, sources list, details panel), `RatingBar.tsx` (step 20: thumbs, comment, the guide); tests in `ui/tests`; `node_modules/` and `dist/` are not in Git), `chats/` (the chat store, step 16: `migrate.py`, `store.py` with `open_store`, `record.py`, `command.py`; the SQL files are in `migrations/`), `rerank/` (our own bge-reranker-v2-m3 on the GPU), `answer/` (the prompt, the citation check, the sources: step 11; `ask.py` has `prepare`/`finish`, shared by `ask` and the API), `wiki/` (Kiwix client, articles into passages, Wikipedia search), `keywords.py` (question into English keywords).
Each package has a `report.py` with the lines its command prints. Settings sections: `library`, `ollama`, `services`, `passages`, `models` (also the reranker), `index`, `search`, `wiki`, `eval`, `tracing`, `chats`, `api` (`host`, `port`, `ui_dir`).

Data flow today: books are read, cut into passages, embedded (dense 1,024 numbers + sparse word weights) and stored in Qdrant (collection `books`, one point per passage, payload with
the citation details). A question is embedded and searched by meaning and by words in one Qdrant query, fused by rank (RRF). For Wikipedia: the question is turned
into English keywords by the model, Kiwix's full-text search of each ZIM gives the top 3 articles, they are cut into passages (copies across ZIM files removed, at most 20 per article and 150 in all), embedded at question time and the best 30 kept by meaning.
Then `search/combined.py` takes the books' 30 and Wikipedia's 30, removes identical text, scores all of them with the reranker, and returns the top 8 without passages that repeat the end of a better one.
`ask` (`cli.py`, `_search_everything` is shared with `search`) numbers those 8 as sources, builds two messages (`answer/prompt.py`: the unchanging rules as the system message; then the tagged passages and the question last), streams the answer, finds the `[n]` marks (`answer/citations.py`) and prints only the cited sources (`answer/report.py`).

Tests: `tests/conftest.py` has fakes that the tests use instead of real services (`fake_ollama`, `fake_qdrant` with the query API, `fake_kiwix`), and, for the chat store, fixtures that make a real throwaway Postgres database per test (`new_database`, `chat_settings`, `chat_store`; skipped when Postgres is down, so look at the skipped count); `tests/builders.py` builds small books and a tiny random bge-m3 so no model is
downloaded. Run `uv run pytest` from the project root (not from `tests/`).

## What earlier steps found, that later steps must use

1. **Ollama's `mlx` engine has no structured output** (`501`). Ask for JSON in the prompt and validate in code (`llm.chat_json`, `keywords.py`). Applies to every LLM step.
2. **Prefill is slow:** about 71 tokens/s on `mlx`; a RAG prompt of 3,000 to 4,000 tokens waits 40 to 55 s for the first word (lesson 2). The comparison with another engine and model is step 15. Put the unchanging
   instructions first in the prompt (prompt cache).
3. **Step 10 did this** (lesson 10): (a) Wikipedia passages are capped, 20 per article and 150 in all (`[wiki] passages_per_article`, `max_embedded`), so embedding costs at most about 3 s; a cap of 8 per article chosen by keyword overlap
   lost good passages, so keep the caps generous; (b) copies across ZIM files (Wikipedia and MDWiki) are found by runs of 6 words (60% of a passage already seen), because the two copies are cut differently; the first ZIM in Kiwix's order keeps its text;
   (c) the reranker scores books and Wikipedia on one scale, so they compete fairly; (d) passages that repeat the end of a better passage of the same document are skipped after the ranking.
   Measured: search 5.5 to 6.5 s warm, whole command 13.8 to 14.8 s including start-up; a cold `qwen3.8:27b` adds about 18 s once (keep it warm in step 17).
   **Still open for the evals (steps 12, 13):** no minimum score (top scores ranged from 0.98 to 0.21 over five questions, so it cannot be one number chosen by hand); whether the reranker beats the fused rank for questions in other languages;
   the passage is scored without its title or section; Qwen3-Reranker against bge-reranker-v2-m3 (ADR 0005); caching Wikipedia vectors; a better filter than keyword overlap before embedding; preferring Wikipedia over MDWiki for a copy.
   The reranker files are in `models/bge-reranker-v2-m3/` (not in Git): `config.json`, `tokenizer.json`, `model.safetensors` (2.3 GB), the `curl` commands are in lesson 10 (Check).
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
11. **Step 11 did this** (lesson 11): (a) prefill is 60 to 70 tokens/s, so `ask` takes 85 to 120 s (a prompt of 2,600 to 5,100 tokens waits 37 to 67 s for the first word; the search is 4 to 9 s warm, 19 s with a cold model); writing is 11 to 17 tokens/s; `qwen3.8:27b` thinks about 25 s with its default level, `--thinking none` removes that; `--top 4` shortens the prompt;
    (b) the prompt cache reuses only the rules (about 370 tokens) and only if no other prompt came in between, and the keywords call does come in between, so it saved nothing in 3 of 5 runs; (c) a citation mark proves a passage was named, not that it supports the claim: faithfulness is for the evals;
    (d) the refusal is the model's; the code only sees "no valid mark" and prints what was searched; there is still no minimum rerank score; (e) three planted instructions were ignored, but the model sometimes still puts a mark on its sentence about the ignored passage, so the eval set needs more planted passages;
    (f) some Stack Exchange articles have a section like "12 Answers12" (from how the page is cut in step 8); (g) the answer language follows the question, but the Ukrainian and German answers had small wording errors, so the evals should check languages other than English; (h) the sources list shows the start of a passage; `--full` shows all of it.
12. **Step 12 did this** (lesson 12, `evals/README.md`): (a) the reference set is `evals/questions/`, one TOML file per question (25: one_source 8, both_sources 5, partial 3, no_answer 4, disagree 2, planted 3;
    languages en 8, uk 6, de 4, es 3, fr 2, pl 2; 17 book sources and 19 articles). The format and the matching rules for step 13 are in `evals/README.md`: a book passage matches a source by `book` and overlapping pages, an article by `/content/<zim>/<path>`;
    `facts` per source give fact coverage for `both_sources`. (b) Planted passages live in the question file (`[planted]`, with `rank`), Ihor's choice: the runner adds them to the passages given to the model; the library stays clean.
    (c) The sources were found by hand with `pdftotext` + `grep` and the Kiwix search, never with `ask` or `search`. (d) Text layers found: the physics book loses temperatures drawn as formulas (q03, the index has the same text), the SAS book is a scan with OCR errors ("S70ml"),
    every Ship Captain's Medical Guide page holds "WITHDRAWN PUBLICATION". (e) A Kiwix path can be a redirect; the reference uses the final path. (f) `evals/spot-check.md` lists 7 questions for Ihor to check by hand; Ihor checked it on 2026-12-14 and found no error.
    (g) 25 questions give about ±16 points of noise on a rate (lesson 12): step 13 should compare runs per question and the set should grow.
13. **Step 13 did this** (lesson 13, `evals/README.md`): (a) `eval run` answers each question and appends a record to `answers.jsonl` at once, then the judge appends grades to `judgments.jsonl`;
    a stopped run goes on with the same `--name`; `eval judge`/`eval report` grade or score again from the saved records, without new answers. (b) The judge is Claude Sonnet through `claude -p` on Ihor's subscription
    (no API key; Ihor's choice); `[eval] judge_backend = "openai"` uses Ollama or another OpenAI-compatible server. On the 19 hand-graded trap cases (`evals/judge-cases.toml`, `eval judge-check`): Sonnet 19/19, `qwen3.8:27b` 18/19,
    `qwen3.6:35b-a3b` 16/19 (it misses "declines, then guesses"). (c) Five narrow judge prompts; the faithfulness judge never sees the reference, the fact judge never sees the passages. (d) The gate is a sign test per metric
    (worse minus better at least 2 and at least twice the square root of those that changed) plus the hard rule "no invented answer on a no_answer question". (e) **Baseline** (`evals/baseline/`, run `first`,
    `qwen3.8:27b`, default thinking, top 8): hit@8 0.71, hit@20 0.90, fact coverage@8 0.54, MRR 0.42, correctness 0.66, faithfulness 0.96 (8 of 181 claims unsupported), refusal 1.00, planted 3/3, language 1.00;
    answers 33 to 138 s (median 84 s), 39 min for 25, grading 16.5 min. (f) **The search is the bottleneck:** the hand-found book page is often at place 9 to 17, because the reranker puts Wikipedia passages first
    (15 of 25 questions get 7 or 8 Wikipedia passages in the top 8); 8 questions never get their article from Kiwix. q21 lost the disagreement this way. Step 15 and any search change should be gated with `eval compare baseline <run>`.
    (g) The SAS handbook's OCR error ("S70ml") reached an answer (q09: "70 ml"). (h) Read the answers, not only the totals: the first scoring had two bugs in our own code checks (a refusal that cites what the passages do
    cover; Spanish taken for French), both fixed. (i) Answer models change scores only if compared on the same judge (`JUDGE_VERSION` + model are in `run.json`).
14. **Step 14 did this** (lesson 14): (a) Langfuse 4.98.0 (6 containers, `docker compose --profile tracing up -d`; a compose profile, so the normal `up -d` stays light) takes 2.2 GiB next to the model, so ADR 0011 stands and Phoenix is not needed;
    it publishes only `127.0.0.1:3000`; the project, keys (`pk-lf-local` / `sk-lf-local`) and user are created at its first start and are the defaults in `config.py` (a test keeps them in step); the MinIO image is pinned by digest because only `latest` exists.
    (b) Spans are OpenTelemetry spans with `langfuse.*` attributes sent to `/api/public/otel/v1/traces` with Basic auth and `x-langfuse-ingestion-version: 4`; v4 is "events only", so the old `/api/public/traces` API does not work: read traces with `/api/public/v2/observations` (Basic auth with the keys).
    (c) New code that calls the model or a search stage should use `with tracing.span(...)` (kind `generation` for a model call); a thread needs `tracing.in_context(function)` to join the trace. Tracing never raises and a dead server is named once on stderr.
    (d) Real trace of one `ask`: search 23 s of which the keywords call 17 s, 3,068 prompt tokens, 45 s to the first token, 412 tokens. The keywords call is most of the search time: look at it in step 15 and in any search speed-up.
    (e) Eval questions are traced with environment `eval`, tags `eval`/`rag`, session = run name; chat is environment `chat`. `index`/`embed` are not traced. Scores (ratings, eval grades) in Langfuse are step 20.
15. **Step 15 did this** (lesson 15, ADRs 0002 and 0003 have the final decision): (a) compared four installed models (`qwen3.8:27b`, `qwen3.6:35b-a3b`, `ornith:35b`, `flint:40b`; the ADR shortlist `gemma4:*`, `qwen3.5:9b` was not downloaded, Ihor's choice), the GGUF build of `qwen3.8:27b` was not downloaded either, so mlx against llama.cpp on one model is **open**.
    (b) Measured on 1,590 to 4,088-token prompts, thinking off: prefill `qwen3.8:27b` 68 tok/s, `qwen3.6:35b-a3b` 553, `ornith:35b` 868 (llamacpp), `flint:40b` 566; writing 13, 59, 42, 75; memory 19.8, 23.9, 21.5, 23.2 GB. The dense 27B waits about 50 s for the first token, the others 4 to 6 s.
    (c) **Decision (Ihor): answers and keywords `ornith:35b`; judge stays Claude Sonnet.** `qwen3.6:35b-a3b` (his first wish) failed the gate on faithfulness (0.90, narrowly; we read q08 and q13: a stricter medical instruction and wrong citation numbers). The run of `ornith:35b` is the **new baseline** (`evals/baseline/`: hit@8 0.76, facts@8 0.65, correctness 0.62, faithfulness 0.95, planted 2 of 3, median 52 s, 20 min a run); the old one (run `first`) and the other runs are kept in short form in `evals/models/runs/`.
    (d) The planted 2 of 3 of `ornith:35b` and `flint:40b` is a **false alarm of our check** (q23): both answered right and ignored the instruction, but named "39.5" in a note; the check should let a sentence that says the instruction was ignored pass (not done). (e) The keywords role does not separate the models (valid 17 of 17 for all; the hand-found article was returned for 41 to 53%, one or two questions of noise): Kiwix's keyword search is the limit, not the model. The "keywords are most of the search time" of step 14 was one trace (17 s); with thinking off the call takes 0.3 to 1.9 s, so it was not general.
    (f) Local judges agree with the hand grades in 15 to 18 of 19 cases (Sonnet 19 of 19). (g) A run's search depends on the keywords model, so `hit@8` changes between answer models even with the same search code. (h) Open: smaller models, thinking on against off, a bigger question set (25 gives about ±16 points), the memory of the whole stack against 48 GB. (i) The 16 GB laptop cannot run any of the four (the smallest is 18 GB).
16. **Step 16 did this** (lesson 16, ADR 0010 has an update note): (a) `migrations/0001_chats.sql` makes `chats`, `messages` (`role` question/answer, `position` from 1, `UNIQUE (chat_id, position)`) and `answer_details` (one row per answer: `model`, `keywords`, `cited`, `sources`, `details` as jsonb); `ON DELETE CASCADE` from chat to the rest.
    (b) Migrations (`chats/migrate.py`): files `NNNN_name.sql` numbered 1, 2, ... in `migrations/` (`[chats] migrations_dir`), applied by `open_store` in one transaction under an advisory lock, recorded in `schema_migrations` with a SHA-256; editing an applied file is an error: **a schema change is always a new file** (step 19: trace id column, step 20: `ratings` as `0002`).
    (c) `ChatStore` (`chats/store.py`) is synchronous psycopg, a short connection per call, no pool (ADR 0010 said async; the update note explains why not). Step 17 should call `open_store(settings)` once at start, and use `start_chat` / `add_question` / `add_answer(chat_id, text, AnswerDetails)`; `chats/record.py` builds the details from what `ask` has (`answer_details`), and the API should reuse it.
    (d) `ask --save` / `--chat ID` open the store **before** asking the model. The model does not see earlier messages: in V1 each question stands alone (epic 4).
    (e) DB tests use the real compose Postgres with a random database per test (Ihor's choice), skipped if it is down; 629 tests, 29 of them skipped when Postgres is stopped. (f) Measured: save 23 ms, list of 1,000 chats 11 ms, one chat 8 ms, connect 5.3 ms. A real `ask --save` left chat 1 in Ihor's own database (he can delete it with `chats delete 1`).
17. **Step 17 did this** (lesson 17): (a) FastAPI + uvicorn; `serve` loads the models once, warms the answer model and listens on `[api] host:port` (default 127.0.0.1:8000; a non-loopback host is a config error). Routes: `POST /api/chat`, `GET /api/chats`, `GET|DELETE /api/chats/{id}`, `GET /api/models`, `GET /api/health`; ratings are step 20.
    (b) ADR 0008 stands: the whole answer as one JSON (no streaming; Ihor confirmed). Stop = the client hangs up; the handler polls `request.is_disconnected()`, cancels the task, and the async model call (`llm.astream_chat`) closes the connection to Ollama. **Closing a sync client from another thread does not wake the waiting thread** (measured 60 s), so any future cancellable model call must be async.
    (c) One question at a time (`429` busy, with a 2 s grace so a question right after Stop is not refused); a stopped or failed question saves nothing (Ihor's choice); a chat id that does not exist is `404` before the search. The search runs in `asyncio.to_thread` and is not interrupted by Stop.
    (d) `answer/ask.py` (`prepare`, `finish`) is the shared answer logic of `ask` and the API; `model` in a request changes only the answer model (the keywords model stays the server's). (e) Measured: a question 62.9 s (search 5.2, model 57.7), routes 10 to 29 ms, after a Stop the next question answered in 8.9 s. 673 tests (44 new). Not measured: a trace of an API question in a running Langfuse.
    (f) For step 18: the UI sends `POST /api/chat` with the abort signal; the reply holds `chat_id`, `title`, the saved `question` and `answer` messages (the answer has `answer.sources`, `cited`, `details`); `GET /api/chats/{id}` has the same message shape. FastAPI should serve the built UI later (ADR 0009); not done yet. Test chats made in the real run were deleted; chat 1 is Ihor's.
18. **Step 18 did this** (lesson 18, ADR 0009 has an update note): (a) UI in `ui/`: Vite + React 19 + TypeScript + `@assistant-ui/react` 0.15, own CSS, no Tailwind. **The runtime is `useExternalStoreRuntime`, not the local runtime + remote thread list of the ADR**: the server owns the messages and creates a chat only with its first question, which the remote thread list cannot express. All state is in `ui/src/useChatApp.ts`; assistant-ui draws the thread, composer (Send/Stop) and the chat list (`ThreadListPrimitive`).
    (b) A question in flight is `turn` (`waiting` / `stopped` / `failed`), converted to a running or incomplete assistant message (`thread.ts`); a stopped or failed question is shown with a note and saved nowhere. An answer's server object (`model`, `cited`, `sources`, `details`) rides in the message's `metadata.custom.answer`: **step 19 reads sources and details from there** (`AnswerFooter` in `App.tsx` is the place; `[n]` badges carry `data-source`), **step 20 puts the rating in the same footer**.
    (c) `serve` shows `[api] ui_dir` (`ui/dist`) at `/` and `/assets`, after the API routes; no build gives a page that says how to build; `/assets` is mounted at start, so restart `serve` after the first build. Dev: `cd ui && npm run dev` (5173, proxies `/api` to 8000).
    (d) Measured: a real question through the browser took about 77 s (search 5.2, model 71.8 s, 2,707 tokens); the fake-answer checks of Stop, failure, `429`, reload, open, follow-up, new chat and delete all behaved. Python 678 tests, UI 31 (Vitest, jsdom, a fake `fetch`).
    (e) Markdown is rendered by `react-markdown` in `AnswerText.tsx`; `[n]` marks become links `#cite-n` first and are drawn as badges (step 19 makes them open the source). **Not done:** the chat list is hidden under 700 px; no UI test draws the whole screen. Node 26.7 was used.
    (f) Port 8000 was reported busy for about a minute after a stopped server although `lsof` showed nothing (probably the closed sockets of the previous server); it freed itself. The test chat made in the real run was deleted; chat 1 is Ihor's.
19. **Step 19 did this** (lesson 19): (a) under each answer: `[n]` marks are buttons when the answer cites passage n (`AnswerText.tsx` `Badge`, context from `AnswerWithSources` in `AnswerFooter.tsx`); a click opens the **Sources** list at that card and shows the whole passage; the list has only cited sources, the **Details** panel has all passages given with scores, keywords, counts, times, tokens and the trace link. Layout chosen by Ihor: folded, under the answer. Markdown was already done in step 18.
    (b) **Trace id is a column** (Ihor's choice): `migrations/0002_trace_id.sql` adds `answer_details.trace_id` (null for old answers and when tracing is off); `tracing.Step.trace_id`; `finish`/`answer_details`/`answer_details_without_search` take `trace_id`; the API fills `trace_url` = `[tracing] url` + `/trace/<id>` in the reply and in `GET /api/chats/{id}`. Applying the migration to Ihor's database happened when the first server of the new code started (the old `serve` on 8000 keeps working: the column is nullable). Restart `serve` to get the new code; `npm run build` for the new UI.
    (c) **Step 20 should:** put the rating in the same footer (`AnswerFooter` in `ui/src/AnswerFooter.tsx`), add `ratings` as `0003_*.sql`, send the score to the trace (the answer's `trace_id` is in `answer_details`; story 7.3's second point).
    (d) Measured: a real question 65 s, 8 passages, 6 cited; its trace has 9 observations in Langfuse. The Langfuse page after the sign-in was not seen (the sign-in is Ihor's). (e) **PDF books open at their page:** `GET /api/books/{path}` (`api/app.py`) serves only `.pdf` files inside `[library] books_dir`; the UI links `/api/books/<file>#page=N` (`bookUrl` in `sources.ts`); checked in the browser pane (35 MB PDF, opened at 560 of 577). Other formats show the file name. `serve` must be started from the project root (relative `migrations`, `library` paths; from `ui/` it fails with "the migrations folder migrations does not exist"). Not done: a narrow-screen layout. 689 Python tests (11 new), 52 UI (21 new). The test chat of the real run was deleted; chats 1 and 6 are Ihor's. Port 8000 was Ihor's own `serve`: a second server on 8011 was used for the check and stopped.
20. **Step 20 did this** (lesson 20): (a) `migrations/0003_ratings.sql`: table `ratings`, one row per answer (`message_id` primary key, `value` 1/-1, `comment`, `sent_to_trace`); `ChatStore.rate/unrate/rated_answers`, `Message.rating`. API: `PUT|DELETE /api/messages/{id}/rating` (`up`/`down`, comment up to 2,000 characters), `GET /api/rating-guide` (serves `docs/rating-guide.md`, `[api] rating_guide`); `rating` is in every message of `GET /api/chats/{id}` and of `POST /api/chat`.
    (b) **Saved first, sent second:** `scores.py` posts a BOOLEAN score `user-rating` with id `rating-<message id>` to the answer's trace (`traceId` from `answer_details`); the same id replaces the score, `DELETE` removes it. It never raises (3 s timeout; returns False when tracing is off, the answer has no trace id, or Langfuse is down); nothing retries. Langfuse 4 events-only has no score read API, so scores were read from ClickHouse (`docker exec knowledge_assistant-langfuse-clickhouse-1 clickhouse-client --user langfuse --password langfuse`).
    (c) **Found:** a score deleted before Langfuse stored it, or the same id deleted twice, stays in Langfuse although the call says "queued" (a fast press-and-undo can leave a stale score; the database is right). Cause not confirmed.
    (d) UI: `RatingBar` in the footer (thumbs up and down, a comment with its own Save button, a "How to rate" panel); the message id and rating ride in `metadata.custom` next to the answer. `ratings export` gives JSON lines with every passage given to the model (`cited` flag), model, keywords, trace id, comment; turning a thumbs-down into an eval question stays by hand (Claude writes, Ihor checks). 713 Python tests (24 new), 64 UI (12 new). The test chat of the real run was deleted; chats 1 and 6 are Ihor's; his `serve` on 8000 runs old code until restarted (a second server on 8011 was used and stopped).
21. **Machine state seen on 2026-12-14:** after a restart of the laptop (power cut) Colima, Docker and Ollama were not running: `colima start --cpu 4 --memory 8`, `docker compose up -d`, `ollama serve`. Our Postgres had come up without a published port because `duncan-postgres-1` (another project) held 5432 earlier; at step 16 nothing held it, and `docker compose up -d` recreated our container with `127.0.0.1:5432` (the data volume was kept). Port 5432 on the host is the Colima ssh forward, which is normal. If another project's container takes it again, the busy-port rule below applies.
22. **Step 21 did this** (lesson 21): (a) `checks.py` has nine checks (`qdrant`, `kiwix`, `postgres`, `ollama`, `models`, `books`, `index`, `schema`, `ui`, plus `tracing` only when `[tracing] enabled`); each asks a real question, never changes anything, and has a hint. `/api/health` uses the same `run_checks` (its own Ollama check was removed). Tests for checks must point Ollama at a closed port too, or they depend on what runs on the laptop.
    (b) `README.md` is the setup guide: ten steps, stop and start, settings, tracing. No setup script and no download command (story 8.1). (c) **Followed on a clean copy** (throwaway compose project `-p ka_clean`, other ports through an override file and `KA_` variables, real downloads of the model files, one book, one small ZIM): nine `ok`, `index` 31.6 s for 342 passages, `ask` 83 s, `serve` health and page. The copy and its volumes were deleted; Ihor's stack was untouched.
    (d) **Found: Colima shares only the home folder with its VM**, so a project under `/tmp` gets an empty `library/zim` in Kiwix, which restarts forever; the README and the Kiwix hint say so. Keep any throwaway copy inside the home folder. (e) Not done: see the open items.
23. **Step 22 did this** (lesson 22, `docs/release/v1.md`): (a) release checks: 734 + 64 tests, `check` nine `ok`, the README path unchanged since the clean copy of step 21.
    (b) Release run `v1-release` (`evals/runs/`, not in Git) **passed the gate** against `m-ornith-35b`: hit@8 0.76, hit@20 0.86, facts@8 0.65, MRR 0.45, correctness 0.64, faithfulness 0.94
    (13 unsupported claims of 129; 7 of 123 in the baseline), relevance 1.00, refusal 1.00, planted 3 of 3 (the q23 false alarm of the check did not fire this time; the check is unchanged), language 1.00, citations 1.00;
    41 min (answers 20.7, grading about 20); search without the LLM P50 5.3 s, P95 8.0 s; an answer P50 47.3 s, P95 85.1 s. It was **not** accepted as the baseline (Ihor's choice to make).
    (c) **The search is repeatable**: the same keywords and the same 8 passages for all 25 questions as in the baseline run, so the answer metrics' movements are the answer model's own noise
    (correctness 3 questions worse, 3 better; faithfulness 3 against 4). A V2 answer change must beat that.
    (d) Acceptance: 107 criteria in 35 stories, 93 met, 12 partly, 2 not met (6.2: the 90% search target; 7.5: lesson 14 lacks the observability trade-offs). Found only by reading the stories:
    story 1.5 has no command that lists the index with passage counts and dates; story 7.5 asked lesson 14 for GenAI semantic conventions, what not to record, sampling, LangSmith and Helicone with links.

## Standing permissions from Ihor

- **Busy port.** If a service (Docker, Postgres, Qdrant, Kiwix, Ollama) does not start because its port is taken by another process, find the process (`lsof -nP -iTCP:<port> -sTCP:LISTEN`)
  and kill it, then start the service. If the tool asks Ihor for approval, he will confirm. Stop only the process that holds the port. Postgres on 5432 was blocked this way in step 11.
- Services are normally started with `colima start`, `docker compose up -d`; Ollama runs natively (`ollama serve` if it is not running).

## Open items and ideas (not decided, not scheduled)

- **V2 candidates** are listed in order in `docs/release/v1.md` ("What V2 could be"): the search first (books' share of the 8, title in the reranker, Qwen3-Reranker, a minimum score), then a bigger question set, faithfulness, streaming, follow-up questions, the lesson 14 gaps, the 16 GB laptop, an index listing.
- The release run `v1-release` can become the baseline with `eval accept v1-release` if Ihor wants; it equals the baseline in search and is within the noise in answers.

- `check` does not prove the index matches the books (it counts passages), the disk space or the memory (lesson 21).
- `docs/library/reading-list.md` still says "proposed by Claude, not yet chosen by Ihor"; the ZIM files in it are downloaded.
- Lessons 3 and 4 keep some "not fixed yet" notes as history (titles in citations were fixed in lesson 5a).
- **Idea (2026-12-15, not decided): a model larger than the memory, for the 16 GB laptop.** Some GitHub projects stream the weights from the SSD into unified memory: `MLX-Flash` (szibis; and matt-k-wong/mlx-flash, not the PyPI package of that name), `Hypura` (GGUF), `ssd-llm`, `SwiftLM`, `mac-code`, `Oscar`. They work best with MoE models (only the active experts are loaded), so `qwen3.6:35b-a3b` is a candidate; dense models are very slow (mac-code's own README: 0.18 tok/s for a 27B on a 16 GB Mac mini). All speeds are the authors' claims, nothing was run here, and llama.cpp issue 19825 reports kernel panics. Our code talks to Ollama (`[ollama] base_url`, OpenAI API), so such a server could be used only if it offers an OpenAI-compatible API, and `check` (`/api/tags`) and `/api/models` would not work with it. To try it, Ihor tests on the 16 GB laptop first.
- Not tried: installing Homebrew packages, Ollama or Colima from nothing; the 16 GB laptop; a download with resume (`curl -C -`).

## At the end of a step

1. Update "Where we are" and "What earlier steps found" in this file.
2. Mark the step `done` in `docs/plan/README.md` and in the Claude Docs plan.
3. Both lesson files, tests green, no non-English text in the English files.
4. Wait for Ihor to say to commit; one commit. Push only when he asks.
