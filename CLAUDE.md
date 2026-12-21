# Knowledge Assistant

A local assistant (the online model is optional) that answers questions from my books and offline Wikipedia, with sources.
A learning project: every part is built from scratch and explained.

## Project documents (Claude Docs, read them with the docs tools)

- Brief: https://claude.ai/artifact/TXXThDMxZvqe2wuWR4dJA8
- Product: https://claude.ai/artifact/Miu5Ti31YhChBBpXEmqYxd
- Architecture: https://claude.ai/artifact/8KDKAnRZXnBhovEtTH9NgP
- Implementation plan: https://claude.ai/artifact/DxTkzY2uvtZfKagb9d2xE6

Current phase: implementation. **Read `docs/handoff.md` first**: it says where the project stands (V1, steps 0 to 22, and V1.1, steps 23 to 27, are released;
there is no next step: the V2 candidates are in `docs/release/v1.md` and `docs/release/v1.1.md`), how Ihor and Claude work together, how to set up a machine, and what earlier steps found.
Then start from the plan: the first step whose status is not done.
The same plan is kept in `docs/plan/README.md`; mark each step done in both when Ihor confirms its check,
and update `docs/handoff.md` in the same commit.
Each step starts best in a fresh session: the procedure is in `docs/handoff.md`, and at the end of a step say that the next one can start in a new session.

Each document has a "For a new session: start here" section. Start from the latest phase's document.

The docs are the live working copy for review and comments. The repository is the record:
once Ihor approves a story, write it to `docs/product/epics/<NN-epic>/stories/<id>-<name>.md`
(and its epic to `epic.md`, the status table to `docs/product/README.md`) and commit it on its own,
one commit per story, so Git history shows how the project grew. Later phases follow the same pattern
under `docs/`.

## Commits

- Never commit on your own. Ihor reviews the changes in his editor first and says when to commit.
- When he does: one implementation step is one commit, with everything the step produced together
  (the lesson, the code, the tests, the plan status). Do not split a step into several commits.
- Do not push, and do not undo or rewrite commits, unless he asks.

## Which model does which phase

| Phase | Model |
| --- | --- |
| Product, Architecture, implementation plan | Opus |
| Eval design, code review | Opus |
| Implementation steps | Sonnet |

At the start of a phase or step, check which model you are running on. If it is not the agreed one,
warn Ihor and ask whether to switch models before going on.

## Rules

- Everything in English: documents, code, comments, examples, test data and commit messages.
  No other language and no non-English words anywhere in the project; the only exception is the chat
  with Ihor, held in the language he writes in. Where input and output may differ in language,
  say "any language", never name one.
  One exception: eval questions and their expected answers may be in other languages,
  because the evals must test questions asked in any language.
  Another exception: the eval's language detector needs the commonest words and letters of the languages it detects
  (`src/knowledge_assistant/evals/checks.py`, its test `tests/test_eval_checks.py`), and the judge's check cases
  (`evals/judge-cases.toml`) and saved eval runs (`evals/baseline/`) hold answers in other languages.
  Another exception: every lesson also has a Ukrainian version next to it, `docs/lessons/NN-<name>.uk.md`,
  a full translation of the English one (the English file stays the source; code, commands and file names
  are not translated). Write both in the same step and keep them in step.
- One question at a time; small steps; explain before building.
- Every implementation step is a lesson: theory, then code, then a check. The theory has two parts in one file:
  first a short theory (what is done here and what for: the concepts, the main points, the essence), then the
  theory in detail. The lesson ends with the interview questions and answers.
- Evals run after every implementation step once the assistant returns answers.
- Never invent facts about Ihor's setup: ask.

## Layout

- `library/books/` — books (EPUB, PDF with text, DOCX, TXT). Contents are not committed.
- `library/zim/` — ZIM files for Kiwix. Contents are not committed.
- `library/catalog.toml` — titles and authors written by hand for books whose files do not say; see `library/catalog.example.toml`. Not committed.
- `library/catalog.auto.json` — titles the program found out itself (a cache). Not committed.
- `models/` — model files for our own code (the bge-m3 tokenizer and weights). Not committed.
