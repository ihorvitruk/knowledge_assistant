# ADR 0004: Book index

Status: accepted, 2026-11-19

## Context

The books are split into passages, each passage is turned into vectors, and the vectors are stored so
a question finds the right passages. Epic 1 asks for three things at once: search by meaning, also
across languages; exact names, terms and numbers that meaning search misses; and citation details on
every passage. Three choices follow: how to split, which embedding model, and where to store.

## Splitting into passages

Each book is split along its own structure first (chapters, sections; pages for PDF), then into
passages of about 400 tokens that end on a sentence, with a small overlap. Each passage keeps its
title, author, file, page or chapter. The size and overlap are starting values, tuned later by the
search eval (hit@k).

## Embedding model

| Option | For | Against |
| --- | --- | --- |
| A. bge-m3 | multilingual; one model gives both a meaning vector and a word-weight (sparse) vector, so hybrid search needs nothing else; small enough to run beside the answer model | not the newest model |
| B. Qwen3-Embedding (0.6B or larger) | newer, strong on multilingual benchmarks | meaning vectors only: exact-word search needs a second method |
| C. multilingual-e5-large | well known, multilingual | meaning vectors only; older |

## Vector store

| Option | For | Against |
| --- | --- | --- |
| A. Qdrant | stores meaning and word-weight vectors together and fuses the two result lists in one query; filters on citation fields; quantization and on-disk vectors for V3 | one more service in Docker |
| B. pgvector in Postgres | Postgres is already there for chats: one service fewer | exact-word search through Postgres full-text depends on per-language word rules, weaker across languages; less ready for V3 sizes |
| C. LanceDB or Chroma | run inside our process, no server | smaller community for hybrid search; we would rebuild what Qdrant gives |

## Decision

Qdrant with bge-m3, hybrid search inside Qdrant.

- Every passage is stored with two vectors from bge-m3: a meaning vector and a word-weight vector.
- A question runs both searches in one Qdrant query, and the two lists are fused by rank
  (reciprocal rank fusion); the fused top results go to the reranker (ADR 0005).
- bge-m3 runs in our own code on the GPU (ADR 0001), for indexing and for each question.
- Qwen3-Embedding is tried against bge-m3 in the search eval once it exists; if it wins clearly, it
  replaces the meaning vector and the word-weight vector comes from a separate method.

## Consequences

- Re-indexing only what changed (story 1.2) works by a fingerprint of each file stored with its passages.
- Changing the embedding model means re-indexing every book; the index records which model made it.
- The index lives in a Docker volume and survives restarts (story 8.4).
