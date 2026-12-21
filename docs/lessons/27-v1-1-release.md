# Lesson 27: V1.1 release

Plan step 27. Story 9.5 (set up an online provider from the README) and the acceptance of epic 9.

By the end of this lesson V1.1 is closed the way V1 was: `check` knows about the Gemini key, the README says what an online
model sees and what Google may do with it, the full eval run on the default path has been done, every criterion of epic 9 has a verdict
with its evidence, and what V1.1 does not do is written down. The report is `docs/release/v1.1.md`; this lesson is how to read it and why it is written that way.

Numbers were measured on this laptop on 2026-12-19 (Apple M5 Pro, 48 GB, Colima, `ornith:35b` locally, judge Claude Sonnet, Gemini on the free tier).

## Theory in short

**A feature that adds a choice must prove the default did not move.** V1.1 added a second provider, but most people will keep the first. So the most
important number of the release is not a Gemini number: it is the full run on the local model, compared with the baseline. It passed, and the search was
identical for all 25 questions (the same keywords, the same 8 passages), so the whole provider layer changed nothing where nothing should change.
A sample of the questions (step 23) is a fine early signal and a bad release check, because it is a debt: this step paid it.

**A health check has three states for an optional part, not two.** Gemini is optional. "No key" is not a broken setup: the local model works
without it. So `check` says `ok` with a note that names the file to put the key in, while nothing uses Gemini, and `FAIL` with the same hint when `[llm]`
asks for Gemini. A key that Google *refuses* is always a `FAIL`, because someone put it there on purpose. And no internet is a note, not a failure,
unless the provider is needed: the assistant must start offline.

**Say what leaves the laptop, in plain words, where the reader decides.** The README says what is sent (the question, the found passages, the keywords
request), what is not (books as files, chats), what Google may do on the free tier (use it to improve its products; people may read it), that terms change
(read on 2026-12-18, with a link to the current ones), and how to turn it on. A privacy note that has no date and no link is a claim; with them it is a reference.

**A result that depends on a quota is dated.** Free tiers change by day and by model. The larger Gemini models gave `429` to every call on 2026-12-18;
on 2026-12-19 `gemini-3-flash-preview` answered 20 of 25 questions and then refused again. Both facts go into the report with their dates, and neither is "the model is bad".

**What we decided.** (1) The release checks are the same commands as any later change: `pytest`, `npm test`, `check`, `eval run`, `eval compare`.
(2) No-key and no-network are `ok` with a note for an optional provider. (3) The default stays the local model; the tag `v1.1.0` is proposed, not made.

## Theory in detail

### Regression guard: the default path

When a change adds an option, there are two questions. "Does the new option work?" has its own steps (24 to 26). "Does everything that
did not change still work the same?" is answered by running the *old* path after the *new* code. Here the old path is `ornith:35b` through Ollama, and
the instrument is the gated eval run of lesson 13. Because the search runs before the model and is deterministic, the cleanest evidence is not the
averages but the identity of the inputs: for each of the 25 questions the keywords and the 8 passages were the same as in the baseline and in the V1 release run.
What can still move is the answer model's own noise: correctness moved by one question worse and three better, faithfulness by one and four (the V1 run: three and
three, three and four). That is the size of the noise, so a change must be larger than that to count.

### Optional dependencies in a health check

A check has to answer "can I do the thing I was asked to do?", not "is everything in the world installed?". The checks for Qdrant, Kiwix, Postgres, Ollama and
the model files are required: without them nothing answers. The Gemini check is required only if a role (`[llm] provider`, or the keywords provider) is set to
Gemini. The rule in code is one line: `needed = "gemini" in (llm.provider, llm.keywords_provider_name)`. Three questions follow:

| Situation | Gemini not needed | Gemini needed |
| --- | --- | --- |
| no key | `ok`, says the online model is off and where the key goes | `FAIL`, with the hint |
| key accepted (`GET /models` answers 200) | `ok`, names the number of models | `ok` if Google lists the configured model, else `FAIL` naming it |
| key refused (400, 401, 403) | `FAIL` | `FAIL` |
| Google unreachable or answers 5xx | `ok`, "the key is not verified" | `FAIL` |

A refused key is a failure even when optional because it means a person set it up and it is wrong. The call used is the cheap `GET /models`, which does not spend
the quota of any model; so the check proves the key, not that a particular model has free quota (a model with `limit: 0` is in the list and fails at the first
question, lesson 25). The key is sent only in the `Authorization` header and never appears in the result; a test asserts it for every outcome.

An `ok` line prints no hint, so the optional-note puts the way to fix it in the line itself ("put a key in secrets.toml: see the README"). A failed line prints its hint under it.

### What to tell the reader about someone else's terms

Terms are a source that changes under you. The README states four things and dates them: what the free tier lets Google do with the content, that people
may read it, that some regions may use paid services only, and a request not to send confidential content on the free tier. Each is read from Google's page
(read on 2026-12-18), and the README says "read the current ones before you turn this on" with the link. It does not decide for the reader; it does not
assume the reader's region or books (Ihor's own situation was never stated, so it is not guessed).

### Carrying a debt to the end

Three debts came into this step: the full run on the default path (from step 23), the `check` for the key (from step 25), and the two larger Gemini models
(from step 26). A plan row with "done" hides a debt unless the handoff names it; this one did, and so step 27 could pay it or list it. The first two are paid.
The third was tried again after the daily quota reset and still did not finish: see "Measured"; it stays on the list.

### The tag

A tag names the commit the numbers were measured on. It is a public statement, so it is Ihor's to make: the step proposes `v1.1.0` and does not create it,
and criterion 9.5.3 ("tagged `v1.1.0`") stays "partly met" until he does. Both the gate and the tag are named in the story, but only one of them is the code's.

## What was done

- **Code:** `check_gemini` in `src/knowledge_assistant/checks.py`, placed after `ollama` in `run_checks` (ten checks now). It sends `GET {base_url}/models` with the key (10 s), and
  turns the answer into the four situations above; when a role uses Gemini, the configured model must be in Google's list, as the Ollama check does for its models (added in the acceptance review). `/api/health` uses the same `run_checks`, so the page's health shows it too. Seven tests (nine cases) in `tests/test_checks.py`
  with a fake server, and the existing "every check" test now allows Gemini to be `ok` without a key.
- **README:** a new section "Online models (optional)": what leaves the laptop, what Google may do (with the date and the link to the terms), how to get and put a key, what the free
  tier allows; the status paragraph, the `check` line and the plan counts say V1.1.
- **The full eval run** `v1-1-release` on the default path, and `eval compare baseline v1-1-release`.
- **The acceptance report** `docs/release/v1.1.md`: the release checks, the eval numbers, the 22 criteria of epic 9 with their verdicts, the limitations, what could come next, a retro.
- **The statuses:** step 27 `done` in the plan (repository and Claude Docs), epic 9 and its stories (9.1 and 9.5 ticked), the product table, the ADR, the handoff and `CLAUDE.md` describe V1.1 as released.
- **Proposed, not done in the step:** the tag `v1.1.0`. Ihor made it on 2026-12-21 on the step's commit, and 9.5.3 became met.

## Measured on this laptop

- `uv run pytest -q`: 812 passed, none skipped, 30 s. `cd ui && npm test`: 93 passed.
- `check`: ten `ok`; the `gemini` line said the key was accepted and 75 models were listed. With `KA_GEMINI__BASE_URL` pointing at a closed port the line stayed `ok`
  ("the key is not verified"), and `ask` answered from the local model in 47.9 s (`--top 4`).
- `eval run --name v1-1-release`: 25 answered and graded in 39 minutes (answers 20.5, grading 18). **Gate PASSED.** hit@8 0.76, hit@20 0.86, facts@8 0.65, MRR 0.45, correctness 0.65,
  faithfulness 0.96 (6 unsupported claims of 130), relevance 1.00, refusal 1.00, planted 3 of 3, language 1.00, citations 1.00. An answer: median 41.8 s, P95 64.2 s, longest 75.0 s.
- **The search repeated exactly** for the third time: 25 of 25 questions with the same keywords and the same 8 passages as the baseline and as `v1-release`.
- **The larger Gemini models, tried again after the quota reset** (15 s between requests): `gemini-3-flash-preview` answered 20 of 25 (9 kept from the day before, 11 new), then Google refused q21, q22 and q23 with 429 and the run stopped
  on quota. Grading was slow that evening (13 of 20 answers graded in about two hours) and was stopped, so no scores are reported; the run goes on with the same `--name`. `gemini-3.8-flash` was not retried. The debt is therefore **not paid**: it is listed.

## What this does not do

- **It does not follow the README again on a clean copy.** The setup steps did not change; the section and the `check` line did. Not repeated.
- **It does not prove "no network" with the network off.** The Gemini address was made unreachable instead; to our code that is the same, but it is not the same experiment.
- **It does not check that a model has free quota**, only that the key is accepted.
- **It does not make the tag.** Ihor does.
- **One run on the default path.** With 25 questions a rate moves by about 16 points between runs; "gate passed" means "not worse beyond the noise".
- **It does not say what Google does with the data.** It says what the terms said on 2026-12-18; Google can change them.

## Check

The tests, Python and UI:

```bash
uv run pytest -q
```

```bash
cd ui && npm test
```

The setup check; the `gemini` line must say the key was accepted (or that the online model is off, if you have no key):

```bash
uv run knowledge_assistant check
```

See the optional state with a key that does not exist, without touching your `secrets.toml` (the environment variable wins over the file):

```bash
KA_GEMINI__API_KEY=not-a-real-key uv run knowledge_assistant check
```

That line must say that Google refused the key (403 or 400) and name `secrets.toml`; it never prints the key. Compare the saved release run with the baseline (no new answers, about a second):

```bash
uv run knowledge_assistant eval compare baseline v1-1-release
```

Then read `docs/release/v1.1.md` from the top: the criteria of epic 9, one by one.

## Interview angle

**Q: You added a second model provider. How do you know the first one still works the same?**
A: A full gated eval run on the old path after the new code, compared with the saved baseline. The strongest evidence is not the averages but the inputs: for all 25 questions
the keywords and the 8 passages were identical to the baseline, so the retrieval is unchanged by construction, and the answer metrics moved only within the run-to-run noise measured before
(three questions each way). A sample would have shown the same direction, but a sample is a debt, not a check.

**Q: A health check for an optional dependency: failure or warning?**
A: It depends on whether anything uses it. If no role is configured for the provider, "no key" or "no internet" is a note and the check passes, because the system is fine without it.
If the configuration names it, the same problem fails with a hint. A credential the user supplied that the provider refuses is always a failure.

**Q: What do you tell users about a free hosted API?**
A: What is sent, what is not, what the provider may do with it on the free tier (train, human review), that the terms change and when you last read them, a link to the
current ones, and that the safe default is local. The data cost is the price of "free", and the user should see it before the first key is created, not after.

**Q: The larger models were refused on the free tier. Is that a result?**
A: It is a result about the free tier on that day, not about the model. Report it with the date, the status codes and what resets it, mark the run incomplete, keep the resumable run
and try again after the reset; do not rank the model on the questions it answered, and do not drop it from the report.

**Q: Why not tag the release yourself?**
A: A tag is a public statement about a commit, and the owner of the project makes it. The release step prepares everything the tag needs (the report, the numbers, the statuses) and names the commit.
