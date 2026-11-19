# ADR 0005: Reranker

Status: accepted, 2026-11-19

## Context

Book search and Wikipedia search each return their own candidates with scores that cannot be compared:
one is a fused vector rank, the other a full-text rank from Kiwix. A reranker reads the question and
each candidate passage together and gives every passage a score on one scale, so books and Wikipedia
compete fairly (story 2.3) and only the best few reach the answer model. This is the heaviest step of
search that has no LLM, so it decides most of the 15 s limit.

## Options

| Option | For | Against |
| --- | --- | --- |
| A. bge-reranker-v2-m3 | multilingual, built on the same base as bge-m3; a common, well-tested choice; small | not the newest |
| B. Qwen3-Reranker (0.6B or larger) | newer, strong multilingual results | larger sizes are slower; less tooling |
| C. No reranker, fuse the lists by rank | nothing to run | cannot compare book and Wikipedia scores well; weaker top results |
| D. The answer LLM ranks the passages | no extra model | slow, and adds an LLM step to search, against the brief |

Rerankers with a non-commercial license are left out, because the course may be sold.

## Decision

A, bge-reranker-v2-m3, run in our own code on the GPU.

- Starting values: up to 30 candidates from the books and up to 30 from Wikipedia go in; the top 8
  reach the answer model.
- These numbers are tuned by the search eval and by the 15 s limit, measured in the trace.
- Qwen3-Reranker 0.6B is tried against it in the same eval.

## Consequences

- The reranker's score is kept on each passage and shown in the answer details (story 4.2) and the trace.
- A minimum score below which a passage is dropped is tried in the eval; whether to answer or say
  "I don't know" stays with the answer model (Epic 3).
