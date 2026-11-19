# ADR 0006: Wikipedia search through Kiwix

Status: accepted, 2026-11-19

## Context

`library/zim/` now holds 13 ZIM files, 57 GB: Wikipedia plus the practical and textbook files. A ZIM
file usually carries its own full-text index, so it can be searched without building ours (the brief
rules out an own index over Wikipedia). Search must give passages, not whole articles, with a link Ihor
can open (story 2.3), and must work for any set of ZIM files (story 2.1).

## Options

| Option | For | Against |
| --- | --- | --- |
| A. kiwix-serve over HTTP | one server serves every ZIM, searches them and serves each article as a page Ihor can open from a citation | a separate service; its search results need parsing |
| B. Read the ZIM files in our process (python-libzim) | no server, direct access to the full-text index | no pages to open from a citation, so kiwix-serve would be needed anyway |
| C. Our own vector index over the ZIM files | meaning search over Wikipedia too | indexing 57 GB is far beyond V1, and the brief rules it out |

## Decision

A, kiwix-serve in Docker, serving every ZIM in `library/zim/` except the ones turned off in the config.

For each question:

1. The English keywords (ADR 0003) go to the full-text search of every ZIM that is turned on.
2. The top 3 articles of each ZIM are fetched; their HTML is turned into plain text and split by
   section, then into passages the same way as the books (ADR 0004).
3. The fetched passages are scored against the question with the bge-m3 meaning vector, and the best
   30 go to the reranker (ADR 0005), next to the book passages.
4. Each passage keeps its article title, its ZIM, its section and the link to that article on the
   local Kiwix server.

## Consequences

- The articles are not indexed by us; only the passages of the fetched articles are embedded, at
  question time, on the GPU.
- A ZIM without a full-text index is flagged by the ZIM list command (story 2.1) and skipped in search.
- The numbers (3 articles per ZIM, 30 passages) are starting values; the search eval and the 15 s limit
  tune them, and with many ZIM files the searches run at the same time.
- If Kiwix is down, the answer comes from the books and says so (story 2.3).
