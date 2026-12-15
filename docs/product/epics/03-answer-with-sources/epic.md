# Epic 3: Answer with sources

Status: released in V1: 10 of 13 acceptance criteria met, 3 partly met (`docs/release/v1.md`)

One LLM call writes the answer from the reranked passages of both sources, in the question's language,
with every claim tied to a citation, or says "I don't know".

## Stories

- [3.1 Answer from the found passages only](stories/3.1-answer-from-the-found-passages-only.md)
- [3.2 Say "I don't know"](stories/3.2-say-i-dont-know.md)
- [3.3 Show the sources](stories/3.3-show-the-sources.md)
- [3.4 Handle sources that disagree](stories/3.4-handle-sources-that-disagree.md)
- [3.5 Ignore instructions inside the sources](stories/3.5-ignore-instructions-inside-the-sources.md)

## Out of this epic

Streaming the answer into the chat (V1.1), follow-up questions that use the earlier chat
(in V1 each question stands alone), answers from the model's own knowledge.
