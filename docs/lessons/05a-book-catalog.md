# Lesson 5a: The book catalog

Plan step 5.1, between steps 5 and 6. Stories: 1.3 (keep what a citation needs).

By the end of this lesson every book has a title and an author for its citations, found **without anyone typing
them**: a catalog file you may write, and a local model that reads the first pages of any book that still lacks
one, with a check that what it reports is really printed there. `uv run knowledge_assistant catalog` shows each
title and author and where it came from; `catalog --fill` runs the model. This was an open problem since lesson
3, and it had to be solved before step 6, because the index stores the title and the author with every passage.

All numbers were measured on this laptop on 2026-11-24 with the 21 PDF books in the library.

## Theory in short

What is done here and what for. The details follow in the next part.

**The problem.** A citation names the book. A wrong title is wrong in every passage of that book, fixing it later means
rebuilding the index, and a wrong title looks like a fact. The real library gave `Chapter 1` for the ATP manual, a whole file name
for the SAS handbook and `mcga-shs_capt_guide_chap7` for a chapter. So the title and the author must be settled before step 6.

**Where a title can come from**, from the most to the least trusted: a catalog a person writes; the file's own metadata (when
usable); a local model that reads the first pages, checked by code; the file name. It is a **fallback chain**, and each book
records *where its title came from*, so the weak ones can be counted and found.

**Automatic, without trusting the model.** A cheap rule finds books that need help (a file-name or weak title, no author). The
local model is given the first pages, the folder and the file name and told to *copy, not remember*, and to say `null` when
nothing is printed. **Code then checks every claim:** it is kept only if it really appears in the text the model was given.
Anything made up is refused and reported. Answers are cached in `library/catalog.auto.json` with the file's size and
modification time, so an unchanged book is never asked twice. A title you write in `library/catalog.toml` always wins; writing
it is optional, for corrections.

**The catalog file.** TOML: an entry per book path (patterns allowed), with `title` and `author`; later entries override earlier
ones field by field. It is checked strictly when read (a typo like `titel` stops the program), while an entry that matches no
file is only reported. It is ignored by Git (personal data); `catalog.example.toml` is committed.

**Measured:** 21 books, model alone: 16 titles found, 4 from the files, 1 still a file name; about 4.5 minutes. Not one made-up
answer got through. Limits: the check proves a title is *printed*, not that it is right or free of OCR mistakes; chapter files have
no title page.

**Also learned:** a chapter file's page numbers restart, so the chapter goes in the title; a citation's page is the PDF page, not
the printed one; Ollama's MLX engine has no structured output, so we ask for JSON in the prompt and parse it; heavy imports
(PyTorch) must be lazy, which took `--version` from 6.5 s to 0.47 s.

**Mistakes to avoid:** trusting a model's answer without checking it against the source; recording a value without its source;
silently ignoring a typo in a file a person edits; a heavy import at the top of a module every command loads.

## Theory in detail

### Why this cannot wait

A citation under an answer names the book. If the title is wrong, it is wrong in every passage of that book: 342
passages for the ATP manual, 755 for the SAS handbook. Fixing it after the index is built means rebuilding the
index. And a wrong title is worse than no title: it looks like a fact.

This is what the library gave us before the catalog:

| Book | Title the citation would show | Author |
| --- | --- | --- |
| ATP 3-50.21 | `Chapter 1` | `Hawkins, Katrina L Ms CTR USARMY TRADOC` (the person who made the PDF) |
| SAS Survival Handbook | the whole file name, 121 characters | none |
| Ship Captain's Guide, chapter 7 | `mcga-shs_capt_guide_chap7` | none |
| College Physics 2e | `College Physics 2e` (right) | none |

### Where a title can come from

There are four sources, and they differ in how far they can be trusted:

| Source | Trust | Example |
| --- | --- | --- |
| A person who knows the book | high, but it costs effort | "ATP 3-50.21 Survival", from its cover |
| The file's own metadata | mixed: right for the OpenStax books, wrong for ATP, empty for the others | `Chapter 1` |
| The local model, reading the first pages, checked by code | good where the pages print it | `ATP 3-50.21 SURVIVAL` |
| The file name | low, but it is always there | `mcga-shs_capt_guide_chap7` |

The reader takes them in this order: the catalog you write; the file's metadata if it is usable; what the model
found; the file name. It is a **fallback chain**, the same idea as the settings of lesson
0 (environment, then file, then defaults). And each book records **where its title came from**: `catalog`,
`metadata` or `file name`. That makes the weak ones easy to find: the `catalog` command counts the books that still
show a file name, and says so. Recording the source of a value, not only the value, is a habit worth keeping
whenever data comes from several places.

### Data you extract and data you declare

A program can extract facts from files, but some facts are not in the files, or are wrong there. For those, the
reliable way is to let a person state them, in a small file the program reads. The catalog is that file:
`library/catalog.toml`. The rule is simple: what is written in the catalog wins over everything else.

Other places the same information could live, and why not:

| Option | Why not |
| --- | --- |
| Edit the metadata inside each PDF | changes the books, needs a tool for each format, and a re-download undoes it |
| A file next to each book (`book.pdf.toml`) | one file more for every book, and the information is scattered |
| A database | a program to run for a list of twenty lines |
| **One catalog file** | one place, readable, can be edited in any editor |

### The format

The catalog is a TOML file. Each entry is the path of a book inside `library/books/`, in square brackets and
quotes, and below it the title and the author. Both are optional: write only what the file gets wrong. This is the
real catalog's first entry:

```toml
["atp-3-50-21-survival-2018.pdf"]
title = "ATP 3-50.21 Survival"
author = "Headquarters, Department of the Army"
```

An entry can be a **pattern**, which names many books at once. All four OpenStax books have the right title but no
author, so one line names them all:

```toml
["openstax-*.pdf"]
author = "OpenStax"
```

**Entries apply from the top down, and a later entry overrides an earlier one, field by field.** That is how the
Ship Captain's Medical Guide, which is one PDF for each chapter, is written: a pattern first, which gives all the
chapters their author, then an entry for each chapter, which gives it its title.

```toml
["ship-captains-medical-guide-22nd-edition/*.pdf"]
author = "UK Maritime and Coastguard Agency"

["ship-captains-medical-guide-22nd-edition/mcga-shs_capt_guide_chap7.pdf"]
title = "The Ship Captain's Medical Guide, 22nd edition, chapter 7: Other diseases and medical problems"
```

A simple rule keeps it predictable. The cost of a pattern is that a later, broader pattern can override a
specific entry by mistake; the rule "specific entries go after general ones" is what prevents it.

### Making it automatic

A catalog that a person writes and reviews does not scale: every new book would need a manual step, and the
person is the slowest part. The goal is that adding a book to the folder is all that is needed. So the work is split:

1. **A cheap rule** decides whether a book needs help: its title is only the file name, or a weak one (`Chapter 1`,
   `Untitled`, `Microsoft Word - report.doc`, a bare number), or it has no author.
2. **The local model reads, it does not remember.** For such a book it is given the first three pages (about 800
   tokens), the folder and the file name, and is asked to copy the title and the author as printed, to use `null`
   when they are not printed, and never to use what it remembers about the book. A title from memory is a guess, and a
   guess in a citation looks like a fact.
3. **Code checks the answer.** A claim is kept only if it really is in the text the model was given: the pages, the file
   name and the folders. A title must appear as a whole phrase; a list of authors, name by name. Anything the model made
   up, rewrote or pieced together from two places is refused, and the run says `not printed in the book`. Text is
   compared without case, quotes or punctuation (`Captain's` and `Captains` are the same), so a harmless change of
   style is not a reason to refuse.
4. **The answer is remembered** in `library/catalog.auto.json`, a cache that Git ignores. Each entry records the size and
   the modification time of the file it was made for, so a book that is replaced is asked about again, and an unchanged
   book is never asked twice. Even "nothing found" is remembered. The file is plain JSON; delete it and the program
   asks again.
5. **A title you write always wins.** Writing it is now optional: it is for correcting the model, or for what the book
   does not print.

When it runs: now, on demand, with `catalog --fill`. The `index` command (step 6) runs the same code for every new or
changed book, so that "put a book in the folder and index" is the whole process.

#### What was measured

All 21 books, with the catalog that was written by hand switched off, so that only the model worked:

| | First instructions | Final instructions |
| --- | --- | --- |
| Time | 4 min 31 s (about 13 s a book) | about the same |
| Books with a usable title | 8 | 20 of 21 |
| Made-up answers refused | 0 | 0 |
| SAS handbook author | `JOHN 'LORY' WISEMAN` | `John 'Lofty' Wiseman` |
| Chapter files of the Ship Captain's Guide | 13 of 16 got nothing | 15 of 16 got the book's title |

The first run showed two weaknesses and each led to a change:

- **A copied mistake.** The cover of the SAS handbook is a scan with a text layer made by a program, which read
  `lOfTY` as `LORY`. The model copied what it was given, and the check passed it, because it *is* in the text. A check
  that compares with the text cannot find an error that is in the text. The fix was to tell the model that the file name is
  given too, and to prefer the clearer spelling; the file name says `Lofty`, and it is evidence.
- **Chapters have no title page.** A chapter file starts in the middle of the book, so the pages print no title. The folder
  name does name the book, so the model may use it. At first it returned the folder name as it is written
  (`ship-captains-medical-guide-22nd-edition`), which also passes the check, so a rule in code refuses an answer that is
  written like a file name (no spaces, no capitals, words joined by hyphens), and the instruction asks for a normal title.

What remains imperfect:

- The 15 chapters got the book's title in two slightly different spellings (`The Ship Captain's Medical Guide` and
  `Ship Captain's Medical Guide 22nd Edition`), and one chapter still shows its file name. The model's wording varies from
  one call to the next even with the randomness switched off, because the pages it sees differ. The citation also
  shows the file name, which tells the chapters apart. The entries in the catalog you write give consistent titles.
- The author lists of the textbooks are long (ten names for Anatomy and Physiology). They are right, and verified.
- The model's output is not forced into a shape. Ollama's MLX engine, which runs this model, answers a request for structured
  output with `501 - structured output is unavailable`. So the prompt asks for one JSON object, the reply is parsed (it may be
  wrapped in a code block or in words), and a reply that is not JSON is asked for again once. The same limit applies to
  step 9.

### One file for each chapter

A guide split into chapter files has a problem for citations. The page numbers start again in each file, so
"p. 12" alone does not say which chapter. The fix is to put the chapter in the title: the citation reads
`"The Ship Captain's Medical Guide, 22nd edition, chapter 7: ...", p. 33`. The titles of the chapters came from
the publisher's own page, and the edition is named because that edition has been withdrawn and replaced by a
later one, which a reader of the citation should know.

The page in a citation is the **page of the PDF file**, as a PDF viewer numbers it, not the number printed on the
paper page. A textbook has a preface and a table of contents before page 1, so `p. 841` may be printed as page
800-something. The number in a citation is the one that opens the right page in a viewer.

### Checking a file that a person edits

A hand-written file will have mistakes, and a mistake that is ignored is worse than one that stops the program.
The catalog is checked when it is read:

- A key that is not `title` or `author`, such as `titel`, is an error that names the entry and the key.
- A title that is not text, or an empty one, is an error.
- A line outside any entry (a forgotten `["book.pdf"]` heading) is an error that says what to write.
- A file that is not valid TOML is an error with the line number.

A different kind of problem is not an error: an entry that matches no file. A book may have been moved or deleted
on purpose, so the `catalog` command only reports it: `catalog: 'no-such-book.pdf' matches no file`. The rule: stop
for what is certainly wrong, and report what may be intended.

### Personal data and public code

The catalog lists the books in your library, which is personal, and this repository may be public. So the
catalog is ignored by Git, like `config.toml` and the books themselves, and a template,
`library/catalog.example.toml`, is committed instead. It explains the format with made-up books. The same pattern
as `config.example.toml`: the shape of the file is shared, the content is yours.

### A cost we found by accident: imports

While writing this step we noticed that `knowledge_assistant --version` took 6.5 seconds and printed a PyTorch
warning. The command never used the model. But `cli.py` imported the embedding code at the top, and that
imports PyTorch, which is slow to load. Every command paid for it, including the `catalog` command.

The fix is a **lazy import**: only the `embed` command imports the model code, inside its own function, when it
runs. `--version` dropped from 6.5 s to 0.47 s. A test now starts a fresh Python, imports the command-line
module, and fails if PyTorch was loaded. The rule: a heavy library is loaded by the code that needs it, at the
moment it needs it, and not by everything that happens to share a file with it.

## What the code does

- `books/catalog.py`: `load_catalog` reads and checks the file; `Catalog.apply` gives a book its title and author
  and marks them as coming from the catalog; `Catalog.unmatched` finds the patterns that match no book. A missing
  file is an empty catalog.
- `Book` has two new fields, `title_from` and `author_from`, which the PDF, EPUB and DOCX readers fill in.
- `read_library` takes the catalog. A part of the library can be read with entries that still name books by
  their path in the whole library.
- `books/auto.py`: the weak-title rule, the cache (`AutoStore`) and its freshness check. `books/titles.py`: the instructions
  to the model, the check that a claim is printed (`is_printed`), `suggest` for one book and `fill` for all that need it, which
  saves after each book so a stopped run keeps its work. `llm.chat_json` asks for a JSON object (no thinking, no randomness).
- The `catalog` command and its report: for each book two lines (where the title comes from and the file; then the
  title and the author, never cut), then the totals, how many books can still be filled in, a warning for the books that
  show a file name, the entries that match nothing, and a hint if there is no catalog file. `catalog --fill` runs the model
  and prints what it found for each book, and what it said that was not printed.
- `books --dry-run` and `passages` use the catalog, so `cite as:` shows the final citation.
- The settings `[library] catalog` and `catalog_auto` name the two files.
- 91 new tests since step 5 (the catalog, the automatic titles, the JSON chat, the report).

## After the catalog you write

| Book | Citation |
| --- | --- |
| ATP 3-50.21 | `"ATP 3-50.21 Survival", Headquarters, Department of the Army, pp. 99-100` |
| SAS Survival Handbook | `"SAS Survival Handbook, Revised Edition", John 'Lofty' Wiseman, pp. 285-286` |
| Ship Captain's Guide, chapter 7 | `"The Ship Captain's Medical Guide, 22nd edition, chapter 7: Other diseases and medical problems", UK Maritime and Coastguard Agency, p. 33` |
| College Physics 2e | `"College Physics 2e", OpenStax, p. 841` |

The catalog report for the whole library, with the catalog you write: 21 books, 17 titles from the catalog, 4 from the files,
none from the file name. Without it, the model alone gives 16 titles, 4 come from the files, and 1 is still a file name.

## What this does not fix

- The author of the OpenStax books is the publisher, `OpenStax`, and not the people who wrote them; their names are on
  the title page of each book. A citation can be made more exact by writing them in the catalog.
- The facts in the catalog were read from the books' own title pages and from the publisher's page. A catalog that a
  person writes can be wrong too; it is simply wrong in one place that is easy to find and correct.
- The check proves that a title is printed in the book. It does not prove that it is the right title, or that the text is
  free of mistakes. The model can pick a running header (`THE SHIP CAPTAIN'S MEDICAL GUIDE`) for a chapter's title, and it
  was not seen to invent a title in 42 questions, but the check would be the only defence if it did.
- Long author lists make long citations. Shortening a list to `Betts et al.` is a presentation choice for step 19.
- The page in a citation is the PDF page, not the printed one, as explained above.

## Check

Look at every book's title and author, and where they come from:

```bash
uv run knowledge_assistant catalog
```

At the end it says how many books can still be filled in automatically. Do it:

```bash
uv run knowledge_assistant catalog --fill
```

With the catalog you wrote already covering every book, it says `nothing to fill`. To see the model work on its own, point
the command at a catalog file that does not exist (this changes one setting for one command), and use a copy of the cache:

```bash
KA_LIBRARY__CATALOG=/nonexistent/catalog.toml KA_LIBRARY__CATALOG_AUTO=$(mktemp -u) uv run knowledge_assistant catalog --fill
```

It takes about 4 and a half minutes for the 21 books and prints, for each, the title and the author it found, and anything it
said that is not printed in the book (so it was refused). Run the same command with the same temporary name again, and the
second run asks nothing. The cache that a normal run keeps is `library/catalog.auto.json`: open it, and delete it to make the
program ask again.

It reads all the books, so it takes about 10 seconds. Each book has two lines: `[catalog]`, `[metadata]`, `[auto]` or
`[file name]` and the file, then the title and the author. At the end: `21 books: 17 titles from the catalog, 4 from the
files, 0 from the file name`.

See a citation that comes from the catalog, for a book split into chapter files:

```bash
uv run knowledge_assistant passages "library/books/ship-captains-medical-guide-22nd-edition/mcga-shs_capt_guide_chap7.pdf" --show 1
```

Look at the `cite as:` line. Then open that PDF and go to the page it names, to check that the page is the PDF page.

See what a mistake in the catalog does. These use a copy of the catalog in a temporary file and leave yours alone:

```bash
BAD=$(mktemp)
printf '["atp-3-50-21-survival-2018.pdf"]\ntitel = "x"\n' > "$BAD"
KA_LIBRARY__CATALOG="$BAD" uv run knowledge_assistant catalog
rm "$BAD"
```

It stops with a message that names the entry and the key. Now an entry that matches no book:

```bash
GONE=$(mktemp)
printf '["no-such-book.pdf"]\ntitle = "x"\n' > "$GONE"
KA_LIBRARY__CATALOG="$GONE" uv run knowledge_assistant catalog | tail -4
rm "$GONE"
```

It lists the entry as matching no file, and counts the books that now show their file name.

Check the start-up time, which was 6.5 seconds before the lazy import:

```bash
time uv run knowledge_assistant --version
```

Last, run the tests:

```bash
uv run pytest -q
```

## Interview angle

**Where do citation details come from, and what do you do when the file's metadata is unreliable?**

From the best source available, in order: a person who knows the book, then the file's own metadata, then the file
name. The program applies them as a fallback chain, so a statement from a person wins over anything extracted. A
small hand-written file is enough for that: the metadata of real files is often empty or wrong (here a manual's
PDF named its title `Chapter 1`).

**Why record where a value came from?**

A value that arrives from several sources is only as good as the weakest one, and without the source you cannot
tell which values are weak. Recording the source (catalog, metadata, file name) lets the program count and list
the weak ones, and lets a person decide what to fix.

**How strictly should a program check a file that a person edits?**

Strictly, and at the start, with a message that names the file, the entry and the mistake. A typo that is silently
ignored (`titel` for `title`) means the person's change does nothing and they do not know why. Stop for what is
certainly wrong. Report, but do not stop for, what may be intended, such as an entry that matches no file because
a book was moved.

**Glob patterns with ordered overrides, or one explicit entry per file?**

Patterns are short when many files share a value, and the real library used one for 15 chapters of the same
publisher. Their risk is that a broad pattern can override a specific one by mistake, so the rule has to be simple
and fixed: apply from the top down, later wins, field by field. Explicit entries are verbose but unambiguous. Allowing
both, with a clear order, gives the short form where it is safe.

**Why do lazy imports matter in a command-line tool?**

A command pays for everything its module imports before it runs, even if it never uses it. A heavy library such as a
machine-learning framework can take seconds, so a trivial command like `--version` becomes slow, and may print the
library's warnings. Importing it inside the function that needs it moves the cost to the command that uses it. It is
worth protecting with a test, because an innocent import at the top of a file brings the cost back.

**A citation says page 841, but the page shows 803. Is the citation wrong?**

Not necessarily: it is the page number as a PDF viewer counts, which includes the front matter, and the printed
number is different. The number that opens the right page in a viewer is the useful one for checking, and the
documentation should say which one is meant.

**How do you use a language model to extract facts from a document without trusting it?**

Make it read, not remember: give it the text, tell it to copy, and let it say `null` when the text does not contain the answer.
Then verify in code that what it returned really occurs in the text it was given; a claim that cannot be found is refused, and the
refusal is reported. This turns a guess that sounds right into a quote that can be checked. It does not catch an error that is in
the source text (an OCR mistake is copied faithfully), and it cannot create what is not there, so a human override must be possible.

**The API says "structured output is unavailable". What do you do?**

Not every serving engine can constrain the output to a schema. Then the prompt describes the format, the reply is parsed leniently
(the model may wrap the JSON in a code block or in words), the result is validated, and a reply that fails is asked for again once.
Set the randomness to zero and turn thinking off, which makes a short extraction faster and steadier. Then keep the validation in code,
because the format is now only requested, not guaranteed.

**You changed the prompt twice. How do you know it got better and did not just change?**

Run the old and the new instructions on the same inputs, on the cases that failed, and compare the outputs side by side. Here the same
five books went through both: one author spelling was fixed, and chapter files went from nothing to the book's title. Then run the whole
set again, so that a change that fixes some cases does not break others. A small set shows direction, not statistics: the proper
measure is the eval set, which comes in step 12.

**Why remember the model's answers, and what makes a remembered answer out of date?**

Calling a model costs seconds for each item, and the answer will not change while the input does not. So the answers are stored,
keyed by the thing they describe, together with a stamp of the input they were made for. Here the stamp is the file's size and modification
time. When the stamp no longer matches, the answer is treated as absent and the question is asked again. Storing "nothing found" too
prevents asking the same hopeless question every run.

**How do you document a file format that holds personal data in a public repository?**

Keep the real file out of version control, and commit an example with made-up content and comments that explain
each field. The format is shared and the content stays private; here `catalog.toml` is ignored and
`catalog.example.toml` is committed, the same as `config.toml` and `config.example.toml`.
