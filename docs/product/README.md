# Product

Epics and user stories with acceptance criteria for V1 and V1.1 (epic 9).
V1.1 (epic 9) was released on 2026-12-19, report [`docs/release/v1.1.md`](../release/v1.1.md). V1 was released on 2026-12-15: every criterion was checked, and the acceptance report with the evidence is
[`docs/release/v1.md`](../release/v1.md). In the story files a ticked box is met; an unticked one says whether it is partly met or not met.
The live working copy for review and comments is the Product doc:
https://claude.ai/artifact/Miu5Ti31YhChBBpXEmqYxd

These files are the record: each approved story is written here and committed on its own,
so Git history shows how the product grew.

| # | Epic | What it delivers | Status |
| --- | --- | --- | --- |
| 1 | [Book library](epics/01-book-library/epic.md) | books in `library/books/` are indexed once and re-indexed when they change | released (V1: 13/14 met, 1 partly met) |
| 2 | [Wikipedia search](epics/02-wikipedia-search/epic.md) | search in every configured ZIM, with keywords translated into English | released (V1: 10/11 met, 1 partly met) |
| 3 | [Answer with sources](epics/03-answer-with-sources/epic.md) | an answer in the question's language, with citations, or "I don't know" | released (V1: 10/13 met, 3 partly met) |
| 4 | [Chat](epics/04-chat/epic.md) | past chats, new chat, model choice, what was searched and found | released (V1: 12/12 met) |
| 5 | [Rating](epics/05-rating/epic.md) | a rating on each answer that feeds the evals | released (V1: 9/9 met) |
| 6 | [Evals](epics/06-evals/epic.md) | the reference set from manual searches, metrics, baseline, gate | released (V1: 20/23 met, 2 partly met, 1 not met) |
| 7 | [Tracing](epics/07-tracing/epic.md) | time, tokens and every search step for each answer | released (V1: 11/16 met, 4 partly met, 1 not met) |
| 8 | [Setup](epics/08-setup/epic.md) | a README and a few commands that start everything | released (V1: 8/9 met, 1 partly met) |
| 9 | [Online models](epics/09-online-models/epic.md) | Gemini answers beside the local model; the picker shows what is online and what leaves the laptop | released (V1.1: 20/22 met, 2 partly met) |
