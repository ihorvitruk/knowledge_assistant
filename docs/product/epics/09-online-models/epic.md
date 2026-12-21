# Epic 9: Online models

Status: released in V1.1: 20 of 22 acceptance criteria met, 2 partly met (`docs/release/v1.1.md`)

Next to the local model, the assistant can answer with an online model: Google AI Studio (Gemini) first.
Ihor picks the provider and the model for each question, sees which ones are online, and knows what leaves
the laptop when he picks one. The local model stays, so the assistant still works offline.

Only the model calls move (the answer, the keywords, the judge). The embeddings, the reranker, the book index,
Wikipedia, the chat store, tracing and the UI stay on the laptop.

## Stories

- [9.1 Choose the provider in one place](stories/9.1-choose-the-provider-in-one-place.md)
- [9.2 Answer with Gemini](stories/9.2-answer-with-gemini.md)
- [9.3 Pick the provider and the model in the chat](stories/9.3-pick-the-provider-and-the-model-in-the-chat.md)
- [9.4 Compare the providers on the evals](stories/9.4-compare-the-providers-on-the-evals.md)
- [9.5 Set up an online provider from the README](stories/9.5-set-up-an-online-provider-from-the-readme.md)

## Out of this epic

Other providers as their own stories (Groq, OpenRouter, Cloudflare Workers AI and others that speak the same
protocol are a config block, added when wanted), the Claude API and other paid plans, embeddings or the reranker
in the cloud, entering a key in the UI, keys per user, sending earlier messages of a chat, streaming.
