# Lesson 22: V1 release

Plan step 22. All stories (the acceptance pass), story 6.5 (the gate) and story 8.1 ("checked before each release").

By the end of this lesson V1 is closed: every acceptance criterion of every story has been looked at against evidence
and marked met, partly met or not met; the whole test suite, `check` and a full eval run against the baseline have
been run and their numbers written down as they came out; and what V1 does not do is listed, with what a V2 could be.
The report itself is `docs/release/v1.md`; this lesson is how to read it and why it is written that way.

Numbers were measured on this laptop on 2026-12-15 (Apple M5 Pro, 48 GB, Colima, `ornith:35b`, judge Claude Sonnet).

## Theory in short

**A release is a decision, not a build.** The code of V1 was finished at step 21. What step 22 adds is a statement that can
be checked later: "this version, at this commit, does these things, measured like this, and does not do those things".
Without that statement "V1" is just the latest commit.

**Verification and acceptance are different questions.** Verification asks "did we build it right?": the tests, the type
of every function, the code review. Acceptance asks "did we build the right thing?": does what the product document promised hold
when the whole system runs on real data? Tests pass on fakes; acceptance needs the real books, the real Wikipedia, the real model.
So an acceptance pass reads the stories, not the code.

**Every criterion gets one of three verdicts, with its evidence.** *Met* (and where it was shown: a lesson, a test, a measured run),
*partly met* (what holds and what does not), *not met* (and why). A criterion is never silently dropped and never rounded up:
"the target was 90%, we measured 76%" is a result, and the most useful one in the report.

**Read results honestly.** Three rules from the eval lessons apply to the release numbers. (1) **Noise**: 25 questions give
about ±16 points on a rate (lesson 12), so one run is a range, not a point; a change smaller than that is not a change.
(2) **Compare runs, not memories**: the release run is gated against the saved baseline with the same judge (lesson 13), and the
gate decides, not a feeling. (3) **Read the answers, not only the totals**: a metric can move because the system changed, because
the judge or a code check was wrong, or by chance; only the answers tell which.

**Known limitations are part of the product.** A list of what does not work, written by the people who built it, is worth more
to the next person (or the next version) than any number. It is also what an interviewer asks about: "what would you do next?"

**What we decided.** (1) The release check is the same commands any later change uses: `pytest`, `npm test`, `check`, `eval run`
and `eval compare baseline <run>`. No special release script. (2) The release run is **not** accepted as the new baseline
automatically; that is Ihor's choice, as for every run (story 6.5). (3) The tag is proposed, not made: a tag is a public statement,
so Ihor makes it.

## Theory in detail

### Definition of done for a version

A step was done when its check passed and Ihor confirmed it. A version is done when four things hold together:

1. **The whole suite passes** on the release commit (Python and UI), not only the tests of the last step.
2. **The setup works** (`check` all `ok`) and the README was followed on a clean copy recently enough that nothing in the setup
   path changed since (story 8.1 says "checked before each release").
3. **The quality is measured** by a full eval run on the release code, and gated against the baseline.
4. **The acceptance pass** maps every criterion to a verdict and evidence, and the gaps are written down.

Points 1 to 3 are commands; point 4 is reading. That is why acceptance takes judgment and is assigned to the stronger model in
this project (`CLAUDE.md`: eval design and review on Opus).

### Acceptance against the stories

The stories were written before the code (the product phase), each with its acceptance criteria as checkboxes. During the
steps, each lesson named the stories it served and showed its part working. The release pass goes the other way: from each criterion
back to the evidence. Three things come out of doing it this way.

- **Criteria that no step owned.** A story served by several steps can have a criterion that each step thought another one covered.
  Story 1.5 is the example here: `books --dry-run` lists the files that can be read and the skipped ones, `index` prints each book as
  it goes, but no command lists what *is in the index* with its passage count and the date it was indexed.
- **Targets that the system does not reach.** Stories 6.2 and 6.3 set targets (90%+ of the hand-found sources found; 0 made-up claims).
  The metrics exist and are measured; the targets are not reached. Where the target is one part of a criterion (6.3: "faithfulness; target 0")
  that is "partly met": the capability is there, the quality is not. Where the criterion *is* the target (6.2: "90%+"), it is "not met".
- **Deliberate changes.** Some criteria were changed by a later decision with a reason (tracing is opt-in, a compose profile, because
  it takes 2.2 GiB next to the model: ADR 0011 and lesson 14). These are written as "partly met, by decision", with the decision named,
  so that nobody later reads them as forgotten.

### Reading the release run

The release run uses the same 25 questions, the same judge and the same settings as the baseline, on the release code. Its report
has two parts that answer different questions:

- **The gate** answers "did quality go down?". It is a sign test per gated metric (worse minus better at least 2 and at least twice the
  square root of the questions that changed) plus the hard rule that no `no_answer` question gets an invented answer. A passed gate does
  not say the system is good; it says it is not measurably worse than the baseline.
- **The totals** answer "how good is it?", with the noise of 25 questions. They are the numbers for the CV, and they should be quoted
  with their set size: "hit@8 0.76 on a 25-question hand-built set" is honest; "76% retrieval accuracy" is not.

Two runs of the same code and settings need not give the same numbers: the model samples, the keywords call could choose other words,
and Kiwix would then return other articles. The difference between the baseline and the release run on the *same search and prompt* is a direct look at
that noise, which is a measurement worth having before any V2 change. (Here the search turned out to be repeatable: see "Measured".)

### Known limitations: where they come from

A limitation is something the system does today that a user would notice. Each one in the report names where it was found (the lesson
or step) so that a V2 can start from the evidence. They fall into three kinds:

- **Speed**: `ornith:35b` reads the prompt at about 870 tokens a second and writes about 42 (L15); with its thinking, an answer takes 47 s (median).
- **Search quality**: the hand-found source is often not in the eight passages the model reads; Kiwix's keyword search misses articles;
  there is no minimum reranker score; copies of the same article in two ZIM files.
- **What a metric does not prove**: a `[n]` mark proves that a passage was named, not that it supports the claim; that is what the
  faithfulness judge is for, and the judge itself was checked on only 19 hand-graded cases.

### Versioning and the tag

A git tag names a commit forever; a release tag such as `v1.0.0` (the plan calls it `v1.0`) follows semantic versioning (MAJOR.MINOR.PATCH): a new MAJOR breaks what
users relied on, a MINOR adds without breaking, a PATCH only fixes. For a personal project the value of the tag is the anchor: "the numbers
in `docs/release/v1.md` were measured at `v1.0.0`". An annotated tag (`git tag -a`) also keeps who made it, when, and a message. Pushing
a tag publishes it; deleting a published tag is possible but confuses anyone who fetched it, which is why the tag is Ihor's to make.

### The retro

A retrospective asks three questions of the whole project: what worked, what did not, what to change next time. It is not a list of
features. It is written once, at the end, from the handoff's findings (which recorded each surprise when it happened), not from memory.

## What was done

No code changed in this step. It ran the release checks, read every story against the evidence and wrote down the result.

- `docs/release/v1.md`: the acceptance report. The release checks, the eval run against the baseline with how to read it, the numbers for the CV,
  every one of the 107 acceptance criteria with its verdict and evidence, the known limitations and what a V2 could be.
- The statuses: step 22 `done` in the plan (repository and Claude Docs), the epics and the product table say what V1 delivered, the README and the
  handoff describe V1 as released.
- A tag on the release commit is proposed to Ihor; it is his to make.
- A retro of the whole project, at the end of the report.

## Measured on this laptop

- `uv run pytest -q`: 734 passed, none skipped, 31 s. `cd ui && npm test`: 64 passed.
- `check`: nine `ok` (tracing is off in the settings, so its check does not run).
- The README's setup path: followed on a clean copy in step 21, the same day; the commits since changed only `README.md` (a memory section)
  and `docs/handoff.md`, so it was not repeated.
- `eval run --name v1-release`: 25 answered and graded in 41 minutes (answers 20.7 min, grading about 20). **Gate PASSED** against the baseline.
  hit@8 0.76, hit@20 0.86, MRR 0.45, facts@8 0.65, correctness 0.64, faithfulness 0.94 (13 unsupported claims of 129), relevance 1.00,
  refusal 1.00, partial 1.00, planted 3 of 3, language 1.00, citations 1.00.
- **The search repeated exactly**: the same keywords and the same 8 passages for all 25 questions as in the baseline run of the evening before (2026-12-14, 20:36).
  So the search numbers are equal to the second decimal, and the movements of the answer metrics (correctness +0.02, faithfulness -0.01,
  unsupported claims 7 to 13, planted 2 to 3 of 3) are the noise of the answer model alone. This is the first direct measurement of it.
- Search time without the LLM: P50 5.3 s, P95 8.0 s (the limit is 15 s). A whole answer: P50 47.3 s, P95 85.1 s, max 99.0 s.
- The acceptance pass: 107 criteria in 35 stories, **93 met, 12 partly met, 2 not met** (the 90% search target of story 6.2, and the observability
  trade-offs that lesson 14 left out, story 7.5). The partly-met list is in the report; one of them (tracing not starting with the stack) is a decision, not a gap.
- Found while reading the stories: story 7.5 asked for parts of the observability lesson that lesson 14 does not have (GenAI semantic conventions,
  what not to record, sampling, LangSmith and Helicone with links). No earlier step had noticed, because each step checked its own part.

## What this does not do

- **It does not fix anything it found.** A release records where the product stands; fixing the search or the lesson gaps is V2 work,
  and each fix needs its own gated run.
- **One release run.** Its answer metrics have the noise shown above; a second run would narrow it, at 41 minutes a run.
- **The release run was not accepted as the baseline.** The baseline stays `m-ornith-35b` unless Ihor accepts `v1-release` (`eval accept v1-release`).
  The two are equal in search and within the noise in answers.
- **Some criteria rest on earlier lessons**, not on a check repeated today (the Stop timing of L17, the power cut of L21). They are cited, not re-run.
- **The clean-copy run was not repeated** (see above), and Langfuse's dashboards were not opened.

## Check

The tests, Python and UI:

```bash
uv run pytest -q
```

```bash
cd ui && npm test
```

Every line must say `ok`:

```bash
uv run knowledge_assistant check
```

The release run is already saved in `evals/runs/v1-release/`; to compare it with the baseline again (no new answers, about a second):

```bash
uv run knowledge_assistant eval compare baseline v1-release
```

To repeat the whole run (about 21 minutes of answers and 20 of grading; a stopped run goes on with the same name):

```bash
uv run knowledge_assistant eval run --name v1-release-2
```

Then read `docs/release/v1.md` from the top: every **partly** and **not met** line should name what holds, what does not, and where it was found.

## Interview angle

**Q: What is the difference between verification and acceptance?** Verification checks that the system was built as designed (tests,
reviews, types); acceptance checks that it does what the user needed, on real data, against the requirements written before the code.
A project can pass all its tests and fail acceptance: here every test passed while the search target of 90% was missed.

**Q: How did you decide V1 was ready to release?** A definition of done with four parts: the whole suite green on the release commit, the
setup check green and the README followed on a clean copy, a full eval run gated against the baseline, and an acceptance pass that maps every
criterion of every story to met, partly met or not met with the evidence. Shipping with known gaps is fine; shipping with unknown ones is not.

**Q: Your target was 90% retrieval and you got less. Why release?** Because the target was for the product, and the release is a record of where
it stands. The gap is measured, explained (the reranker prefers Wikipedia passages, Kiwix's keyword search misses articles) and it is the first
item of V2. Every change from here is gated against this baseline, so the number can only go up or be noticed going down.

**Q: How do you report eval numbers honestly?** With the set size and the noise (25 questions: about ±16 points on a rate), the judge and its own
measured agreement with hand grades, the date and the code, and the per-question table next to the totals. And by saying which targets were missed.

**Q: Two runs of the same code gave different numbers. Is your eval broken?** No: the model samples, so the same passages give a different answer.
Here the search repeated exactly (the same 8 passages for all 25 questions), and the answer metrics still moved: 3 questions worse and 3 better on
correctness, 7 against 13 unsupported claims. That is the run-to-run noise, and it is the reason the gate is a sign test over questions with a
threshold, not a comparison of two averages.

**Q: What would you do next?** Fix the search first, because it is the measured bottleneck: keep more book passages in the eight the model reads
(or let the model read more), a minimum reranker score tuned on the eval set, preferring one copy of an article. Then grow the question set
toward 100, so that smaller changes can be seen. Speed (streaming the answer) and the rating loop come after, because they do not change
whether an answer is right.

**Q: Why tag a release?** A tag names the commit the numbers were measured on, so that "V1 had hit@8 0.76" can be checked and reproduced later.
An annotated tag keeps who, when and why.
