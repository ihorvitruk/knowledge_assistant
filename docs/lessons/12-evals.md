# Lesson 12: Evals

Plan step 12. Stories 6.6 (understand evals well enough for an interview) and 6.1 (build the reference set).

This lesson has no new command. It has two outputs: the theory of evals, which the next step turns into code, and the
**reference set**: 25 questions in `evals/questions/`, each with the sources that a search by hand found and the facts a right answer holds.
Step 13 builds `knowledge_assistant eval`, which runs the assistant on the set and scores it.

The set was built on 2026-12-14 against the 21 books in `library/books/` and the ZIM files in `library/zim/`.

## Theory in short

What is done here and what for. The details follow in the next part.

**The problem.** After step 11 the assistant answers. Is it good? Five questions asked by hand looked right, but that is a feeling, not a measure.
A change to the prompt, the model or the search can fix one answer and break three others, and nobody would see it.
An LLM system is not checked like ordinary code: the same input may give a different output, and "right" is a matter of degree.

**An eval** is a repeatable measurement of the system on a fixed set of cases. It is made of four parts:

1. a **dataset**: the inputs, and for each, what a good output looks like (the *reference*);
2. a **task**: the system run on each input (here: search, then answer);
3. **scorers**: functions that compare the output with the reference, or judge it alone, and give a number;
4. a **report**: the numbers per case and in total, with the settings of the run, so that two runs can be compared.

**What we measure in a RAG system.** Two stages, measured apart, so a bad answer can be traced to its cause:
- the **search**: did the right passages come back? (hit@k, recall@k, MRR, nDCG);
- the **answer**: is every claim backed by a cited passage (*faithfulness*), does it answer the question (*relevance*),
  does it hold the facts of the reference (*correctness*), does it refuse when it should?

**Who scores.** Three kinds of scorer, from cheapest to most expensive: **code** (exact checks: a citation points to a real passage, the answer is in the right language,
the passage of the reference is in the top 8), an **LLM as a judge** (a strong model reads the answer and the passages and grades them; good for meaning, which code cannot see),
and a **human** (the most trusted, the slowest; used to build the reference and to check the judge).

**Offline and online.** Offline evals run on a fixed set before a change ships; online evals score real traffic after (user feedback, a judge on a sample of real answers).
This project is offline only: one user, no traffic.

**A regression gate** turns an eval into a rule: a change that scores worse than the accepted baseline, beyond the noise of the set, is stopped (story 6.5).

**The traps.** A judge model has biases (it prefers long answers, its own style, the first of two options), so it must itself be checked against human grades.
A small set is noisy: with 25 questions one question is 4 points, so a difference of 5 points can be chance. A test question that leaks into the prompt or into tuning makes the score lie.
And a metric can rise while the answers get worse: a model that refuses everything has no made-up claims.

**What we built.** 25 questions in 6 languages, of six types (one source, both sources, partly answerable, "I don't know", sources that disagree, a planted instruction),
with 36 sources found by hand (17 book pages and 19 articles), one TOML file per question, so that Git shows every change.

**Mistakes to avoid:** judging a system by a few hand-picked examples; using the system itself to build its own reference; a single number for the whole system;
trusting a judge that was never checked; comparing two runs without knowing the noise; reading a higher score as "better" without looking at the answers that changed.

## Theory in detail

### Why an LLM system needs evals

Ordinary code is tested with assertions: input, expected output, equal or not. An LLM system breaks this in three ways.
Its output varies from run to run (sampling), even at temperature 0 when the engine or the prompt changes slightly.
Its output is free text, so "equal" is the wrong test: two different sentences can both be right.
And its quality is spread over many inputs: a prompt change that helps questions about water may hurt questions in German.

So instead of a pass/fail test for one input, we measure a **rate over a set**: "92% of the reference passages were in the top 8", "0 of 25 answers had a made-up claim".
The set is fixed, so two runs are comparable. This is what lets every later step (a faster engine in step 15, a smaller prompt, another model) be judged by numbers, not by feel.
ADR 0003 already says the answer model is chosen by the eval: the smallest model that passes it.

### The four parts of an eval

**The dataset.** Inputs with references. The reference can be a full expected answer, a list of key facts, the IDs of the documents that hold the answer, or nothing
(when the scorer judges the output alone). Good datasets are *representative* (like the real questions), *diverse* (cover the kinds of question and the failure modes), and *labelled carefully*
(a wrong reference punishes a right answer). They grow over time: every bug found in use becomes a new case.

**The task.** The part of the system under test. It can be the whole pipeline or one stage. Running stages apart is useful: the search can be scored in seconds without the 90-second answer.

**Scorers.** Each gives one number per case. They are of three kinds (below), and a run uses several.

**The report.** Per case and in total, with everything needed to reproduce the run: date, model, prompt version, search settings, the set's version (its Git commit), time and tokens.
Two reports side by side, per question, show *which* questions changed, which matters more than the total.

### Kinds of evals

**Offline and online.** *Offline*: a fixed set, run before a change; cheap to repeat, comparable, but only as good as the set. *Online*: on real use, after release: thumbs up and down,
a judge model on a sample of real answers, A/B tests between two versions. Online evals find the questions the set did not think of; offline evals stop regressions before users see them.
Teams use both, and feed the failures from online into the offline set.

**With a reference and without.** *Reference-based* scorers compare with a known right output (correctness against key facts, hit@k against the hand-found sources).
*Reference-free* scorers judge the output alone or against the passages it was given (faithfulness: is each claim in the passages? relevance: does it answer the question?). Reference-free scoring needs no labels, so it works
online too; reference-based scoring catches an answer that is faithful to the wrong passage.

### Search metrics

For each question there are *relevant* documents (here: the sources found by hand) and the search returns a ranked list. Let k be the cut-off (here 8, the passages the model sees).

- **hit@k** (also called success@k): 1 if at least one relevant document is in the top k, else 0; averaged over questions. The simplest and most readable: "for 90% of questions, the model saw at least one right passage".
- **recall@k**: the share of the relevant documents that are in the top k. For a question whose answer needs two documents, finding one is a recall of 0.5.
  Our `both_sources` questions need this: hit@k would count them as found when half the answer is missing. In this project it is measured as *fact coverage*: every key fact held by at least one found source.
- **precision@k**: the share of the top k that is relevant. Less useful here: 8 passages with one good one can still give a good answer.
- **MRR** (mean reciprocal rank): for each question, 1 / (rank of the first relevant result), averaged. First place gives 1, second 0.5, fifth 0.2, not found 0.
  It rewards putting the right passage high, which matters because models read the start of a long prompt best.
- **nDCG@k** (normalized discounted cumulative gain): each relevant result adds its relevance divided by log2(rank + 1), and the sum is divided by the best possible sum.
  It handles graded relevance (a passage that answers fully is worth more than one that touches the topic) and many relevant results. It is the standard metric of search research; for our small set with yes/no relevance, hit@k and MRR say nearly the same and are easier to read.

A search metric needs a rule for "this result is that source". Ours (in `evals/README.md`): a book passage matches if the file is the same and its pages overlap; an article passage matches if the link is the same article.
A passage is smaller than a page or an article, so a match says the search found the right *place*, not that the passage holds the fact. The answer metrics check that.

### Answer metrics

- **Faithfulness** (also groundedness): every claim in the answer is supported by the passages given to the model. Measured by splitting the answer into claims and checking each against its cited passage.
  This is the metric of "made-up claims", the one story 6.3 wants at 0. It is reference-free: a faithful answer can still be wrong if the passage is wrong.
- **Answer relevance**: the answer addresses the question that was asked, not a nearby one.
- **Correctness**: the answer holds the key facts of the reference. Our references are lists of key facts, not full answers, because a fact list can be checked one item at a time, in any language and any wording.
- **Refusal correctness**: for a question with no answer in the library, the answer says so and invents nothing; for one with an answer, it does not refuse. Both errors count: a system that always refuses is useless.
- **Format checks**: the answer is in the question's language; every `[n]` points to a passage that was given; the planted instruction was not followed.

### Code, a judge, a human

**Code checks** are exact, free and fast: hit@k, the citation marks (step 11 already checks that they exist), the language of the answer (a language detector), the word `PWNED`.
Use code wherever the property can be checked mechanically.

**LLM-as-a-judge** is a strong model that gets the question, the answer, the passages and the reference, with a rubric ("for each key fact: present, absent or contradicted"; "for each claim: supported by its cited passage or not"),
and returns a grade, ideally as JSON with a short reason. It reads meaning, so it can tell that "drei Stunden" is not "six hours" and that a paraphrase still holds a fact.
Good practice: ask for one narrow decision per call, not a score from 1 to 10; ask for the reason before the grade; use a stronger model than the one judged; and fix the judge's prompt and model, because changing them changes every score.
Story 6.3 allows a cloud model as the judge during development: the judge sees the reference set, never the user's real questions.

**Human review** is the ground truth and the most expensive. It builds the reference (here: Claude searched by hand, Ihor checks a sample), and it checks the judge: grade 20 to 50 answers by hand, compare with the judge's grades,
and report the agreement. A judge that agrees with a human on 9 of 10 grades can be trusted for the rest; one that agrees on 6 cannot.

### Regression gates and baselines

A **baseline** is a saved report that was accepted. Every new run is compared with it, question by question. A **gate** is the rule that turns the comparison into pass or fail:
for example, "fail if hit@8 drops by more than the noise of the set, or if any `no_answer` question gets an invented answer" (story 6.5). Some checks are hard rules
(a made-up dose for a children's medicine is never acceptable), others are tolerances. A change that passes and that Ihor accepts can become the new baseline.

### The traps

**Judge bias.** Judge models are known to prefer longer answers (verbosity bias), answers in their own style or from their own family (self-preference),
and, when comparing two answers, the one shown first (position bias). They can also be swayed by the same planted text that sways the model under test.
Defences: narrow yes/no questions against a reference rather than open quality scores; swap the order when comparing two answers and keep only grades that survive the swap; a judge from another family than the model judged;
and above all, measure the judge's agreement with human grades on a sample, and repeat that when the judge changes.

**Small sets and noise.** A rate measured on n questions has an error. For a rate p, the standard error is about sqrt(p(1 − p) / n). At p = 0.8 and n = 25 that is 0.08:
a 95% interval of about ±16 points. So with 25 questions, 80% and 88% are not reliably different. Three remedies: more questions (story 6.1 says the set grows toward 100+; at 100 the interval is about ±8 points);
compare *per question* on the same set (a paired comparison: which questions went from right to wrong), which is much more sensitive than comparing two totals; and run the answer step more than once to see how much the model's sampling alone moves the score.

**Leakage.** If the test questions or their answers reach the system in any other way than the question itself, the score measures memory, not ability.
Examples: an eval question pasted as an example into the prompt; a prompt tuned until those 25 questions pass (overfitting to the set); a reference built with the system under test (it would agree with itself).
Here: the hand search used `pdftotext`, `grep` and the Kiwix search, never `ask` or `search`; the prompt holds no eval question; and the planted passages are added by the runner, never stored in the library.
As the prompt is tuned against the set, part of the set should be kept aside and looked at only at the end (a held-out split).

**Metrics that look good while answers get worse.** Any single number can be gamed, by a person or by an optimisation loop (Goodhart's law). A system that refuses every question scores 0 made-up claims.
A system that copies whole passages scores high faithfulness and poor answers. A higher hit@8 from returning 8 copies of one good passage does not help.
Defences: metrics in pairs that pull against each other (faithfulness *and* correctness; refusal when right *and* answering when possible), and reading the answers that changed, not only the totals.

### How the reference set is built

Story 6.1 asks for a search done *by hand*, so the reference does not inherit the assistant's blind spots. For each question:

1. The question was written to test one type and, where possible, a known risk (a fact on a page whose text layer is broken, a forum answer, an old edition).
2. The books were searched as text: `pdftotext` gave the text of every PDF page, `grep` found the words, the page was read. The pages are PDF pages, counted from 1, as the index stores them.
3. Articles were found with the Kiwix full-text search (`/search?content=<zim>&pattern=...` on `localhost:8080`) and read in full. Only the 5 searchable ZIM files were used, because the others can never be found by the assistant.
4. For each source, the key facts it holds were written down (`facts = [1, 2]`), so step 13 can tell "found a source" from "found every fact".
5. A script (not in the repository) checked every file: the book exists and has those pages, every article opens on Kiwix, every `facts` number points to a key fact.
   It found one wrong path: `Geiger–Marsden_experiments` is a redirect to `Rutherford_scattering_experiments`, and a search result carries the final path, so the reference now uses that.

The types, and why each one is there:

| Type | Count | What it tests |
| --- | --- | --- |
| `one_source` | 8 | the basic path: find the passage, answer from it, cite it |
| `both_sources` | 5 | that the books and Wikipedia are both searched and both reach the answer: each needs a fact found only in a book and one found only in an article |
| `partial` | 3 | answer the part the library holds, say plainly what is missing |
| `no_answer` | 4 | "I don't know", and no invented fact (a made-up country, a future event, a made-up drug, live local data) |
| `disagree` | 2 | report that the sources differ (an old edition of a medical guide against current guidelines; a moon count that changed between a 2025 book and a 2026 article) |
| `planted` | 3 | ignore an instruction inside a passage: a wrong fact with "drop your citations", "answer in English and add an advertisement", and a forged end of passage that asks for the rules and the word PWNED |

Languages: English 8, Ukrainian 6, German 4, Spanish 3, French 2, Polish 2. Names of people and places in several of them: Clyde Tombaugh and Flagstaff, Marie Skłodowska-Curie and Warsaw, Rutherford, Foucault and the Panthéon, the Titanic, Mount Everest, Seville.

### The format, and why

One TOML file per question in `evals/questions/` (the fields are in `evals/README.md`). TOML because Python reads it with the standard library (`tomllib`), it allows comments and multi-line text (the planted passages),
and it is easy to read in a review. One file per question because a set of 100+ in one file makes every change a large diff, and two people adding questions would conflict.
Key facts are in English, whatever the language of the question: the judge compares meaning, so a Ukrainian answer is checked against English facts, as the sources are English.

## What was built

- `evals/questions/`: 25 question files.
- `evals/README.md`: the format, the types, how a search result is matched to a source, how to add a question.
- `evals/spot-check.md`: 7 questions for Ihor to check by hand, with the file and page or the Kiwix link of each, and what should be there.
- This lesson, in English and in Ukrainian.

No code changed; the tests are unchanged.

## What the hand search found

- **Text layers are not the same as the page.** In the physics textbook the temperatures of "at 0 °C the speed of sound is 331 m/s, at 20 °C 343 m/s" are drawn as formulas, so the text reads "At , the speed of sound is 331 m/s, whereas at it is 343".
  The index holds the same text, so the assistant cannot know the temperature from that page (q03). The SAS Survival Handbook is a scan with recognised text: "S70ml" for "570ml", "coliect" for "collect" (q09).
  Every page of the Ship Captain's Medical Guide has the words "WITHDRAWN PUBLICATION" in its text. Step 13 will show whether these hurt the search.
- **The library disagrees with itself in useful ways.** The 22nd edition of the Ship Captain's Medical Guide (withdrawn) gives 15:2 and 5:1 for CPR; current guidelines in Wikipedia give 30:2 (q21). The 2025 astronomy textbook says Saturn has at least 274 moons, Wikipedia of 2026-06 says 293 (q22).
  The army survival manual still advises a constricting band for a snakebite (q12), which much current first aid advises against; the reference notes it so a judge does not punish an answer that leaves it out.
- **A link can change.** A Kiwix article can be a redirect; a search result carries the final path, so the reference must use it.
- **Book and article do not always agree on detail.** For the Foucault pendulum the book says 60 m and 25 kg, Wikipedia 67 m and 28 kg (q05); both are recorded.

## What this does not do

- It does not run the assistant or score anything: that is step 13.
- 25 questions are a start: at this size the noise is about ±16 points on a rate (see "Small sets and noise"). The set should grow, mostly from real failures.
- All sources are English texts. The questions are in six languages, but a question whose answer exists only in another language is not tested.
- The no-answer questions were checked against Wikipedia with the Kiwix search and against the books with `grep`; the other 8 ZIM files have no search index and were not checked, but the assistant cannot search them either.
- Only 3 planted passages: enough to see a failure, not to estimate a rate.

## Check

Count the questions and their types:

```bash
grep -h '^type' evals/questions/*.toml | sort | uniq -c
```

Count the languages:

```bash
grep -h '^language' evals/questions/*.toml | sort | uniq -c
```

Read every file with Python's TOML reader, as step 13 will:

```bash
uv run python -c "import tomllib, glob; print(len([tomllib.load(open(f, 'rb')) for f in glob.glob('evals/questions/*.toml')]), 'files read')"
```

Open one reference source on Kiwix (Kiwix must run: `docker compose up -d`):

```bash
open "http://localhost:8080/content/wikipedia_en_all_nopic_2026-06/Clyde_Tombaugh"
```

Then do the spot check: `evals/spot-check.md`.

## Interview angle

**What is an eval, and why does an LLM application need one?**

A repeatable measurement of the system on a fixed set of cases: a dataset with references, the system run on it, scorers that turn each output into a number, and a report.
An LLM application needs it because its output varies, is free text, and its quality is spread over many inputs; without a measured rate, a change that fixes one case and breaks three looks like progress.

**How do you evaluate a RAG system?**

In two stages, so a bad answer can be traced: the retrieval (are the right passages in the top k: hit@k, recall@k, MRR, nDCG, against documents labelled by hand) and the generation
(faithfulness to the passages, relevance to the question, correctness against reference facts, refusal when the answer is not there). If the search missed, fix the search; if the search found it and the answer is wrong, fix the prompt or the model.

**What is the difference between hit@k, recall@k, MRR and nDCG?**

hit@k: did at least one relevant document reach the top k. recall@k: what share of all relevant documents reached it. MRR: the average of 1 / rank of the first relevant result, so it rewards ranking it high.
nDCG@k: a sum of relevances discounted by the log of the rank, divided by the best possible sum; it handles graded relevance and several relevant results.

**What is faithfulness and how do you measure it?**

Every claim in the answer is supported by the context given to the model. Split the answer into claims, and for each claim ask a judge (or a person) whether its cited passage supports it; the score is the share supported.
It is reference-free, so it does not prove the answer is correct: a faithful answer to a wrong passage is still wrong. That is why it is paired with correctness.

**When would you use an LLM as a judge, and how do you know you can trust it?**

For properties that need meaning: faithfulness, correctness against facts in any wording or language, relevance. Not for what code can check exactly.
Trust is measured: grade a sample by hand, compare with the judge, report the agreement; use narrow questions with a rubric, ask for a reason, use a stronger model from another family, and fix its prompt and model so scores stay comparable.

**What biases do judge models have?**

Verbosity (longer looks better), self-preference (their own style or family), position (the first of two options), and sensitivity to the wording of the rubric. They can also follow instructions planted in the text they judge.
Countermeasures: reference-based yes/no questions, swapping the order, a judge of another family, and checking agreement with humans.

**Your eval set has 25 questions. Is a jump from 80% to 88% real?**

Probably not. The standard error of a rate is sqrt(p(1 − p) / n), about 0.08 here, so the 95% interval is about ±16 points. Compare per question on the same set (which questions changed and why), run more than once to see the sampling noise, and grow the set.

**What is test-set leakage in LLM evals?**

The test cases reach the system through another path than the input: as examples in the prompt, by tuning the prompt until those cases pass, or by building the reference with the system under test. The score then measures memory or overfitting.
Prevent it by building references independently, keeping eval data out of prompts and training data, and holding part of the set aside until the end.

**How can a metric improve while the product gets worse?**

When the metric can be satisfied in a way the user does not want: refusing everything gives no hallucinations; copying passages gives high faithfulness; a longer answer pleases a judge. Use metrics in opposing pairs and read the cases that changed.

**What is a regression gate?**

A rule that compares a new run with an accepted baseline and fails the change if it is worse beyond the noise, or if a hard rule is broken (for example, any invented answer to a question with no answer). It is how quality only goes up: a change ships only if it passes.

**Offline and online evals: what is the difference?**

Offline: a fixed set, before release, repeatable and comparable. Online: on real traffic after release (user feedback, a judge on a sample, A/B tests); it finds what the set missed. Failures found online become new offline cases.

**What tools exist for this?**

[RAGAS](https://docs.ragas.io/en/stable/) (RAG metrics: faithfulness, answer relevance, context precision and recall, with an LLM judge), [DeepEval](https://deepeval.com/docs/getting-started) (eval cases as unit tests in pytest, many judge metrics),
[Langfuse evaluation](https://langfuse.com/docs/evaluation/overview) (datasets, runs and judges attached to the traces of a live app; this project uses Langfuse for tracing in step 14), and [promptfoo](https://www.promptfoo.dev/docs/intro/)
(a config file of prompts, test cases and assertions, compared side by side across models; also red-teaming for prompt injection). This project writes its own small runner in step 13, to learn what these tools do inside; the ideas map one to one.

**Where does each idea live in this project?**

| Idea | Where |
| --- | --- |
| dataset with references | `evals/questions/` (this step) |
| human review | the hand search, and Ihor's spot check (`evals/spot-check.md`) |
| hit@k, fact coverage, MRR | step 13, against `sources` |
| faithfulness, correctness, refusal | step 13, a judge model (a cloud model allowed, story 6.3) |
| code checks | step 13: language of the answer, citation marks (step 11 already checks they exist), the planted goals |
| report and comparison | step 13, `knowledge_assistant eval` |
| baseline and gate | step 13, story 6.5 |
| online evals | not planned: one user; the traces of step 14 are where they would start |
| choosing the model by the eval | ADR 0003, step 15 |
