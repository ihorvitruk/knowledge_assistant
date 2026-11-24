# Lesson 4: Splitting books into passages

Plan step 4. Stories: 1.3 (keep what a citation needs). ADR 0004 (passages of about 400 tokens, with an
overlap, ending on a sentence).

By the end of this lesson `uv run knowledge_assistant passages` cuts every book in the library into
passages of about 400 tokens, each with the title, the author, the file and the page or section it came
from, and reports how they came out. Nothing is stored yet: step 5 turns the passages into vectors and
step 6 puts them in the index.

All numbers were measured on this laptop on 2026-11-24 with the 21 PDF books in the library.

## Theory in short

What is done here and what for. The details follow in the next part.

**The problem.** Search looks for the few paragraphs that answer a question, not for a book. So each book is cut into
**passages**, and each passage gets one vector. A passage on one topic gets a sharp vector; a whole book gets a blur. The size
is a trade-off: small passages are precise and cite exactly but may lack context; large ones keep context but blur topics and
fill the answer model's prompt (which is slow, lesson 2). We start at **400 tokens**, about a page, as a setting that the search
eval will tune.

**Tokens, counted as the embedding model counts them.** "400 tokens" means 400 tokens of bge-m3, so we load its tokenizer file
and count with it. Technical words split into several pieces (`pneumothorax` is 4 tokens), so a medical book has more tokens
per word than ordinary text.

**The algorithm** (sentence packing): cut the text into sentences; pack whole sentences into a passage up to the target;
repeat the last sentences of one passage at the start of the next (**overlap**, 50 tokens), so a thought on a boundary is whole
in at least one; join a short tail (under 100 tokens) to the passage before it. A PDF book is one stream, so a passage can cover
two pages and is addressed by a range (`48-49`); EPUB and DOCX are cut inside each section and never across a heading.

**Cleaning the text of a PDF.** Running headers, footers and page numbers repeat on the pages around; a short line at the page
edge that repeats on neighbouring pages (ignoring digits) is removed. Lines are joined, and a word split by a hyphen at a line
end is repaired. To trust a rule that deletes text, look at what it deleted.

**A lesson in method.** The first sentence splitter passed all tests and then did not finish on the real library: it was
quadratic. Test with data of real size and watch how the time grows when the input doubles.

**Measured:** 21 books, 10,917 passages, median 386 tokens, 91% between 350 and 400, 11.4 s.

**Mistakes to avoid:** guessing the size instead of measuring it; counting characters or words instead of the model's tokens;
cutting sentences in half; leaving page headers in the middle of sentences; testing only on small inputs.

## Theory in detail

### Why a book is cut into passages

The search in step 7 does not look for a book; it looks for the few paragraphs that answer a question.
That fixes what we store. Each **passage** gets one vector from the embedding model, and a question finds
the passages whose vectors are closest to its own. Three things push the passage size in different
directions:

- A vector is one point for the whole passage. A passage that covers one topic gets a vector that means
  that topic. A passage that covers five topics gets a blurred average that matches none of them well.
- The answer model reads the passages in its prompt. Lesson 2 measured that reading a long prompt is
  slow: 71 tokens a second here. Eight passages of 390 tokens are about 3,100 tokens of prompt, which is
  about 45 seconds before the first word.
- A passage is also what a citation points to. A passage should be small enough that a reader can check
  it in a few seconds.

### Choosing the size

| | Small passages (100 to 200 tokens) | Large passages (800 tokens or more) |
| --- | --- | --- |
| Precision | high: each vector means one thing | low: several topics are blurred in one vector |
| Context | little: the sentence before the answer may be cut off | much: the whole explanation is there |
| Index size | more vectors to store and search | fewer |
| Answer prompt | room for many passages | a few passages fill the budget |
| Citation | exact | vague |

We start at **400 tokens**, as ADR 0004 says: about a page of text, enough for an explanation and small
enough to hold one idea. It is a starting value. The search eval (steps 12 and 13) will tune it by
measuring how often the right passage is found.

The number is a setting, so changing it needs no code. The same book, `chap1` of the Ship Captain's
Medical Guide, cut at different settings:

| Target | Overlap | Passages | Median size |
| --- | --- | --- | --- |
| 200 | 25 | 129 | 187 tokens |
| 400 | 50 | 65 | 384 tokens |
| 800 | 100 | 32 | 784 tokens |
| 400 | 0 | 60 | 383 tokens |

Halving the target doubles the passages. The overlap costs about 8% more passages here.

### Counting tokens the way the embedding model does

"400 tokens" means 400 tokens of the model that reads the passage, here bge-m3 (ADR 0004). Each model
has its own tokenizer and the counts differ, so we load the tokenizer file of bge-m3 and count with it:

| Text | Words | Tokens |
| --- | --- | --- |
| `The tourniquet should be applied two to three inches above the wound.` | 12 | 17 |
| `pneumothorax` | 1 | 4 (`pneu`, `mot`, `hora`, `x`) |

A rare or technical word splits into several pieces, so a medical or physics book has more tokens per
word than ordinary text. The library has 15.4 million characters and the passages hold 4.13 million tokens (the overlap is
counted twice), about 3.7 characters per token. The rule of 4 characters per token used in step 3 gave 3.86 million, and so 9,650
passages. The real tokenizer gives 10,917.

The tokenizer is one file, `tokenizer.json`, 16.3 MB, under the MIT license. It was downloaded once from
the model's page into `models/bge-m3/`, which Git ignores; after that, counting works offline. A
tokenizer file can also ask for padding or for cutting long texts, either of which would change the counts;
this file has neither, and the code switches both off anyway.

### Chunking strategies

| Strategy | How it cuts | Good | Bad |
| --- | --- | --- | --- |
| Fixed size | every N characters or tokens | trivial | cuts words and sentences in half |
| Recursive splitter | tries paragraph breaks first, then sentences, then words, until a piece fits | adapts to the text | still the size decides, not the meaning |
| **Sentence packing** (ours) | fills a passage with whole sentences up to the target | never cuts a sentence | needs a sentence splitter |
| Structure-aware | cuts at headings and sections | passages follow the author's structure | needs headings, which a PDF lacks |
| Semantic | starts a new passage where the meaning changes, found with embeddings | passages are about one topic | slow, and needs the embedding model while cutting |
| Small-to-big | searches small passages, hands the answer model the bigger text around them | precise search and rich context | more moving parts |

We use sentence packing, and structure-aware cutting where the format has structure. We keep the rest as
options for later, to be tried with the evals and not by guessing.

### The algorithm

1. **Sentences.** The text is cut into sentences. A passage then ends where a sentence ends.
2. **Packing.** Sentences go into a passage until the next one would pass the target size. A sentence
   longer than the target (a long list, a run-on) is cut at a space.
3. **Overlap.** The next passage starts with the last sentences of the one before, as many as fit in the
   overlap (50 tokens). A thought that falls on a boundary then appears whole in at least one of the two.
4. **Tail.** A short tail (under 100 tokens) is joined to the passage before it, so there are no crumbs.

A small example with a target of 40 tokens and an overlap of 20, sentences A to F of 10 tokens each:

```
passage 1:  A  B  C  D
passage 2:        C  D  E  F      (C and D repeat: the overlap)
```

For a PDF the whole book is one stream of text, because a sentence often runs from one page to the next.
So a passage can cover two pages, and its address is a range: `pp. 48-49`. For an EPUB or a DOCX each section
under a heading is cut on its own, and a passage never crosses a heading; its address is the heading trail.

### Cutting text into sentences

An English sentence ends at `.`, `?` or `!`, but a full stop does not always end one: `Dr. Smith`, `e.g.`,
`J. R. R. Tolkien`, `fig. 4`, `7.5`. The splitter uses a rule of thumb. A full stop followed by a space and
then something that is not a lower-case letter ends a sentence, unless the word before it is a known
abbreviation or a single capital letter. A blank line always ends one. The rule is wrong now and then, and a
mistake only moves a boundary by a few words. We chose it over a language library, which would add a
dependency and its data for a small gain, and the evals will show whether it matters.

### Running headers and footers

Step 3 found that a PDF page carries its header, footer and page number as ordinary text. Cut into
passages, they would sit in the middle of sentences that continue from one page to the next:
for example `Chapter 2 2-8 ATP 3-50.21` in the middle of a sentence.

The rule: a short line at the top or the bottom of a page that appears, ignoring digits, on at least two other
pages among the five before it and the five after it is a running header or footer. A window of neighbours is used and not the whole
book, because a running title changes with the chapter, and some books alternate between a left and a right
header. The rule looks only at the first and last two lines of a page, and only at short lines.

What it removed, from the real books:

| Book | Lines removed | Examples |
| --- | --- | --- |
| ATP 3-50.21 | 416 (6.1%) | `Chapter 1`, `6HSWHPEHU ATP 3-50.21 1-1` (the garbled date), `Food`, `Appendix A`, 11 blank pages |
| College Physics 2e | 2,382 (3.5%) | `Access for free at openstax.org` (832 times), `94 2 • Problems & Exercises` |
| Anatomy and Physiology 2e | 1,598 (2.8%) | `Access for free at openstax.org` (670), chapter titles with page numbers |
| Ship Captain's Guide, chap 7 | 180 (5.0%) | `WITHDRAWN` and `PUBLICATION` (a watermark, 62 times each) |
| SAS Survival Handbook | 895 (3.8%) | page numbers (498), running titles such as `CAMP CRAFT` |

To trust a rule that deletes text, look at what it deleted. In all five books not one long line that ends
with a full stop, that is, not one real sentence, was removed. Over the whole library 8,980 lines went.

### Repairing the text of a PDF page

A PDF page comes as lines of text broken wherever the page broke them. Lines of a page are joined with a
space, and a word split by a hyphen at the end of a line is repaired: `min-` and `utes` become `minutes`,
while `Anglo-` and `Saxon` keep their hyphen. A real finding: PDFium writes a hyphen that fell at a line
end, as in `self-aid`, as the character U+FFFE and drops the line break. 968 of these were in the library.
The reader turns them back into hyphens.

### A bug that only real data finds

The first version of the sentence splitter passed every test and then ran for more than 400 seconds on the
library. To decide whether a full stop followed an abbreviation, it copied the whole text up to that point
and searched it. That is fast for a paragraph and quadratic for a book, which has 4 million characters and
tens of thousands of full stops. Each doubling of the text made it four times slower. The fix looks only at
the 40 characters before the full stop: 4,000 sentences went from 11 seconds to 0.009 seconds, and the whole
library from "does not finish" to 11 seconds. A test now cuts a text of 1.7 million characters and fails if
it takes more than 5 seconds. The lesson: test with data of the real size, and watch how time grows when the
input doubles.

## What the code does

- `books/cleanup.py`: removes running headers and footers from PDF pages. The reader calls it. A `Book`
  now says how many lines were removed.
- `passages/sentences.py`: the sentence splitter.
- `passages/tokens.py`: loads the tokenizer and counts tokens, many texts at a time.
- `passages/chunker.py`: `make_passages` turns a `Book` into `Passage` objects. A passage has the book's
  file, title and author, the kind and location (a page, `12-13`, or a heading trail), the text, the token
  count (counted again on the final text) and its number.
- `passages/report.py` and the `passages` command: the report, `--show N` for sample passages, and the
  `cite as:` line that shows how a citation will read.
- Settings: `[passages]` (`target_tokens`, `overlap_tokens`, `min_tokens`) and `[models]` (where the model
  files are). The settings must make sense together: an overlap that is not smaller than the target stops
  the program at start.
- 56 new tests. The chunker is tested with a counter that counts one token per word, so the sizes are exact;
  the command is tested with a tiny tokenizer made in the test.

## Measured on this laptop

| | |
| --- | --- |
| Books | 21, none skipped |
| Passages | 10,917, with 4.13 million tokens in all |
| Size | median 386 tokens, 95th percentile 400, largest 484 |
| In the band 350 to 400 | 90.8% |
| Under 150 tokens | 54 passages (0.5%) |
| Over 400 tokens | 256 (2.3%): a short tail that was joined, or the pieces of a long sentence |
| End with `.` `?` or `!` | 95.1% |
| Time | 11.4 s for the whole library |

The passages that do not end with a full stop end in a heading, a list item or a table row.

## What this does not fix

These are visible in the real passages and are not solved. The retrieval evals will say which of them
matter:

- **Formulas are missing.** A physics exercise reads `What is the force on the charge located at in Figure
  18.48(a) given that ?`: the symbols were not in the text layer of the PDF.
- **The table of contents** of each OpenStax book is cut into passages like any other text. It matches
  questions about chapter names and says nothing useful.
- **List bullets** come out as the letter `z` in the ATP manual (827 times) or as nothing.
- **OCR mistakes** in the SAS Survival Handbook, a scan with a text layer added by a program: `horizon/al`,
  `(he game trail`. Search that needs exact words will miss them; search by meaning will mostly not.
- **Titles in citations** are still the problem from step 3. A citation reads `"Chapter 1", Hawkins, Katrina
  L Ms CTR USARMY TRADOC, pp. 48-49` for the ATP manual, and `"mcga-shs_capt_guide_chap1"` for each chapter of
  the Ship Captain's Guide. A way to set the title and author of a book is still needed.

## Check

The tokenizer was downloaded once, by this command. It is already in place, so this is for a clean clone:

```bash
mkdir -p models/bge-m3 && curl -L -o models/bge-m3/tokenizer.json https://huggingface.co/BAAI/bge-m3/resolve/main/tokenizer.json
```

Count tokens as the model does:

```bash
uv run python -c "from tokenizers import Tokenizer; t = Tokenizer.from_file('models/bge-m3/tokenizer.json'); print(t.encode('pneumothorax', add_special_tokens=False).tokens)"
```

It prints four pieces. Now cut the whole library:

```bash
uv run knowledge_assistant passages
```

One line for each book with its passages and tokens, then the totals: 10,917 passages, a median of 386
tokens, and how many lines of headers were removed.

Look at real passages from one book, with the citation line each one would get:

```bash
uv run knowledge_assistant passages "library/books/ship-captains-medical-guide-22nd-edition/mcga-shs_capt_guide_chap1.pdf" --show 3
```

For each sample, check that it begins at the start of a sentence, ends at the end of one, and that the
page in `cite as:` is right. Open the same PDF at that page and compare the text:

```bash
open "library/books/ship-captains-medical-guide-22nd-edition/mcga-shs_capt_guide_chap1.pdf"
```

See what the settings do. Each of these changes one setting for one command only:

```bash
KA_PASSAGES__TARGET_TOKENS=200 KA_PASSAGES__OVERLAP_TOKENS=25 uv run knowledge_assistant passages "library/books/ship-captains-medical-guide-22nd-edition/mcga-shs_capt_guide_chap1.pdf"
KA_PASSAGES__TARGET_TOKENS=800 KA_PASSAGES__OVERLAP_TOKENS=100 uv run knowledge_assistant passages "library/books/ship-captains-medical-guide-22nd-edition/mcga-shs_capt_guide_chap1.pdf"
```

The first gives about 129 passages, the second about 32, against 65 at the defaults. An overlap that is too
large is refused at start:

```bash
KA_PASSAGES__OVERLAP_TOKENS=400 uv run knowledge_assistant passages
```

Last, run the tests:

```bash
uv run pytest -q
```

## Interview angle

**Why are documents cut into passages for retrieval?**

An embedding gives one vector to a whole text, so the vector means whatever the text is mostly about. A
passage on one topic gets a sharp vector that a question can match; a whole book gets a blur. Retrieval also
has to fit the answer model's prompt, which has a limited budget, and a citation needs something small
enough to check.

**What are the trade-offs of chunk size?**

Small chunks give precise vectors and exact citations, but each may lack the context that makes the answer
clear, and there are more vectors to store. Large chunks keep the context but blur several topics into one
vector and fill the prompt quickly. The right size depends on the documents and the questions, so it is
chosen by measuring retrieval quality on reference questions, not guessed.

**What is overlap for, and what does it cost?**

A thought that falls across a boundary is cut in two, and neither half may match a question well. Repeating
the end of one chunk at the start of the next means the thought appears whole in at least one. The cost is
a larger index and the same sentences returned twice: about 8% more passages here.

**Why count tokens with the embedding model's tokenizer and not characters or words?**

The model's limit and its behaviour are defined in its own tokens, and tokenizers differ. A technical word
such as `pneumothorax` is one word and four tokens, so a medical book has more tokens per word than ordinary
text. Counting with the real tokenizer makes "400 tokens" mean 400 tokens for the model that reads them.

**How do fixed-size, recursive, semantic and structure-aware chunking differ?**

Fixed-size cuts every N units and can split a sentence. Recursive splitting tries the largest natural
break first (paragraph, then sentence, then word) until the piece fits. Semantic chunking uses embeddings to
find where the meaning changes, which is slower but gives passages about one topic. Structure-aware chunking
follows headings and sections. They can be combined: we cut sentences into passages, inside sections where
the format has them.

**How do you remove page headers and footers from extracted PDF text, and how do you know the rule is safe?**

Find short lines at the page edges that repeat on neighbouring pages once digits are ignored; use a window of
neighbours, not the whole book, because running titles change with the chapter. To know it is safe, look at
what it removed, with counts and examples, and check for damage: here, no long line ending with a full stop,
that is, no real sentence, was among the 8,980 removed.

**Your code passed its tests but was far too slow on a real book. What happened and how do you prevent it?**

An operation done once per full stop copied the whole text each time, so the work grew with the square of the
text length. Small test inputs hid it. It was found by running on real-sized data and watching how the time
grew when the input doubled. The prevention is a test with realistic input size and a time limit, and a habit
of asking what each operation costs when the input is a thousand times larger.

**How would you evaluate a chunking strategy?**

Keep a set of questions with the passages a careful reader finds by hand. For each setting of the strategy,
run retrieval and measure how often those passages are in the top results (hit@k). Change one setting at a
time, as the table above does for size and overlap, and compare the numbers. That is what the evals in steps
12 and 13 do.
