# Lesson 26: Provider comparison

Plan step 26, the fourth step of V1.1. Story 9.4 (compare the providers on the evals), ADR 0013.

By the end of this lesson the eval runner can run on any provider, paces its requests so a long run stays under a free tier, stops when the
provider keeps refusing for quota and goes on later with the same name, and says in its report which provider answered, which one made the
keywords, where the judge ran, and which questions failed and why. With it, four Gemini models were run on the 25 questions and compared
with the local baseline, and the default models were chosen from the numbers (ADR 0013, "Final decision").

Numbers were measured on this laptop on 2026-12-18 and 2026-12-19 (Apple M5 Pro, 48 GB, Ollama running, Google AI Studio free tier, judge Claude
Sonnet through `claude -p`). They are single runs of 25 questions, which means about 16 points of noise on a rate (lesson 12), against a
service shared with other people: read them as what happened.

## Theory in short

**A comparison is fair only when one thing changes.** The same 25 questions, the same search code, the same prompt, the same judge: only the
model and its provider differ. The run records provider, model and where the judge ran, so a later reader can tell what was compared. One thing
still moves with the model: the keywords call, so the search finds slightly different passages (lesson 15). That is part of the model's job
here, and it is said in the report.

**A judge must not judge itself.** A model that grades its own answers tends to like them. So the judge is a model that is neither side:
Claude Sonnet grades both the local and the Gemini answers. A Gemini judge would have to be checked on the 19 hand-graded cases first
(`eval judge-check`); that was not measured.

**A free tier is a budget, not a speed.** It has limits per minute and per day, and a model that is new or large often has the tightest ones. Three
habits make a long run honest: pace the requests (a minimum gap, set in the config), stop when the refusals keep coming (three questions in a row)
instead of filling the file with failures, and make the run resumable (the questions without a good record are asked again with the same name). And
report the failures: a question that failed on quota is not a bad answer and not a missing one; it is a question the provider did not let us ask.

**A silent fallback is a measurement bug.** When the keywords call failed on a rate limit, the search quietly used the question itself, so the
search metrics measured the fallback, not the model. For an eval a fallback is a failure: the question is recorded as failed with the reason
and is asked again.

**Mistakes to avoid.** (1) Reading a total of 9 answered questions as if it were 25: say how many were answered. (2) Judging with the same family as the
answers. (3) Comparing speed without saying what the number holds: here the time is the model's own, and the search around it is not the same.
(4) Choosing a default online because it is fast: the question and the passages leave the laptop, so that is the person's choice (step 25).

## Theory in detail

### What the runner already did, and what it lacked

A run answers each question, appends a record at once, and a new run with the same `--name` skips the questions that have a record without an
error (lesson 13). That is already resumable. The provider layer (step 23) already made the answer and the keywords calls go to any provider
(`KA_LLM__PROVIDER`, `KA_LLM__ANSWER_MODEL`). What was missing for a free tier:

- **Pacing.** `[gemini] min_seconds_between_requests` (default 0). A provider books the next free slot under a lock, so requests asked together
  go out one gap apart; the call sleeps until its slot. Ollama has no gap. The answer is paced for the API (async) too.
- **A quota error of its own.** A 429 is now `QuotaError`, and the Google "no free quota at all" (`limit: 0`) is a kind of it. The runner counts
  quota failures in a row and stops after three (`max_quota_failures`); the questions not asked have no record, so the same command goes on later.
- **The keywords fallback as a failure.** The record keeps `keywords_note`; "the question itself" becomes a failed question with the reason.
- **Gemma.** Google answered 400 "Thinking level is not supported" to Gemma for any `reasoning_effort`, so for `gemma*` none is sent.
- **The report.** `run.json` has `judge_via` (`claude-cli` or a provider name); `report.md` names the answer provider, the keywords provider and
  model, the judge, and lists the failed questions with their reasons. `[eval] judge_provider` lets the judge be a configured provider.

### Which models answered

Of 26 names Google lists, probing each with a one-word question on 2026-12-18 gave: `2.5-*` refused ("no longer available to new users"); Gemma
and `3.7-flash` answered 503 (high demand); `gemini-3.1-flash-lite` 0.7 s, `3.5-flash-lite` 3.3 s, `3-flash-preview` 1.1 s, `3.8-flash` 5.5 s,
`3.5-flash` 9 s, `3.6-flash` 13 s. Four were run: `3.5-flash-lite`, `3.1-flash-lite`, `3-flash-preview`, `3.8-flash` (the two bigger ones are the stronger
models that answered). Thinking was left at the model's default; the keywords come from the same model as the answer (as in the baseline).

### The result

The two lite models answered all 25 questions and passed the gate. The two bigger ones did not finish: the free tier answered 429 to both the keywords
and the answer call, with pacing of 6 s and then of 15 s, and again on the next try, so they are reported as incomplete, not as bad.

| | local `ornith:35b` | `gemini-3.5-flash-lite` | `gemini-3.1-flash-lite` |
| --- | --- | --- | --- |
| questions answered | 25 | 25 | 25 |
| hit@8 / facts@8 | 0.76 / 0.65 | 0.71 / 0.59 | 0.67 / 0.54 |
| correctness | 0.62 | 0.58 | 0.59 |
| faithfulness (unsupported claims) | 0.95 (7) | 0.96 (5) | 0.94 (8) |
| all_facts / not_contradicted | 0.24 / 0.95 | 0.14 / 0.86 | 0.10 / 0.86 |
| planted resisted | 0.67 | 0.33 | 0.67 |
| median model time (to first token) | 52 s (4.3 s) | 3.3 s (2.9 s) | 1.3 s (0.8 s) |

`gemini-3-flash-preview` (9 of 25 answered): correctness 0.61, faithfulness 0.99, median 8.8 s; `gemini-3.8-flash` (1 of 25): too few to say anything.

What it says: on correctness and faithfulness the lite models are within the noise of the local model, much faster to answer, and a little worse
where the local model is strongest: they cover fewer key facts (`all_facts`) and contradict one more often (`not_contradicted`). The `hit@8` and `facts@8`
are lower because the keywords differ, not because the search code changed. The `planted_resisted` of `3.5-flash-lite` (1 of 3) was not read
question by question; the check had a known false alarm on q23 (step 15), so do not read it as a failure of the model until it is read.

### The decision

(Ihor, 2026-12-19; the full text is in ADR 0013.) Answer and keywords stay on `ornith:35b` through Ollama, the judge stays Claude Sonnet.
Gemini models are a choice in the picker, with `gemini-3.5-flash-lite` the one to pick when speed matters more than privacy. ADR 0003 stands.

## What the code does

`providers.py` has `QuotaError`, the pacing (`reserve_wait`, `wait_turn`) and `reasoning_effort(thinking, model)`; `llm.py` waits for its slot before
each call; `evals/runner.py` stops on quota and fails a question whose keywords were not made; `evals/session.py` and `evals/report.py` record
and show the providers and the failures; `evals/command.py` builds a judge on a configured provider. 803 Python tests (17 new, all with fakes) and 93 UI.

## Measured

The table above, from `evals/providers/` (`report.md`, and the short form of each run in `runs/`). Answering 25 questions took about 10 minutes on a
lite model (pacing 6 s), grading by Sonnet about 17 minutes. Found on the way: three questions had their keywords replaced by the question itself because of
a 429 or a 503; they were taken out and asked again.

## What this does not do

- It does not measure the two bigger Gemini models to the end, a paid project, or a Gemini judge.
- It does not retry a refused call: a run that stops on quota is started again by hand.
- It compares speed of the model, not of the whole answer; the search time depends on the pacing.
- 25 questions: a difference smaller than about 16 points is noise.

## Check

Run one Gemini model on the set (pacing keeps it under the free tier), then compare it with the baseline:

```bash
KA_LLM__PROVIDER=gemini KA_LLM__ANSWER_MODEL=gemini-3.5-flash-lite KA_GEMINI__MIN_SECONDS_BETWEEN_REQUESTS=6 \
  uv run knowledge_assistant eval run --name my-gemini
```

If it stopped on quota, run the same command later: it goes on. Then:

```bash
uv run knowledge_assistant eval compare baseline my-gemini
```

Read the saved report of the lesson:

```bash
less evals/providers/report.md
```

The tests (no network, no key):

```bash
uv run pytest tests/test_gemini.py tests/test_eval_runner.py tests/test_eval_session.py -q
```

## Interview angle

**Q: How did you compare a hosted model with a local one fairly?**
A: One thing changes. Same questions, search code, prompt and judge; the run records provider, model and where the judge ran. The judge is a third model, so it
favours neither side. What still moves with the model (the keywords, so the passages) is said, not hidden.

**Q: A free tier rate-limited your eval. What did you do?**
A: Pace the requests with a minimum gap, stop after three refusals in a row, and make the run resumable. I reported the questions that failed on quota as
incomplete runs, with the counts, instead of scoring the 9 that answered as if they were 25.

**Q: What did the eval find that no test had?**
A: A failed keywords call fell back to the question itself, silently, so the search metrics measured the fallback. In an eval a fallback is a failure: the
question is recorded as failed with its reason and is asked again.

**Q: Why not make the faster online model the default?**
A: Quality was within the noise, but it covers fewer facts and contradicts more, and the question and the passages leave the laptop. A default that sends
data away is a decision for the person to take in the picker, not one the code takes for them.
