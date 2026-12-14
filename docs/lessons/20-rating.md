# Lesson 20: Rating

Plan step 20. Stories 5.1 (rate an answer), 5.2 (turn ratings into eval material), 5.3 (know how to rate) and the second point of 7.3 (the trace carries the rating).

By the end of this lesson every answer in the chat has thumbs up and thumbs down with a comment box and a **How to rate** guide; the rating is saved in Postgres, shown again after a reload, sent to the answer's trace in Langfuse as a score, and `knowledge_assistant ratings export` writes the rated answers as JSON lines.

Numbers were measured on this laptop on 2026-12-15 (`ornith:35b`, the real library, the built-in browser pane of the Claude app, a real Langfuse).

## Theory in short

**The problem.** The evals of step 13 test the 25 questions we wrote. Ihor's own use of the assistant finds the failures nobody planned for. A rating is the cheapest way to catch them: one click when an answer is good or bad, a sentence when it is bad. Collected, the thumbs-down answers are a list of real failures, and each can become an eval question (story 5.2), so the evals grow from use, not only from imagination.

**What a rating is.** One value per answer: thumbs up or down, and a free comment. Not a star scale and not several dimensions (the epic rules them out): one bit with a reason is what a regression test needs ("this answer was wrong, and here is the right one").

**Three places hold it.** (1) **Postgres**, the record: table `ratings`, one row per answer, so Ihor sees his rating again after a reload and the export can read it. (2) **The trace**: a *score* on the answer's Langfuse trace, so looking at a slow or odd trace also shows what Ihor thought of the answer (story 7.3). (3) **The export**: a file of rated answers with their question, sources, model and comment, to build eval questions from.

**Consistency.** A rating means something only if it means the same each time. `docs/rating-guide.md` says when an answer earns thumbs up (right, every claim cited, found what a manual search would find) and when thumbs down (a wrong or made-up fact, a claim with no citation, a missed source, the wrong language, a false "I don't know"), and what to write so that a thumbs-down can become an eval question: what was wrong, what is right, where it is, the kind of fault.

**What we decided.** (1) Rating is **saved first, sent second**: the database is the record, Langfuse is a copy that may be down. (2) The score id is **chosen by us** (`rating-<message id>`), so sending again replaces the score (a changed rating or comment) instead of adding a second one, and removing a rating can delete exactly that score. (3) The guide is one English Markdown file in `docs/`, served by the API and shown in the chat (Ihor's choice over a text inside the UI code). (4) Turning a thumbs-down into an eval question stays **by hand**: the expected answer and sources are written by Claude and checked by Ihor, so no code can do it. The export and the guide only prepare it.

## Theory in detail

### One row per answer (`migrations/0003_ratings.sql`)

`ratings(message_id PRIMARY KEY REFERENCES messages ON DELETE CASCADE, value smallint CHECK (value IN (1, -1)), comment, created_at, updated_at, sent_to_trace)`. The primary key is the answer's message id, so "one rating per answer" is a rule of the schema, not of the code: `INSERT ... ON CONFLICT (message_id) DO UPDATE` is the whole of "rate or change". `ON DELETE CASCADE` means deleting a chat deletes its ratings. `value` is 1 or -1 (a thumb has two states, and -1 sums and sorts naturally); the API says `up` and `down`, and a validator in `RatingOut` does the translation in one place. The migration is a **new file**: the checksum of step 16 makes editing `0001` an error, which is why `0003` exists instead of a change to `0001`.

`rate` also checks that the message is an answer (`role = 'answer'`) and returns `None` if not; the API turns that into a 404. A rating of a question would be nonsense, and the database would have accepted it, so the code checks.

### Sending the score (`scores.py`)

Langfuse 4 in "events only" mode (step 14) no longer has the old `/api/public/traces` API, but it still takes scores at `POST /api/public/scores` (the error message of the other endpoints says so, and we confirmed it by calling it). The body: `id`, `traceId`, `name` (`user-rating`), `dataType` (`BOOLEAN`), `value` (1 or 0), `comment`, `environment` (`chat`). A boolean fits a thumb, and Langfuse shows it as true or false next to the trace. Posting the same `id` again replaces the score (checked in ClickHouse: two posts with values 1 and 0 left one row with value 0 and the last comment); `DELETE /api/public/scores/<id>` removes it (an asynchronous delete: it queues a job and the score is gone a few seconds later).

**It never breaks the rating.** `send_rating` returns `True` or `False`. It returns `False` without calling anything when tracing is off or the answer has no trace id (the answers made before step 19, or while tracing was off), when Langfuse is down (`httpx.HTTPError`) or refuses (any non-2xx, such as 401 for wrong keys). It uses a 3 s timeout, so the worst case is a rating that takes 3 s longer to confirm. The API runs it in a thread (`asyncio.to_thread`) because `httpx.post` blocks, and the server is busy answering other requests.

The result is stored: `sent_to_trace` is `true` only after Langfuse took the score, and becomes `false` again when the rating changes (the old score is stale). The UI says "sent to the trace" or "not sent to the trace (Langfuse is off or did not answer)", but only for an answer that has a trace id. The honest limit: nothing retries. If Langfuse was down, the score is lost until Ihor rates that answer again. A retry would need a queue; one person rating a few answers a day does not justify it.

### The API

| Route | What it does |
| --- | --- |
| `PUT /api/messages/{id}/rating` `{value: "up"\|"down", comment}` | saves or replaces the rating, sends the score, returns the rating with `sent_to_trace`; 404 for a question or a missing message; 422 for another value or a comment over 2,000 characters |
| `DELETE /api/messages/{id}/rating` | removes the rating and its score; 204, or 404 if it had none |
| `GET /api/rating-guide` | `docs/rating-guide.md` as Markdown (`[api] rating_guide`), 404 if the file is missing |

Both `GET /api/chats/{id}` and the reply of `POST /api/chat` carry `rating` in each message (`null` if not rated), so a reload shows the rating with no extra call.

### The UI (`RatingBar.tsx`)

`RatingBar` sits in the footer of every answer. A click on a thumb saves at once (`PUT`); the same thumb again removes the rating (`DELETE`); the other thumb replaces it and keeps the typed comment. After a rating there is a comment box with its own **Save comment** button, enabled only when the text differs from the saved one (so a typo does not save by itself and a click on a thumb never loses a half-written comment). The box for a thumbs-down has a placeholder that lists the three facts the guide asks for. A failed call shows the server's words in a red line and leaves the old state on screen: the UI does not pretend a rating was saved.

State is local to the footer (`useState` starting from the message's `rating`). It could be lifted into `useChatApp`, but then every answer's state would live in one array for no gain: chat switching already reloads the messages from the server, which is the truth. **How to rate** fetches the guide the first time it is opened and renders it with the same Markdown component as the answers.

### The export (`ratings export`)

`knowledge_assistant ratings list [--rating up|down]` prints one line per rated answer; `ratings export [--rating up|down] [--output FILE]` prints JSON lines: `chat_id`, `message_id`, `rating`, `comment`, `rated_at`, `question`, `answer`, `model`, `keywords`, `trace_id`, and `sources` (every passage given to the model, with `cited: true` for the ones the answer names). All passages, not only the cited ones: for a "missed source" or "wrong passage" case you need to see what the model was given. The question is found in SQL as the closest earlier question of the same chat (a subquery on `position`), not stored twice.

## What the code does

- `migrations/0003_ratings.sql`; `chats/store.py` (`Rating`, `RatedAnswer`, `rate`, `unrate`, `mark_sent_to_trace`, `get_answer_trace_id`, `rated_answers`, `Message.rating`).
- `scores.py` (`send_rating`, `remove_rating`); `api/app.py` (three routes), `api/schemas.py` (`RatingIn`, `RatingOut`, `MessageOut.rating`), `config.py` (`[api] rating_guide`).
- `chats/report.py` (`rating_lines`, `export_record`), `chats/command.py` (`run_ratings_command`), `cli.py` (`ratings`).
- `docs/rating-guide.md`; `ui/src/RatingBar.tsx`, `ui/src/AnswerFooter.tsx`, `ui/src/api.ts`, `ui/src/thread.ts` (the message id and rating ride in `metadata.custom`), `ui/src/styles.css`.
- Tests: Python 713 (24 new: `tests/test_ratings.py` has a fake Langfuse that records the calls, and the real throwaway Postgres for the store, the routes and the commands); UI 64 (12 new: `RatingBar.test.tsx`).

## Measured on this laptop

A real question through the browser with tracing on ("How long should I boil water to make it safe to drink?", `serve` on port 8011): answered in 1 min 00 s, 8 passages given, 5 cited. Then, in the browser:

- Thumbs down, a comment typed, **Save comment**, **How to rate**: the row in Postgres had `value -1`, the comment, `sent_to_trace t` and the trace id of the answer; the panel said "Rated thumbs down; sent to the trace".
- ClickHouse (the store of Langfuse; the REST read API does not exist in events-only mode) held one score `user-rating`, `BOOLEAN`, value 0, the comment, on the trace id of that answer. After a reload and a click on the chat the rating and the comment were back.
- Pressing the same thumb again removed the rating: `ratings` was empty, and a few seconds later the score was gone from Langfuse.
- `ratings export --rating down` gave one line with the question, the answer, 8 sources (5 with `cited: true`), the model, the keywords, the trace id and the comment.
- Timings (median of 10, local services): saving a rating 7.8 ms, posting the score 15.6 ms, deleting it 8.6 ms. With Langfuse's port closed, the call returned `False` in 3.9 ms (a refused connection is fast); a Langfuse that accepts the connection and then hangs would cost the 3 s timeout.

**One thing went wrong while measuring, and it is a limit of Langfuse's delete.** In my own probing I posted a score and deleted it a moment later (before Langfuse had stored it), and later deleted the same id again: both times the score stayed, although the call answered "deletion queued". A delete of a score that is already stored (the real use: Ihor presses the thumb again seconds or more after rating) worked every time I looked (in the browser check and in the first probe). The cause is not confirmed; I suspect the delete job runs before the post was ingested, and that a second delete of the same id is dropped as a duplicate. In practice: a thumb pressed twice within a second can leave a score on the trace although the rating is gone. I removed my two stray probe scores from Langfuse's database by hand.

The test chat of the check was deleted (its rating was removed first, so no stray score is left in Langfuse). The second server was a separate process on 8011; Ihor's own `serve` on 8000 was not touched, and it runs the old code until restarted (the new table is not used by it).

## What this does not do

- **No retry.** A score that Langfuse did not take stays unsent (`sent_to_trace false`) until the rating changes. The UI says so.
- **Deleting a chat does not delete its scores.** The ratings go with the chat (`CASCADE`), the score stays on the trace. Remove the rating first if you want the score gone.
- **A fast press-and-undo can leave a score** on the trace (see Measured): the database is right, the trace may keep a stale copy.
- **A thumbs-down is not turned into an eval question by code.** `ratings export --rating down` and the guide prepare it; the expected answer and sources are written by Claude and checked by Ihor (story 5.2), as a separate piece of work.
- No stars, no several dimensions, ratings of one person only (the epic's list of what is out).
- The guide is in English only; `docs/rating-guide.md` has no Ukrainian version.
- The rating is shown by the chat, but the Langfuse page itself was not opened (the sign-in is Ihor's); the score was read from Langfuse's own database.

## Check

The tests, Python and UI:

```bash
uv run pytest -q
```

```bash
cd ui && npm test
```

Rebuild the UI and start the server from the project root, with tracing (Langfuse: `docker compose --profile tracing up -d`). Restart `serve` so it has the new code; the migration `0003_ratings.sql` is applied when it starts:

```bash
(cd ui && npm run build)
```

```bash
KA_TRACING__ENABLED=true uv run knowledge_assistant serve
```

Open `http://127.0.0.1:8000/`, ask a question, then under the answer: press 👎 and write a comment in the box; press **Save comment**; press **How to rate** to read the guide. Reload the page, open the chat: the rating and the comment are there. Press 👎 again to take it back. See the same in the terminal:

```bash
uv run knowledge_assistant ratings list
```

```bash
uv run knowledge_assistant ratings export --rating down
```

To see the score in Langfuse, open the answer's trace (**Details**, **Open the trace in Langfuse**, login `local@localhost.localdomain` / `knowledge-assistant`) and look at its scores.

## Interview angle

**Q: Why collect user ratings when you have evals?** The eval set holds the failures you thought of. Real use finds the ones you did not. A rating with a reason is a cheap, labelled example of a real failure, and a thumbs-down answer, once its right answer is written, is a regression test taken from production.

**Q: Why one thumb and a comment instead of a five-star scale?** A star scale is noisy and hard to act on ("is 3 stars a failure?"). A binary signal with a reason maps to a decision: pass or fail, and what to fix. The comment is what makes the rating usable as eval material.

**Q: Where should a rating live, the database or the tracing tool?** In the database, the system of record; the trace gets a copy. The tracing tool may be off, down, or replaced; the rating must survive, and the chat must show it. Saving first and sending second, with the result stored, keeps that order.

**Q: How do you make a score update idempotent?** Give it an id you choose (`rating-<message id>`). The same id replaces the score, a different id adds one. The score of a removed rating is deleted by that id. Without your own id, every change would add a score and the trace would show several, possibly contradicting each other.

**Q: What if the tracing server is down when the user rates?** The rating must not fail: it is saved, the call to the tracing server has a short timeout and returns `False` instead of raising, and the UI says the score was not sent. Telemetry is a side effect, never a dependency.

**Q: Why is the guide a file and not a tooltip?** Consistency is the quality of a rating. A written definition that a person (or Claude, when it later writes eval questions from the comments) can read and a reviewer can change is part of the data pipeline. It lives in the repository next to the code and is served to the chat, so there is one copy.

**Q: How do you turn a thumbs-down into a test?** Export it with the question, the sources given and the comment; write the expected answer and the expected sources (here: Claude writes, Ihor checks, as for the first 25 questions); add the question file to `evals/questions/`; run `eval compare` against the baseline. The step from rating to test is human on purpose: a wrong expected answer is worse than no test.
