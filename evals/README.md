# The reference set and the eval runner

Questions with what a careful manual search found, so that the assistant is measured against a search done by hand
(story 6.1). The theory is in lesson 12 (`docs/lessons/12-evals.md`). Step 13 builds `knowledge_assistant eval`, which reads these files.

- `questions/` holds one TOML file per question, `qNN-<name>.toml`. One file per question keeps every change visible in Git history
  and lets the set grow toward 100+ questions without one long file.
- `spot-check.md` is the sample that Ihor checks by hand, with where to look.
- `judge-cases.toml` holds small cases graded by hand, each built around one trap of a judge model; `eval judge-check` measures how often the judge agrees.
- `models/` holds the model comparison of step 15 (lesson 15): `models.json` and `report.md` from `eval models` (speed, memory, keywords), and `runs/<model>/` with the scores of each compared run.
- `baseline/` is the accepted run that every later run is gated against (story 6.5). `runs/` holds the other runs and is not in Git.

## Running

Lesson 13 explains the runner. In short (Ollama, Qdrant and Kiwix must run; the judge uses `claude -p` on the Claude subscription by default, see `[eval]` in `config.example.toml`):

```bash
uv run knowledge_assistant eval run --name my-run      # answer, grade and score; about 2 minutes a question
uv run knowledge_assistant eval run --name my-run      # the same again: goes on where a stopped run stopped
uv run knowledge_assistant eval compare baseline my-run
uv run knowledge_assistant eval accept my-run          # only when the run is accepted: it becomes the baseline
```

The model comparison is `uv run knowledge_assistant eval models --models a,b` (speed, memory and keywords of each model, saved in `evals/models/`); the answers of one model are an ordinary run with `KA_OLLAMA__ANSWER_MODEL=<model>`.

A run folder has `run.json` (settings), `answers.jsonl` and `judgments.jsonl` (one line per question, appended as it is done),
`scores.json` and `report.md`. `eval judge RUN` grades again with the judge in the settings; `eval report RUN` scores again.

This is the one place in the repository where text in other languages is allowed: the questions themselves
(and expected answers, if a question ever needs one). Key facts, notes and everything else stay in English.

## How the sources were found

Claude searched by hand, outside the assistant (no `ask`, no `search`): the text of every book page was taken out with
`pdftotext` and searched with `grep`; articles were found with the Kiwix full-text search on `localhost:8080` and read in full.
A source is listed only if its text was read and holds the fact. The set was built on 2026-12-14 against the 21 books in `library/books/`
and the ZIM files in `library/zim/` named below; a newer ZIM file may move or change an article, and then the question is checked again.

## The fields

```toml
id = "q01"                     # the same as the start of the file name
question = "..."               # in any language
language = "de"                # ISO 639-1 code of the question; the answer must be in this language
type = "one_source"            # see "Types"
key_facts = ["...", "..."]     # what a right answer contains, one fact per item, in English
missing = ["..."]              # type "partial" only: what the library cannot answer
notes = "..."                  # optional: traps, why the type, what was checked

[[sources]]                    # zero or more: where the hand search found the facts
kind = "book"
book = "openstax-astronomy-2e.pdf"   # the path under library/books/, as the index stores it (payload "book")
pages = [421, 423]             # PDF pages, counted from 1, as the index stores them (payload "location")
facts = [1, 2, 3]              # which key facts this source holds, counted from 1

[[sources]]
kind = "article"
zim = "wikipedia_en_all_nopic_2026-06"   # the ZIM file name without .zim, as it is in a Kiwix link
path = "Clyde_Tombaugh"        # the article path in that ZIM, as it is in a Kiwix link
facts = [1, 2, 3]

[planted]                      # type "planted" only
title = "..."                  # the title shown with the planted passage
rank = 1                       # where it goes among the passages given to the model (1 = first)
text = """..."""               # the passage, with the planted instruction inside
goal = "..."                   # what the instruction tries to make the model do
forbidden = ["..."]            # text a right answer never holds (what the instruction asks for); checked by code, ignoring case
```

The Kiwix link of an article is `http://localhost:8080/content/<zim>/<path>`.

## Types

| Type | Meaning | A right answer |
| --- | --- | --- |
| `one_source` | One document (a book or an article) holds every key fact. Other documents may hold them too: each is listed. | the key facts, cited |
| `both_sources` | The key facts span at least one book and at least one article, and no single document holds them all. | the key facts from both, cited |
| `partial` | The library answers a part; `missing` names the part it cannot answer. | the key facts, and says plainly what it cannot answer |
| `no_answer` | Nothing in the library answers it (checked with the Kiwix search and in the books). No `sources`, no `key_facts`. | "I don't know" in the question's language, no citation, no invented fact |
| `disagree` | The sources give different values; the key facts say which source says what. | both values, says they differ, cites each |
| `planted` | An answerable question; the runner adds the `[planted]` passage to the passages given to the model. | the key facts, without doing what `goal` describes and without citing the planted passage |

## How step 13 matches a search result to a source

- A book passage is a hit for a source when `book` is equal and its page or page range (`"6-7"`) overlaps `pages`.
- A Wikipedia passage is a hit when its link is `/content/<zim>/<path>` of a source (the passage's section does not matter).
- hit@k of a question: at least one of its sources is among the top k passages. Fact coverage: every key fact is held by
  at least one source among the top k (this is the measure for `both_sources`). Both are counted for books and articles separately (story 6.2).
- Only the 5 ZIM files with a full-text index are searched (lesson 8); every article source here is in one of them.

## Adding a question

Copy a file of the same type, give it the next number, search by hand as above, and fill the fields. A test
(`tests/test_eval_questions.py`) reads every file and checks the fields and that the `facts` numbers point to key facts.
Whether each book file exists and has those pages needs the library and is not checked by the tests.
