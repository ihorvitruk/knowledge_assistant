# ADR 0002: Model runtime

Status: accepted, 2026-11-19

## Context

The answer model and the keyword translation run in one local runtime on the Apple GPU (ADR 0001).
Our prompts are long: the question plus many retrieved passages, so the time to read the prompt
(prefill) matters as much as the speed of writing. Since version 0.19 (March 2026) Ollama has an
optional MLX backend for Macs with 32 GB or more, next to its llama.cpp engine. Independent benchmarks
disagree: MLX often writes faster, while llama.cpp often reads long prompts faster, which is what RAG
does ([yage.ai](https://yage.ai/share/mlx-apple-silicon-en-20260331.html),
[willitrunai.com](https://willitrunai.com/blog/mlx-vs-ollama-apple-silicon-benchmarks)); they are
single-machine runs, so we measure on our own prompts.

## Options

| Option | For | Against |
| --- | --- | --- |
| A. Ollama | one install, a model library, an OpenAI-compatible API, keeps a model loaded; can use llama.cpp or MLX | some overhead over running llama.cpp directly |
| B. llama.cpp server (llama-server) | full control, strong on long prompts | models and settings managed by hand |
| C. mlx-lm server | Apple's own framework, fast writing | slower on long prompts in some tests; a less mature server |
| D. LM Studio | easy to try models | a ready-made app that hides how it works, against the learning guardrail |

## Decision

A, Ollama, called only through its OpenAI-compatible API. Our code never uses Ollama-only calls, so
moving to B or C later is a change of address in the config. Which Ollama engine to use (llama.cpp or
MLX) is measured during the model choice (ADR 0003) on our real prompts: time to the first token and
total time.

## Consequences

- Ollama runs natively and is installed with its own installer; the README says how.
- The model is kept loaded between questions, and a warm-up call runs when the stack starts
  (the brief's cold-start wish).
- The embedding model and the reranker do not run in Ollama; they run in our own code (ADR 0001),
  with their choice in ADRs 0004 and 0005.
- Time to the first token and total time are traced for every LLM call (Epic 7), so the engine and
  model comparison uses the same numbers.

## Result of the measurement (step 15)

On our real prompts (1,590 to 4,088 tokens, thinking off) the `llamacpp` model read at 868 tokens per second and wrote at 42; the `mlx` models read at 553 to 566 and wrote at 59 to 75, and the dense `mlx` 27B model read at 68 and wrote at 13.
This matches the benchmarks above (llama.cpp reads long prompts faster, MLX writes faster), but the models differ, so it is a hint: the same model on both engines was not measured (lesson 15). The decision stands: Ollama through its OpenAI-compatible API.
