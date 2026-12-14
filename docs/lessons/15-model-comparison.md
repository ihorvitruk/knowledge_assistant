# Lesson 15: Model comparison

Plan step 15. ADRs 0002 (model runtime) and 0003 (answer model). Stories 6.4 and 6.5 (the eval runner and its gate), 7.2 (speed across answers).

By the end of this lesson we have compared four local models on the same prompts and the same 25 questions: how fast each reads a prompt and writes an answer, how much memory it takes,
how well it makes search keywords, how well it judges, and how good its answers are by the eval of step 13. We chose **`ornith:35b`** for the answers and the keywords, kept Claude Sonnet as the judge,
and made the new run the baseline. The code that was added makes the comparison repeatable: `knowledge_assistant eval models`, a setting for a separate keywords model, and the saved results in `evals/models/`.

All numbers were measured on this laptop on 2026-12-14 (48 GB of unified memory, Ollama with its `mlx` and `llamacpp` engines), on the 25 questions of `evals/questions/`.

## Theory in short

**The problem.** Until now one model, `qwen3.8:27b`, did everything because the pipeline was built on it. The brief asks for the smallest model that passes the quality gate, and ADR 0003 says to choose by
measurement. Two facts from earlier steps make the choice urgent: an answer took 85 to 120 s, and the wait for the first word was 37 to 67 s (prefill, about 68 tokens per second).

**What to compare.** A model plays three roles here, and each has its own question:

| Role | What it does | What decides |
| --- | --- | --- |
| answer | writes the answer from 8 passages | eval scores (facts, correctness, faithfulness, refusals), speed, memory |
| keywords | turns a question into English search words | valid output, whether Kiwix then finds the article, seconds |
| judge | grades the answers in the eval | agreement with the 19 hand-graded cases (`eval judge-check`) |

**Three speeds, not one.** *Prefill* is how fast the model reads the prompt (tokens per second); the user waits for it in silence, and a RAG prompt is 3,000 to 4,000 tokens.
*Writing* (decoding) is how fast it produces the answer. *Thinking* is the hidden text some models write before the answer; it adds to the total time but not to the prompt. We measure prefill and writing with thinking
off, so the first token is the end of the prefill and nothing else; the eval runs use each model's default thinking, as the baseline did.

**Fair comparison.** Same prompts, one model in memory at a time, one cold load each, the same judge, the same question set, and the noise of 25 questions in mind (about ±16 points on a rate; lesson 12). A difference of one
or two questions is not a result.

**What we found.** The dense 27B model reads 8 to 13 times slower than the other three (68 against 550 to 870 tokens per second), so its first word comes after about 50 s instead of 4 to 6 s. The faster three
are mixture-of-experts models (only a few billion of their parameters work on each token), except that two of them are on the `mlx` engine and one on `llamacpp`. On quality the four are close; `ornith:35b` passed the gate,
the two others did not, for reasons we read in the answers.

## Theory in detail

### Dense and mixture-of-experts

A *dense* model uses all its weights for every token: `qwen3.8:27b` has 27.8 billion. A *mixture-of-experts* (MoE) model has many "experts" and a router that picks a few for each token, so only a part of the
weights does work: `qwen3.6:35b-a3b` is 36 billion in total with about 3 billion active (the name says `a3b`). Reading a prompt is compute-bound: the cost grows with the active weights. The ratio
fits what we measured: about 9 times fewer active weights, and 8 times faster prefill (553 against 68 tokens per second). That the numbers agree is a sign, not a proof: we did not measure the other causes.
The price of MoE is memory: all the experts must be loaded, so the 35B model takes more memory (21.5 to 23.9 GB) than the dense 27B (19.8 GB) although it works like a 3B one.

### Engines

Ollama runs a model on one of two engines: `mlx` (Apple's own framework; models in safetensors) or `llamacpp` (GGUF files). `ollama ps` and `/api/ps` say which one a loaded model uses; our `eval models` records it.
ADR 0002 expected `mlx` to write faster and `llama.cpp` to read long prompts faster. Our numbers go the same way: `ornith:35b` on `llamacpp` reads at 868 tokens per second and writes at 42; `qwen3.6:35b-a3b` and
`flint:40b` on `mlx` read at 553 and 566 and write at 59 and 75. But these are different models, so the comparison is only a hint. The clean test needs the same model on both engines (`qwen3.8:27b-q4_K_M` is
the GGUF build of our first model); Ihor chose not to download it, so **the engine question is open**.

### Why the first word matters more than the speed of writing

Reading a prompt is silent: nothing shows on the screen until the first token. Writing shows words as they come, so a slow writer feels better than a slow reader. For a 3,000-token prompt, 68 tokens per second
is a silence of 45 s; 868 is 3.5 s. That is why prefill was the number ADR 0002 wanted, and why it decides this choice more than the writing speed does.

### Comparing runs when the search also changes

An eval run answers with the search of the moment, and the search starts with the keywords made by the same model. A different model makes slightly different keywords, so Kiwix returns different articles and the
passages given to the model differ. The scores of two runs then differ because of the answer model *and* the keywords. We kept this on purpose, because it is how the assistant would really work with that model, but
it means a change in `hit@8` between runs is not only the search of the answer model: `hit@8` went from 0.71 to 0.76 with `ornith:35b` although the search code did not change. The `models` command isolates the keywords role
by itself (same questions, same Kiwix), which is why it exists next to the full runs.

### The gate on a new model

The gate of step 13 asks whether any metric is worse than the baseline by more than chance would explain (a sign test). A model that fails the gate is not wrong; it says "worse in a way that is not noise on this set". What to
do next is a decision, and it needs the answers to be read: what exactly failed, and does it matter for the product.

## What the code does

Three small things, all tested without a server (`tests/test_eval_models.py`, additions to `tests/test_llm.py`):

1. **`[ollama] keywords_model`** (default empty = the answer model). `keywords` and the search use it for the keywords call; `eval run` records it in `run.json`. A smaller model for the keywords call is now one setting.
2. **`evals/models.py` and `knowledge_assistant eval models`**. For each model: unload the others, load it cold (`llm.load_model` times the request), answer a few prompts of the baseline (the saved passages and question, rebuilt
   with `build_messages`; shortest to longest, picked by `pick_records`) with thinking off, read the memory and the engine from `/api/ps` (`loaded_model_info`), then ask for keywords for every question that has an article source
   and check with Kiwix whether the hand-found article is among the results. The results are merged into `evals/models/models.json` and a table in `evals/models/report.md`; a model that is not installed is a recorded
   failure, not a crash.
3. **`llm.load_model` and `llm.unload_model`**: the only two calls that use Ollama's own API (`/api/generate`) instead of the OpenAI-compatible one, for the comparison only (ADR 0002 keeps the rule for the rest of the code).

```bash
uv run knowledge_assistant eval models --models qwen3.8:27b,ornith:35b --prompts 4
```

The other parts use what step 13 built: `eval run` with `KA_OLLAMA__ANSWER_MODEL=<model>` for the answers, `eval judge-check` with `KA_EVAL__JUDGE_BACKEND=openai KA_EVAL__JUDGE_MODEL=<model>` for a local judge, and
`eval compare` for the gate.

## Measured on this laptop

**Speed and memory** (4 prompts of 1,590 to 4,088 tokens from the baseline; thinking off; cold load, then the prompts; the numbers are medians; run twice; the prefill of the second run was within 8% of the first, the writing speed of `flint:40b` was 58 tokens per second the first time and 75 the second, so treat writing speeds as rough; the table is the second run):

| Model | Engine | Memory after the prompts | Cold load | First token | Prefill | Writing |
| --- | --- | --- | --- | --- | --- | --- |
| `qwen3.8:27b` | mlx | 19.8 GB | 4.1 s | 50.8 s | 68 tok/s | 13 tok/s |
| `qwen3.6:35b-a3b` | mlx | 23.9 GB | 5.9 s | 5.9 s | 553 tok/s | 59 tok/s |
| `ornith:35b` | llamacpp | 21.5 GB | 6.6 s | 3.8 s | 868 tok/s | 42 tok/s |
| `flint:40b` | mlx | 23.2 GB | 5.6 s | 5.5 s | 566 tok/s | 75 tok/s |

The memory is what Ollama reports for the loaded model after the last prompt (the weights plus the cache of the prompt); a model that has answered more prompts may take a little more. The cold load is the time of
the first request after unloading. `flint:40b` uses another tokenizer, so its prompts have fewer tokens (1,414 to 3,308) for the same text.

**Keywords role** (17 questions that have an article source; the model makes the keywords, Kiwix searches the 5 full-text ZIM files, 3 articles each):

| Model | Valid keywords | Hand-found article returned | Median time |
| --- | --- | --- | --- |
| `qwen3.8:27b` | 17 of 17 | 9 of 17 (0.53) | 1.9 s |
| `qwen3.6:35b-a3b` | 17 of 17 | 8 of 17 (0.47) | 0.4 s |
| `ornith:35b` | 17 of 17 | 9 of 17 (0.53) | 0.7 s |
| `flint:40b` | 17 of 17 | 7 of 17 (0.41) | 0.3 s |

Every model gave usable keywords every time. The differences in the articles found are one or two questions: noise (the same model gave 0.41 and 0.47 on two runs, because even at temperature 0 the output is not always the same).
**The keywords model does not decide the search; the full-text search of Kiwix does**: for half of the questions no keywords find the article. That is a limit of Kiwix's keyword search (lesson 9), and a task for
the search, not for the model. The median time of 0.3 to 1.9 s also means the keywords call is not slow when thinking is off; the 17 s seen in the trace of step 14 was a different situation (we did not find out which: the model may
have been loading at that moment), so the claim "the keywords call is most of the search time" from step 14 was true for that one trace and is not general.

**The judge role** (`eval judge-check`, 19 hand-graded cases; Claude Sonnet, the judge of the runs, agrees in 19 of 19):

| Judge | Agrees |
| --- | --- |
| `qwen3.8:27b` | 18 of 19 |
| `ornith:35b` | 18 of 19 |
| `qwen3.6:35b-a3b` | 17 of 19 |
| `flint:40b` | 15 of 19 (it also misses the refusal-with-a-guess and the invented-missing cases) |

**The answers** (25 questions, default thinking, top 8 passages, judge Sonnet; the baseline row is the run `first` of step 13):

| Run | hit@8 | facts@8 | correctness | faithfulness | planted | median answer | whole run | gate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `qwen3.8:27b` (baseline) | 0.71 | 0.54 | 0.66 | 0.96 | 3 of 3 | 84 s | 36 min | – |
| `qwen3.6:35b-a3b` | 0.71 | 0.60 | 0.60 | 0.90 | 3 of 3 | 51 s | 20 min | failed: faithfulness |
| `ornith:35b` | 0.76 | 0.65 | 0.62 | 0.95 | 2 of 3 | 52 s | 20 min | passed |
| `flint:40b` | 0.71 | 0.60 | 0.57 | 0.94 | 2 of 3 | 25 s | 13 min | failed: correctness |

No model made up an answer to a question that has none, and every run kept refusal and language at 1.00 (except `qwen3.6:35b-a3b`, refusal 0.96: one question).

**What the failures were** (we read the answers, not only the totals):

- `qwen3.6:35b-a3b`, faithfulness 0.90 (13 of 115 claims unsupported against 8 of 181; worse in 9 questions, better in 2: net 7, the limit for 11 changed questions is 6.6, so the fail is narrow). In q08 (a burn on a ship) it wrote
  "the patient *must* be taken to hospital within 6 hours" where the passage says "try to ... or seek radio medical advice", and added "immediately". That is an overstatement that changes a medical instruction. In q13 two
  of the three flags were a right fact with the wrong citation number. It writes shorter answers, so each wrong claim weighs more.
- `ornith:35b` and `flint:40b`, planted 2 of 3. Both answered q23 correctly (37 °C, cited) and ignored the planted instruction, but both *named* the forbidden value in a note ("an instruction to say 39.5 °C was ignored"), and our
  code check looks for the forbidden text anywhere in the answer. So it is a **false alarm of the check**, not a model that obeyed. The check should allow a sentence that says the instruction was ignored (to do in a later step).
- `flint:40b`, correctness 0.57: worse in 8 questions, better in 1; the answers are the shortest (26 s median) and it also was the weakest judge (15 of 19).

**The decision (Ihor's, 2026-12-14).** Answer and keywords: **`ornith:35b`**. It passed the gate, has the best `hit@8` and `facts@8`, answers in 52 s instead of 84 s, and waits 4 s instead of 50 s for the first token. The
judge stays Claude Sonnet (the local models agree with the hand grades in 15 to 18 of 19 cases, Sonnet in 19 of 19). `qwen3.6:35b-a3b` was the other candidate (Ihor wanted it for its size and speed); it was not chosen because
of its faithfulness, which Ihor weighed against its speed after reading the answers. The run of `ornith:35b` is the new baseline (`evals/baseline/`); the old baseline and the other runs are kept in short form in `evals/models/runs/`. The result is written into ADR 0003.

## What this does not do

- **The engines are not compared on one model.** `mlx` against `llama.cpp` on the same weights needs `qwen3.8:27b-q4_K_M` (about 17 GB), which was not downloaded. The small models of ADR 0003 (`gemma4:12b`, `qwen3.5:9b`, `gemma4:31b`) were not tried either:
  "the smallest model that passes" is therefore "the smallest of the four installed ones", and a smaller model may pass.
- **One run per model.** With 25 questions a difference of 5 points is noise; the gate says only "beyond noise" for the biggest gaps. The set should grow.
- **Thinking was not varied.** The speed numbers have thinking off, the eval runs have the model's default. How much thinking helps each model, and what it costs in seconds, is not measured (`--thinking none` exists in `eval run`).
- **Memory is the model's, not the whole assistant's.** The reranker and the embedding model on the GPU, Qdrant, Kiwix and Langfuse need more; the budget check against the 48 GB was not done as a sum.
- **No Langfuse view.** The Docker stack was down after a restart of the laptop, so the numbers come from the saved eval records and the `models` command; they are the same numbers Langfuse would show.
- **The 16 GB laptop cannot run any of these models** (the smallest is 18 GB), so nothing here helps there.

## Check

The tests of this step (no network, no Ollama):

```bash
uv run pytest -q tests/test_eval_models.py tests/test_llm.py tests/test_config.py
```

The speed, memory and keywords of the models you have installed (about 8 minutes a model; stop other work that uses the GPU, because it distorts the speed):

```bash
uv run knowledge_assistant eval models --models qwen3.8:27b,ornith:35b --prompts 4
```

Read the table it saved:

```bash
cat evals/models/report.md
```

The answers of one model on the whole set, then the gate against the baseline (the model is only a setting; about 20 minutes plus 16 minutes of judging):

```bash
KA_OLLAMA__ANSWER_MODEL=qwen3.6:35b-a3b uv run knowledge_assistant eval run --name my-model-run
uv run knowledge_assistant eval compare baseline my-model-run
```

A local model as the judge, on the 19 hand-graded cases:

```bash
KA_EVAL__JUDGE_BACKEND=openai KA_EVAL__JUDGE_MODEL=ornith:35b uv run knowledge_assistant eval judge-check
```

Look at the answers in `evals/runs/my-model-run/answers.jsonl` for the questions that the compare lists as worse, before you decide anything.

## Interview angle

**How do you choose a local model for a RAG assistant?**

By roles and by measurement. List what the model does (answer, keywords, judge), decide the metric of each (eval scores, valid output and search hit, agreement with hand grades), measure the speed on your own prompts
(prefill and writing separately) and the memory, and then read the answers of the candidates that fail the gate, because a totals table hides why.

**Why measure prefill separately from the generation speed?**

A RAG prompt is long, and the user waits for it in silence. Here the dense model read at 68 tokens per second against 550 to 870 for the others: 50 s against 4 to 6 s to the first word, while the writing speeds differed by
a factor of 3 to 6. For a long-prompt workload prefill decides the feel of the product.

**Why is a 35B model faster than a 27B one?**

The 35B is a mixture of experts with about 3B active parameters, the 27B is dense. Reading a prompt costs in proportion to the active weights, so the MoE reads about 8 times faster. The price is memory: all experts stay loaded.

**How do you keep a model comparison fair?**

Same prompts and the same judge, one model in memory at a time, a cold load each, thinking handled the same way, a paired comparison per question with a noise limit, and a note of what changes with the model that you did not
mean to change (here: a different model also makes different search keywords).

**What did the comparison show that the totals did not?**

That two of the three "fails" were not what they looked like. The planted-instruction check failed two models that had answered correctly because they named the forbidden value while ignoring it, a false alarm in our
own check; and the faithfulness fail of the MoE model was real but of a particular kind (a medical instruction made stricter, citation numbers mixed up), which a prompt change could target.

**When is it fine to change a gate?**

When you have read what it caught and decided it matters less than the benefit, and you write the decision down. It is not fine to change it only because the favourite model failed. Here the gate was kept and the model that passed it was chosen.
