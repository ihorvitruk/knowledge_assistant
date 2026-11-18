# Knowledge Assistant

A fully local assistant that answers questions from my books and offline Wikipedia, with sources.
A learning project: every part is built from scratch and explained.

## Project documents (Claude Docs, read them with the docs tools)

- Brief: https://claude.ai/artifact/TXXThDMxZvqe2wuWR4dJA8
- Product: https://claude.ai/artifact/Miu5Ti31YhChBBpXEmqYxd

Each document has a "For a new session: start here" section. Start from the latest phase's document.

## Which model does which phase

| Phase | Model |
| --- | --- |
| Product, Architecture, implementation plan | Opus |
| Eval design, code review | Opus |
| Implementation steps | Sonnet |

At the start of a phase or step, check which model you are running on. If it is not the agreed one,
warn Ihor and ask whether to switch models before going on.

## Rules

- Documents and code in English; chat with Ihor in Ukrainian.
- One question at a time; small steps; explain before building.
- Every implementation step is a lesson: theory, then code, then a check.
- Evals run after every implementation step once the assistant returns answers.
- Never invent facts about Ihor's setup: ask.

## Layout

- `library/books/` — books (EPUB, PDF with text, DOCX, TXT). Contents are not committed.
- `library/zim/` — ZIM files for Kiwix. Contents are not committed.
