# Lesson 10: Rerank both sources

Plan step 10. ADR 0005 (bge-reranker-v2-m3 in our own code, on the GPU), stories 1.4 (search the books) and 2.3 (search and
read the articles: "Wikipedia passages and book passages go into the same reranker").

By the end of this lesson `uv run knowledge_assistant search "question in any language"` searches the books and Wikipedia
together and prints the **top 8 passages in one list**, ranked by one reranker, each with its source, its citation or its link,
and the seconds that each stage took. The commands `search books` and `search wiki` still work on one source.

All numbers were measured on this laptop on 2026-11-24 on the real index (10,917 passages of 21 books), the real ZIM files
and `qwen3.8:27b` in Ollama, with the models already in Ollama's memory.

## Theory in short

What is done here and what for. The details follow in the next part.

**The problem.** After steps 7 to 9 there are two lists of candidates and no way to merge them. A book passage has a *rank-fusion
score* (0.0167 at best: it only says "first"), a Wikipedia passage has a *cosine similarity* (0.6 or 0.7). They are on different
scales, so sorting them together by score would be meaningless. And both scores come from a **bi-encoder**: the embedding model
reads the question and the passage *separately* and compares two vectors. That is fast and good at finding candidates, and
not exact, because the question and the passage never "meet" inside the model.

**The step.** A **cross-encoder** reads the question and one passage *together*, as one text, so every word of the question can
attend to every word of the passage, and gives one number. It is slower (one pass of the model for each pair, nothing can be
prepared in advance) and much more exact. So it is used only on a short list: a cheap, wide search first, an expensive,
accurate ranking second, the same two-stage shape as lesson 8. Our reranker is **bge-reranker-v2-m3**, the architecture of bge-m3
with a one-number head, loaded by our own code (about 100 lines, like the embedder) and run on the GPU.

**The pipeline.**

1. The question goes to the books (30 candidates, hybrid search) and, with English keywords made by the language model, to Wikipedia (30
   candidates). The language model works *while* the books are searched, because neither needs the other.
2. The list of candidates is **cleaned**: the same text from two sources is kept once.
3. The reranker scores every candidate against the question, in batches on the GPU.
4. The best 8 are kept, but a passage that repeats the end of a better passage of the same document is skipped, because the passages of
   a section overlap by design (lesson 4) and the overlap would fill several places of the top.

**What we learned.** Earlier steps left four problems for this one, and each had a measured fix:

- *Embedding at question time was the largest cost* (one question embedded 732 passages in 18.8 s). Now each article gives at most 20 passages
  and all articles together at most 150: about 3 s, whatever the question.
- *Wikipedia and MDWiki return the same article*, cut into passages differently, so exact comparison does not find the copies. Comparing runs of
  6 words finds them (a passage is a copy when 60% of its runs were already seen). 6 to 43 passages per question were copies.
- *Overlapping passages* took 1 or 2 places of the top 8 in 4 of 5 questions; now they are skipped.
- *Noise from the word search* is handled by the reranker: a passage found only by words, or only by luck, has a low score and falls out.

**Speed.** The reranker scores 30 passages in 0.75 s on the GPU (7.9 s on the processor). A whole search takes **5.5 to 6.5 s**, of which
Wikipedia is about 3 s, the reranker 1.5 s, the books 0.2 s and the keywords 1 s run at the same time as the books. The whole *command*
including the start of Python and the loading of the two models takes 13.8 to 14.8 s: inside the limit of 15 s, but only just. The API of
step 17 keeps the models loaded.

**Mistakes to avoid:** sorting scores from different scales together; reranking *all* candidates of a huge collection (a cross-encoder
cannot be prepared in advance); cutting a long article by position and not by relevance; trusting exact string equality to find copies;
trusting a reranker's absolute score as if it were comparable between questions (below).

## Theory in detail

### Bi-encoder and cross-encoder

The embedding model (lesson 5) is a **bi-encoder**: it turns a text into one vector, *independently* of any other text. The vector of
each of the 10,917 passages was computed once and stored; at question time only the question is embedded and the nearest vectors are
found. This is what makes search over a large collection fast: the expensive work is done in advance. The price is that all the information
about a passage must fit in 1,024 numbers *before* the question is known.

A **cross-encoder** takes the *pair* as the input:

```text
<s> question </s></s> passage </s>
```

(`<s>` and `</s>` are XLM-RoBERTa's start and separator tokens; the tokenizer file already has this template for a pair.) The transformer's
self-attention runs over the whole sequence, so the model can see that the "it" in the question is the "water" in the passage, that a
negation changes the meaning, that the number asked about is the number given. The output is one number for the pair. Nothing can be
precomputed, because the input contains the question; the cost is one model pass for every (question, candidate) pair. For 60 candidates of
about 450 tokens each that is 1.5 s on this GPU; for the whole library it would be hours. So the cross-encoder is the second stage
and the bi-encoder (with the word search) is the first.

| | Bi-encoder (bge-m3) | Cross-encoder (bge-reranker-v2-m3) |
| --- | --- | --- |
| Input | one text | the question and one passage together |
| Output | a vector of 1,024 numbers | one number |
| Prepared in advance | yes: stored in Qdrant | no |
| Cost for N candidates | one question pass + a fast vector search | N passes of the whole model |
| Good at | finding candidates in millions | ordering a few dozen exactly |

### The model

bge-reranker-v2-m3 is bge-m3's body (XLM-RoBERTa, 24 layers, trained on many languages) with a **classification head** on the first token: a
dense layer, `tanh`, and a layer with one output. In `transformers` this is `XLMRobertaForSequenceClassification` with one label. The output
is a **logit**: large and positive for a passage that answers the question, negative for one that does not. We pass it through a sigmoid
so the score is between 0 and 1; the order is the same as the order of the logits. The file is 2.3 GB (`model.safetensors`); a test uses
a tiny random model of the same shape so no download is needed.

`rerank/model.py` does what `embeddings/model.py` does for bge-m3: it reads the tokenizer file, encodes each (question, passage) pair, pads the batch to its
longest text (the texts are sorted by length first, so little work is wasted), runs the model in `float16` on the GPU (`mps`), and returns
the scores in the order of the passages. Three details:

- **The question is never cut.** The limit is 512 tokens for the pair. If a pair is longer, the *passage* is cut at its end (`only_second` truncation),
  because a passage of about 400 tokens normally fits and the question is the thing being asked.
- **The scores do not depend on the batch**: a test scores a passage alone and with others, and with different batch sizes, and gets the same number.
- **`float16` on the GPU gives the same scores as `float32` on the processor** to three decimals (measured on 30 real passages, same order).

### Candidates from two sources

Both sources only collect candidates now:

| | Books | Wikipedia |
| --- | --- | --- |
| First stage | hybrid search in Qdrant: meaning and words, fused by rank | full-text search of each ZIM, then meaning score of the passages of the articles found |
| Candidates | 30 (`[search] candidates`) | 30 (`[wiki] passages`) |
| First-stage score | rank fusion: 0.0167 at best | cosine: about 0.5 to 0.7 |
| Needs the language model | no | yes, for the keywords |

The first-stage score is kept and printed (`first search: meaning #4, words #3` for a book, `meaning score 0.602` for Wikipedia) so that a reader
can see what the reranker changed. The final score is the reranker's alone.

`search/combined.py` joins them. It runs the keywords call of the language model in a second thread while the main thread searches the
books: both wait on other processes (Ollama, Qdrant), not on the processor, so there is no cost. Then it searches Wikipedia with the keywords. The GPU is
used by one thread at a time.

### Cleaning the candidates

**Duplicates.** The same text reaches the list in two ways. A passage of a book may also be on Wikipedia (rare). And **Wikipedia and MDWiki
share many articles**: MDWiki (a medical encyclopedia) is made from Wikipedia's medical articles. Their text is nearly the same, but the passages
start and end in different places, because the articles are cut at different headings. Two passages are then *not* equal strings and an equality check finds
nothing. What survives re-cutting is **runs of words**: take every run of 6 words (a *shingle*) of a passage; a copy of a passage has most of its runs in
the original. A passage is called a copy when 60% of its runs are already in a passage that was kept. The first ZIM in Kiwix's order keeps its
passage (here MDWiki came before Wikipedia for *Snakebite*; the text is the same, only the citation differs; preferring Wikipedia is a possible later rule).
Two passages that only share a few words are not copies (a test). This is done *before* embedding, so a copy is not even embedded. The same exact-text check also runs on the
joined list, for a book against Wikipedia.

**Caps on what is embedded.** The embedding of Wikipedia passages was the largest cost of step 8. Two caps now bound it:

1. at most `passages_per_article = 20` of one article, those that share the most words with the keywords first, then in article order;
2. at most `max_embedded = 150` of all articles together, the articles taking turns (the first passage of every article, then the second of every article, and so on),
   so a long Stack Exchange page cannot take the whole budget.

At about 50 passages a second the budget costs about 3 s at most. We measured what the caps cost in quality, because the first choice was wrong:

| `passages_per_article` | Passages embedded | Wikipedia stage | Total | What happened |
| --- | --- | --- | --- | --- |
| 8 (first try) | 88 | 1.9 s | 4.4 s | two good passages of *Water purification* (*Pretreatment*, *Filtration*, scores 0.43 and 0.28) were never embedded |
| 100 (no real cap) | 191 | 4.0 s | 6.9 s | all found |
| 20, budget 150 (chosen) | 150 | 2.7 s | 5.1 s | *Pretreatment* found, *Filtration* cut by the budget |

A cap by keyword overlap is a weak filter when every section of the article mentions the subject ("water" is in all of them). A better filter before
embedding is possible (the word weights of bge-m3, or a cached vector for articles seen before) and is left for the evals to justify.

**Overlapping passages.** Passages of one section overlap by about 50 tokens (whole sentences, lesson 4). If two neighbours are both relevant, they come
out as two results that share a few sentences. After the ranking, a passage is skipped when the end of a better passage *of the same document* (the
same book file or the same article) appears in it (or the other way round): the last 40 characters of the plain text are looked for. The skipped
passage gives its place to the next candidate. It costs a little: the new text of a skipped neighbour is not shown; it would be if its own score were
the best of the section, which is the case a later step could handle by merging neighbours.

### The result

```text
1. rerank 0.9843   [wiki]   (first search: meaning score 0.715)
   MDWiki Medical Encyclopedia: Snakebite
   http://localhost:8080/content/mdwiki_en_all_maxi_2025-11/Snakebite
   Snakes bite, both as a method of hunting, ...
2. rerank 0.9735   [books]   (first search: meaning #4, words #3)
   "ATP 3-50.21 Survival", Headquarters, Department of the Army, p. 48 (file: atp-3-50-21-survival-2018.pdf)
   ...
```

A book result carries its citation (story 1.3), a Wikipedia result its ZIM, article, section and link (story 2.3). Under the list: how many passages
were left out and why, what could not be used (a source that is down, ZIM files without an index), and the seconds of each stage against the 15 s limit.

### If one source is missing

Story 2.3 says that when Kiwix is down the answer still comes from the books, and says so. So `search_all` catches the failure of each source on its own and writes
a *note* ("Wikipedia was not searched: no answer from kiwix-serve", "the books were not searched: ... index the books first"), and the other source
answers. Only when neither can be searched is it an error, with the way to start the services. Wikipedia that is up but finds no article gives the note "Wikipedia had nothing".

## What the code does

- `rerank/model.py`: `Reranker.load(folder, device, batch_size, max_length)` and `Reranker.score(question, passages)`; `RerankerMissing`, whose message lists
  the files and the `curl` commands. The folder is `models/bge-reranker-v2-m3/` (`config.json`, `tokenizer.json`, `model.safetensors`; not in Git).
- `search/combined.py`: `search_all(...)`: runs the two searches (the keywords in a thread), cleans, reranks, skips overlaps, and returns a `Combined` with
  the ranked results, the counts, the notes and the seconds of each stage. It takes functions, so the tests use fakes and no model.
- `search/combined_report.py`: the lines that are printed.
- `wiki/search.py`: the shingle check for copies, `passages_per_article`, `max_embedded`, and the counts `duplicates` and `capped`.
- `cli.py`: `search "question"` is `search all "question"` (the source is left out when both are wanted); `--top`, `--keywords`, `--full`. A small fix on the way:
  `--top 0` was silently taken as the default; it is now refused.
- Settings: `models.reranker`, `models.rerank_max_length` (512), `wiki.passages_per_article` (20), `wiki.max_embedded` (150).
- 45 new tests (the reranker on a tiny model, the combining with fake sources, the caps and copies in the Wikipedia search, and the command), 458 in all.

## Measured on this laptop

Five questions, in three languages, on the real data. Seconds are those printed by the command; "command" is the whole process measured by `time`.

| Question (language) | Embedded | Keywords (with the books) | Wikipedia | Rerank | **Search** | Command |
| --- | --- | --- | --- | --- | --- | --- |
| river water safe to drink (English) | 150 | 1.3 (0.2) | 2.9 | 1.5 | **5.7 s** | 14.4 s |
| a snake bites me (English) | 144 | 1.2 (0.2) | 3.6 | 1.6 | **6.4 s** | 14.7 s |
| stop bleeding without a bandage (another language) | 94 | 1.3 (0.2) | 2.6 | 1.7 | **5.5 s** | 13.9 s |
| boiling point at 3000 m (English) | 124 | 0.9 (0.2) | 3.1 | 1.5 | **5.5 s** | 13.8 s |
| finding north without a compass (another language) | 146 | 1.2 (0.2) | 3.6 | 1.6 | **6.5 s** | 14.8 s |

- The limit is met: the search takes 5.5 to 6.5 s, and even the whole command with its start-up takes under 15 s. The rest of the command's time, about 7 to 8 s, is the start of Python and
  PyTorch and the loading of the two models (1.4 s).
- **A cold language model is the exception.** The first question after Ollama had unloaded `qwen3.8:27b` waited **18.3 s** for the keywords (the model was loaded into memory), and the search took 22.5 s,
  over the limit. Ollama keeps a model for 5 minutes after the last call, so this happens after a pause. The fix belongs to step 17 (keep the model warm) and step 15 (the engine comparison).
- Question 3 (another language) had 43 copies found, because MDWiki and Wikipedia both answered a first-aid question.

## What the real searches show

- **Books and Wikipedia compete fairly.** For the river-water question the top 8 were 6 Wikipedia and 2 book passages, because the 21 books hold little on purifying river water (best
  book passage found only by the word search). For the snake question there are 3 book passages in the top 8 between the Wikipedia ones, and the top 8 scores lie between
  0.89 and 0.98: all are good answers.
- **The reranker reorders the first stage a lot.** For the question in another language the book passage that the meaning search put first came third, and one that it put third
  came eighteenth of 30. Whether this is better than the fused rank is a matter for the search eval (step 12 and 13), not for us to guess here.
- **Absolute scores are not comparable across questions.** The top score is 0.98 for the snake question, 0.98 for the boiling-point question, 0.57 for the river-water question, 0.58 and 0.21 for the two
  questions in other languages. We cannot tell from five questions whether the low ones come from the language (a question in one language over English passages) or from a library that has weak answers
  to the question. Either way a *minimum score* below which a passage is dropped (ADR 0005 leaves this to the eval) cannot be one number chosen by hand: the eval must show one that works for all
  languages and for questions with no answer in the library. Today nothing is dropped by score.
- **Noise from the word search.** Lesson 7 found that for a question in another language the word search added unrelated passages (a form, a passage on Pluto) at the top of the fused list. In our
  runs with the reranker none of such passages reached the top 8. For the other-language questions of this lesson the word search had no match at all (`words #-`), so the noise did not come up; the case needs the eval's questions.

## What this does not do

- **No answer yet.** The passages are printed, not given to a language model (step 11).
- **No minimum score.** Whether to drop weak passages, or to say "I don't know", is for the evals and for Epic 3.
- **No eval.** The numbers here are of one laptop and five questions: they show the time and some behaviour, not the quality of the ranking (steps 12 and 13).
- **Qwen3-Reranker is not tried** against bge-reranker-v2-m3 (ADR 0005 says to try it in the eval).
- **The passage is scored without its title or section.** Adding "Article > Section" in front of a Wikipedia passage may help a short passage; it is a thing to try in the eval.
- **A copy keeps the first ZIM, not the best source.**
- **The model must be warm.** A cold `qwen3.8:27b` makes the first question exceed 15 s.

## Check

The services must be running (`docker compose up -d`), Ollama must have `qwen3.8:27b`, and the reranker's files must be in `models/bge-reranker-v2-m3/`:

```bash
mkdir -p models/bge-reranker-v2-m3
for f in config.json tokenizer.json model.safetensors; do curl -L -o models/bge-reranker-v2-m3/$f https://huggingface.co/BAAI/bge-reranker-v2-m3/resolve/main/$f; done
```

```bash
uv run knowledge_assistant check
```

Search with a question in English. Look at the sources (`[books]` and `[wiki]`), at the scores, which fall from the first to the last, and at the line of seconds at the bottom:

```bash
uv run knowledge_assistant search "What should I do if a snake bites me?"
```

The same in your own language (the keywords for Wikipedia are made in English; the books are searched by meaning). Compare the scores with the English question:

```bash
uv run knowledge_assistant search "<what should I do if a snake bites me?, in your language>"
```

Read a whole passage and see its citation, or give the keywords yourself and see that the model is not asked:

```bash
uv run knowledge_assistant search "What should I do if a snake bites me?" --top 1 --full
uv run knowledge_assistant search "What should I do if a snake bites me?" --keywords "snakebite first aid"
```

See what the first stage ranked, with no reranker, and compare with the order above:

```bash
uv run knowledge_assistant search books "What should I do if a snake bites me?" --top 8
```

Look at what the caps do: embed everything, and compare the seconds and the top 8:

```bash
KA_WIKI__PASSAGES_PER_ARTICLE=100 KA_WIKI__MAX_EMBEDDED=1000 uv run knowledge_assistant search "How do I make river water safe to drink?"
```

Stop Kiwix and see that the books still answer, and that the result says why:

```bash
docker compose stop kiwix
uv run knowledge_assistant search "How do I make river water safe to drink?"
docker compose start kiwix
```

The tests, which use fakes and a tiny model and need no service:

```bash
uv run pytest -q
```

## Interview angle

**What is the difference between a bi-encoder and a cross-encoder, and why use both?**

A bi-encoder embeds the query and each document separately into vectors and compares them; the document vectors are computed once and stored, so search is a fast nearest-neighbour
lookup over millions. A cross-encoder reads the query and one document together, so every query word can attend to every document word, and outputs a relevance score; it is more accurate
and cannot be precomputed, so it costs one model pass per candidate. Use the bi-encoder to *retrieve* a few dozen candidates and the cross-encoder to *rerank* them. The first stage decides what can be found, the second the order.

**Why do you need a reranker when you already have hybrid search?**

Two reasons. The first-stage scores are not relevance: a fused rank score or a cosine says how near two vectors are, and cannot be compared between sources with different scales (here the books and Wikipedia). And vectors
compress a passage before the question is known, so the order of the top is rough. A reranker scores each (question, passage) pair on one scale, which both orders the top better and puts different sources in one list.

**How many candidates do you rerank, and how do you choose?**

It is a trade of recall against latency. The cost is linear in the number of candidates (here 60 pairs take 1.5 s on the GPU), and recall rises with more candidates but with diminishing returns. Start from a round number (30 from each source), measure the
latency in a trace, and tune with an eval that measures whether the right passage is in the top k (hit@k) for different candidate counts.

**How do you find duplicate documents in a retrieval system?**

Exact equality is not enough when copies are cut differently. Compare *shingles*, the runs of n words: a copy has most of its shingles in the original, whatever the boundaries. Use a share threshold (here 60% of a passage's runs), do it before the expensive steps (embedding,
reranking) so copies are not paid for, and test the opposite case (texts that only share a few words must not be merged). For very large collections, MinHash and locality-sensitive hashing make the same check scalable.

**Why skip overlapping passages in the results?**

Chunks overlap on purpose, so a thought on a boundary is whole in one of them. But two neighbours that are both relevant then fill two places with the same sentences, which wastes the context of the answer model. After reranking,
skip a passage that repeats the end of a better one from the same document and take the next candidate. Merging neighbours into one passage is the other option.

**A reranker gives 0.98 for one question and 0.2 for another. Can you set a minimum score?**

Not from one number without evidence. Rerankers are trained to *order* passages for one query; the absolute value depends on the question, its language and the passages. Here the top score ranged from 0.98 to 0.21 over five questions. A threshold has
to be chosen on an eval set with questions in several languages and questions with no answer in the library, and it may need to be relative (a fraction of the best score) and not absolute.

**How do you keep search inside a latency budget?**

Measure each stage, then spend the budget where the quality is bought: bound the work of the stage that has no natural limit (here the embedding of Wikipedia passages: a cap per article and a budget in all), run stages that wait on different resources at the same time (the language model for
the keywords while the books are searched), and keep the models loaded. Also say the part of the budget you did *not* control: here the start-up of the process and a cold language model.

**What happens when one of the sources is down?**

Each source is searched in its own `try`, its failure becomes a note in the result ("Wikipedia was not searched: ..."), and the other source answers; only when all sources fail is it an error. The user then knows that the answer rests on part of the library, which matters for trust.
