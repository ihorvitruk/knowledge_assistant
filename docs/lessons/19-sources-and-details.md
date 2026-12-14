# Lesson 19: Sources and details in the chat

Plan step 19. Stories 3.3 (show the sources), 4.2 (see how the answer was found) and 7.3 (move between the chat and the trace).

By the end of this lesson every answer in the chat has clickable `[n]` marks, a **Sources** list under it (the book and page, or the article, with the passage the claim rests on), and a **Details** panel (keywords, what the search found, the score of every passage, the time of every step, the tokens, and a link to the answer's trace in Langfuse). The rating of step 20 will go in the same footer.

Numbers were measured on this laptop on 2026-12-15 (`ornith:35b`, the real library, the built-in browser pane of the Claude app).

## Theory in short

**The problem.** An answer with `[3]` in it is a claim you cannot check. Showing sources is what makes a RAG answer worth more than a model's guess: the reader opens the passage and judges it. The details answer a different question: not "is this true" but "how did this answer come to be", which is what you need when an answer is wrong (was the right passage found at all? was it low in the ranking? was the keyword step bad?).

**Provenance.** The data to show was already saved by steps 11 and 16: every passage given to the model, with its title, author, place, link, text and rerank score, the numbers of the passages the answer cites, and the counts and times of the run. Step 19 adds no search code. It adds one number, the **trace id**, and a screen.

**The trace id.** A trace in Langfuse is addressed by a 32-hex-digit id. The server takes it from the first span of the question (`tracing.Step.trace_id`), saves it with the answer, and the API turns it into a link (`<langfuse url>/trace/<id>`; Langfuse sends you to the right project after login). With tracing off the id is empty and the panel says so.

**What we decided.** (1) Sources and details sit **under the answer**, folded, so reading is not interrupted (Ihor's choice over a side panel and a pop-up). (2) Only the sources the answer **cites** are listed (story 3.3); the details panel lists **all** passages given to the model, so you can see what was found but not used. (3) The trace id is a **column** (`0002_trace_id.sql`), not a key inside the json (Ihor's choice): a schema change is a new migration file. (4) A `[n]` mark is a button only if the answer really cites passage n; any other mark stays plain text.

## Theory in detail

### Why a mark may not be clickable

The model writes `[n]`; the code (`answer/citations.py`, step 11) checks each number against the passages given. A number with no passage is an *unknown citation*, and the details panel names it ("Marks without a passage"). The UI uses the same list: `citedSources(answer)` keeps the passages whose number is in `answer.cited`, and a mark whose number is not there is drawn as plain text. A button that opens nothing would be worse than no button.

### One small state shared by the text and the footer (`AnswerFooter.tsx`)

The `[n]` mark is inside the Markdown text, and the list is in the footer. They are far apart in the tree, but must share state: a click on the mark opens the list and the card. `AnswerWithSources` owns the state (is the list open, which passages are shown, which card was last pointed at) and gives the text a small React *context* (`CitationContext`: the set of citable numbers and an `open(n)` function). `AnswerText` reads the context in `Badge`; with no context (for example in a test of the text alone) a mark is plain. The footer gets the same state as props.

A click on a mark increments a counter for that card; the card watches the counter in an effect, scrolls itself into view (`scrollIntoView` with `block: "nearest"`) and lights its border for 1.5 s. A counter is used instead of a boolean so that a second click on the same mark flashes again.

### What a source card shows

`sources.ts` turns the saved json into typed objects (`Source`) and skips an entry without a number or title instead of failing, because the details are stored as free json and an old or damaged row must not break the whole chat. A card shows: the number, the title (book: `Title, Author`), the place (`pp. 560-561`, or `Wikipedia > Treatment > Pretreatment`), and on a click the **whole passage** as it was given to the model (scrollable, at most 20 rem high). An article has a link to the local Kiwix page. A PDF book has a link `/api/books/<file>#page=N`: a route of the API (`GET /api/books/{path}`) serves the file from `[library] books_dir`, and `#page=N` (N is the first page of the passage, from `where`) makes the browser's PDF viewer open at that page. The route serves **only `.pdf` files that resolve to a place inside the books folder**: a path with `..`, a file of another type or a missing file is a 404. A book that is not a PDF (EPUB, DOCX, TXT) has only its file name, and a passage cited by section has no page, so it opens at the start.

### The details panel (`detailsOf` in `sources.ts`)

Pure functions again, so the screen only draws. Rules worth knowing: a number the details do not have is **left out**, never shown as 0 (an old answer or an answer from the model alone has fewer numbers); the times come from `search_seconds` (keywords, books, Wikipedia, ranking, total) and `generation` (first word, writing); tokens are the prompt, the part of the prompt read from the cache, and the answer; an answer made with `ask --no-search` says "none: this answer came from the model alone" and has no passage table.

### The trace id, end to end

1. `tracing.Step.trace_id` formats the span context's trace id as 32 hex digits (`format(id, "032x")`, the form Langfuse uses); it is `None` when tracing is off or the step is a no-op.
2. `answer.ask.finish(..., trace_id)` and `chats.record.answer_details(..., trace_id)` put it into `AnswerDetails.trace_id`; the API (`_answer`) and `ask --save` pass `step.trace_id` of the `ask` span.
3. `ChatStore` writes and reads the column `answer_details.trace_id` (`text`, null allowed). The migration is `migrations/0002_trace_id.sql`: `open_store` applies it the first time the new code starts, with the checksum and the lock of step 16. Old answers keep `NULL`.
4. The API fills `trace_url` from `[tracing] url` (`_with_trace_links`) both in the reply of `POST /api/chat` and in `GET /api/chats/{id}`. The UI never builds the address itself, so a changed Langfuse address is a config change only.

## What the code does

- `src/knowledge_assistant/tracing.py`: `Step.trace_id`.
- `migrations/0002_trace_id.sql`, `chats/store.py` (`AnswerDetails.trace_id`), `chats/record.py`, `answer/ask.py` (`finish`), `cli.py` and `api/app.py` (pass the id), `api/schemas.py` (`trace_id`, `trace_url` in `AnswerOut`).
- `ui/src/sources.ts` (the pure part), `ui/src/AnswerFooter.tsx` (state, sources list, details panel), `ui/src/AnswerText.tsx` (the mark is a button), `ui/src/App.tsx` (`AnswerWithSources` around the text), `ui/src/styles.css`.
- Tests: Python 689 (11 new: the book route, 6 cases; trace id of a step, kept by the store, in the API reply and the saved chat, the migration list); UI 52 (21 new: `sources.test.ts`, `AnswerFooter.test.tsx`, over fake answers, no server).

## Measured on this laptop

One real question through the browser ("How do I make river water safe to drink?", tracing on, `serve --port 8011`): 65 s in all (search 6.8 s of which keywords 1.4 s, Wikipedia 3.6 s, books 0.7 s, ranking 1.8 s; first word after 4.0 s; writing 58.5 s), 3,138 prompt tokens, 2,156 answer tokens. 8 passages were given, 6 cited (1, 2, 5, 6, 7, 8), so the list showed 6. The scores ran from 0.442 down to 0.074, and the passages from the books (the SAS handbook and the army manual) were the 6th and 7th of 8 with 0.153 and 0.131; here is the thing the panel makes visible, and the reason it exists.

- A click on `[2]` in the text opened the list, showed the full passage (several paragraphs) and the Kiwix link; the book card showed the pages `pp. 560-561` and the link "Open the book at page 560". The route returned the 35 MB PDF (`application/pdf`), and the viewer of the browser pane opened it at page 560 of 577.
- The trace of that answer exists: Langfuse's API returned 9 observations (`ask`, `search`, `keywords`, `keywords llm`, `books`, `wiki`, `rerank`, `prompt`, `answer`). The link in the panel opens `http://localhost:3000/trace/<id>`; that page asks for the Langfuse login first (Claude does not type passwords, so the sign-in was left to Ihor), so the landing on the trace after login was **not seen**.
- The test chat was deleted after the check. The second server was a separate process on port 8011; Ihor's own `serve` on 8000 was not touched.

## What this does not do

- **Only PDF books open.** The route serves nothing else. The page is the PDF page, not the printed one (finding 7 of the handoff), which is also the page `#page=` uses. The API listens on this laptop only (step 17), so the route does not publish the books.
- The Wikipedia link is the Kiwix address from the index (`http://localhost:8080/...`): it works only on this laptop with Kiwix running, which is the point of a local assistant.
- Answers saved before this step have no trace id; the panel says "No trace". Nothing is invented for them.
- Only one chat answer's trace is linked; the link to the **rating** in the trace is step 20 (story 7.3's second point).
- The page was checked in a browser pane of desktop width. A narrow phone layout was not looked at (the chat list is already hidden under 700 px, step 18).
- The passage box scrolls inside the page: a mouse wheel over it scrolls the passage first, and the page when the passage ends.

## Check

The tests, Python and UI:

```bash
uv run pytest -q
```

```bash
cd ui && npm test
```

Rebuild the UI (`ui/dist/` is not in Git) and start the server **from the project root** (the config's folders, such as `migrations`, are relative to it) with tracing, so the new answer has a trace (Langfuse: `docker compose --profile tracing up -d`):

```bash
(cd ui && npm run build)
```

```bash
KA_TRACING__ENABLED=true uv run knowledge_assistant serve
```

Open `http://127.0.0.1:8000/`, ask a question (about a minute). Then: click a `[n]` mark in the answer (the Sources list opens at that card and shows the passage); press **Sources** to see the list, and click a card's title to open and close its passage (a PDF book has "Open the book at page N"); press **Details**: keywords, counts, times, tokens, all passages with scores (the cited ones in bold with "yes") and **Open the trace in Langfuse**. Open an answer from an older chat (chat 1): sources and details are there, the panel says there is no trace. To see the saved trace id of the new answer in the database:

```bash
docker compose exec postgres psql -U knowledge_assistant -c "SELECT message_id, trace_id FROM answer_details ORDER BY message_id DESC LIMIT 3"
```

The json of `http://127.0.0.1:8000/api/chats/<id>` shows the same `trace_id` and the `trace_url`.

## Interview angle

**Q: What is provenance in a RAG system, and why show it?** The record of which source passages an answer was built from. Showing it lets the reader check a claim, makes errors findable (wrong source, right source ignored) and builds trust honestly: the system shows its evidence instead of asking to be believed.

**Q: A citation mark proves the passage supports the claim. True?** No. It proves the passage was named. The model can cite a passage that does not say it (step 11, step 13 measured faithfulness separately). The list with the full passage is what lets the human, and the eval judge, check it.

**Q: Why list only the cited sources, but all passages in the details?** Different questions. The list answers "what do I read to check this answer"; the details answer "how was it found", where the passages that were found but not cited (and their low scores) are the evidence for ranking problems.

**Q: Why store the trace id with the answer and build the link on the server?** Without the id there is no way back from an answer to its trace. The id never changes, the address does (`[tracing] url`), so the id is data and the address is configuration. A column, not a key in json, so a schema owns what the feature needs and a query can use it.

**Q: How do you keep a click on `[n]` in the text and a list far away in the tree in step?** State lives in the nearest common parent; the text gets a context with the few things it needs (the citable numbers and an open function), the footer gets props. No global store is needed for one answer.

**Q: Is it safe to serve files by a path from the URL?** Only with a check. The route resolves the path (`..` and links are followed) and refuses everything that is not inside the books folder or is not a `.pdf`; the test tries `../`, encoded `%2e%2e/`, a text file and a missing file. And the server listens on `127.0.0.1` only.

**Q: Why is a mark a plain span when the number has no passage?** A control that does nothing is a bug for the reader and for tests. The same check that finds unknown citations for the details decides it.
