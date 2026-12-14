# ADR 0003: Answer model

Status: accepted, 2026-11-19

## Context

The model writes the answer from the passages and translates the keywords; it does not choose where
to search. The brief asks for the smallest model that passes the quality eval, with no limit on its
time. The model cannot be picked before the eval set exists, so this ADR fixes the shortlist, the
starting model and how the choice is made. Sizes and tags are from the
[Ollama library](https://ollama.com/library) on 2026-11-19; the pages do not state licenses or languages.
Already on the laptop: `qwen3.8:27b` (dense, 27.8B, per `ollama show`) and `qwen3.6:35b` in both its
llama.cpp and MLX builds; the others are pulled when the comparison runs.

## Shortlist

| Model | Ollama tag | Size on disk | Kind | Why it is on the list |
| --- | --- | --- | --- | --- |
| Qwen3.8 27B | `qwen3.8:27b` (also `27b-mlx`) | 18 GB | dense, 27.8B | newest Qwen; 256K context; the starting model |
| Gemma 4 31B | `gemma4:31b` | 19–20 GB | dense, 30.7B | the other strong family at this size |
| Gemma 4 12B | `gemma4:12b` | about 8 GB | not stated | the smaller step: does it pass at half the size? |
| Qwen3.5 9B | `qwen3.5:9b` | not checked | not stated | the smallest worth testing |
| Qwen3.6 35B-A3B | `qwen3.6:35b` | 23 GB | mixture of experts, about 3B active | for comparison only: much faster, but the brief prefers dense models for accuracy |

## Decision

- Start with Qwen3.8 27B: the whole pipeline is built and tested on it.
- The same model also translates the keywords, so only one model is loaded at a time.
- Thinking mode is off for the translation; for the answer it is tried both on and off in the eval.
- Once the pipeline answers and the first eval set exists, every model on the list runs the same eval,
  on both Ollama engines (ADR 0002). The pick is the smallest model that passes the gate (Epic 6:
  no made-up answers, search hits as found by hand, key facts right).
- The result, with its numbers, is written back into this ADR as its final decision.

## Consequences

- The model name is a config setting, never written in code; the chat can switch models (Epic 4).
- The comparison is one of the first real eval runs, and its report is kept for the course and the CV.
- A newer model can join the list at any time by running the same eval.

## Final decision (step 15, 2026-12-14)

Measured in lesson 15 on four installed models (the others of the shortlist were not tried): `qwen3.8:27b` (the baseline), `qwen3.6:35b-a3b`, `ornith:35b`, `flint:40b`.

- **Answers and keywords: `ornith:35b`** (21.5 GB, `llamacpp` engine). It passed the gate of step 13, has the best `hit@8` (0.76) and `facts@8` (0.65), a median answer of 52 s against 84 s, and 3.8 s to the first token against 50.8 s (prefill 868 against 68 tokens per second).
  The keywords come from the same model (valid 17 of 17, median 0.7 s); `[ollama] keywords_model` can name another one.
- **Judge: Claude Sonnet** through `claude -p` (19 of 19 on the hand-graded cases); the local models agree in 15 to 18 of 19.
- Not chosen: `qwen3.6:35b-a3b` (the gate failed on faithfulness, 0.90: stricter wording than the passages and wrong citation numbers); `flint:40b` (correctness 0.57, the weakest judge); `qwen3.8:27b` stays the reference, with a 50 s wait for the first word.
- **Open:** the engine question on one model (needs a GGUF build of `qwen3.8:27b`), and the smaller models of the shortlist: "the smallest that passes" holds only among the installed models.
