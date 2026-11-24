# Lesson 7: Hybrid book search

Plan step 7. ADR 0004 (both vectors in Qdrant, the two lists fused by rank in one query), ADR 0005 (the numbers of
candidates: 30 from each search, top 8), story 1.4.

By the end of this lesson `uv run knowledge_assistant search books "your question"` finds the passages that answer a
question, by meaning and by exact words together, and prints each with its citation, its score, and *where each of the two
searches ranked it*. No language model is involved: the search takes about 0.1 seconds after the process has started.

All numbers were measured on this laptop on 2026-11-24 on the real index (21 books, 10,917 passages).

## Theory in short

What is done here and what for. The details follow in the next part.

**The problem.** Each of the two vectors from lesson 5 is good where the other is weak. The **meaning** search (dense) finds
a passage that says it in other words, and works across languages, but it can miss an exact name, a number or an acronym.
The **word** search (sparse) finds exactly those, but knows no synonyms and shares nothing with a question in another language.
Story 1.4 asks for both: "any language" and "exact names, terms and numbers".

**Hybrid search.** Run both searches, take the best 30 passages of each, and merge the two lists into one. The merge cannot add
the scores: a cosine similarity (about 0.5) and a sum of word weights (about 0.13) are on different scales, and neither is a
probability. So we merge by **rank**, with **reciprocal rank fusion** (RRF): a passage gets `1 / (k + rank)` from each list it is
in, and the points are added. A passage near the top of *both* lists wins; a passage that is first in only one still gets
in. `k` (60) softens the difference between rank 1 and rank 2.

**One query.** Qdrant does the two searches and the fusion itself, in a single request (the Query API: two `prefetch` searches
and a fusion). The result is the top 8 passages with their citation details.

**What the command shows.** For each result the fused score and its place in each list (`meaning #1  words #3`, or `-` when a
search did not have it among its 30). This is how you see *why* a passage is there, and what each search adds.

**What we learned.** The words rescue passages that meaning ranks 6th or 7th (`MARCH algorithm`). For a question in another
language, the word search finds nothing real, only passages that share a few word pieces by accident, and the fusion lets that
noise into the top results. The fused score is a rank score, not a relevance: the **reranker** of step 10 reads the question and
each passage together and gives the real score.

**Speed.** The search itself is about 20 ms; embedding the question about 100 ms; the rest of the 7 s of the command is `uv`, Python
and PyTorch starting, which the API will pay once and not on every question.

**Mistakes to avoid:** adding scores from different searches; treating the fused score as a percentage; leaving out the word
search because "meaning is enough"; trusting the top result of a question in another language without a reranker.

## Theory in detail

### Why two searches

| | By meaning (dense) | By words (sparse) |
| --- | --- | --- |
| Finds | the same meaning in other words | the same words |
| Needs | nothing shared with the passage | words shared with the passage |
| Across languages | yes | no |
| Weak at | exact names, numbers, acronyms (a part number and a similar one look alike) | synonyms and paraphrases |

Lesson 5 showed both vectors for single texts. Here they search the whole index. A real case where each is needed: the
question `tourniquet` finds the same three passages by both searches, in a different order (the dense search puts the ATP manual
first, the sparse search the SAS handbook), and `Betts`, a surname, is first in both lists (the "About the Authors" page), but beyond that first
result the two lists disagree.

### Two kinds of word search

The best known word search is **BM25**. It scores a passage for a query by adding up, for each query word that is in the
passage: how rare the word is in the whole library (its **IDF**, so `tourniquet` counts for more than `the`), how often it occurs
in the passage (with diminishing returns, so ten occurrences are not ten times better than one), and a correction for the length
of the passage (a long passage has more chances to contain a word):

```
score(P, Q) = sum over words w of Q:  IDF(w) * f(w, P) * (k1 + 1) / ( f(w, P) + k1 * (1 - b + b * length(P) / average length) )
```

with `f` the number of times the word is in the passage, and the usual values `k1` = 1.2 and `b` = 0.75. All the numbers are
counted, none is learned.

The sparse vector of bge-m3 (lesson 5) plays the same role with **learned** weights: the model decides how much each word piece
of a passage matters, in its context. A search is then the dot product of two such vectors, which is the sum over the pieces the
question and the passage share. It is stored in Qdrant as an inverted index, a list for each word piece of the passages that
have it, so only those lists are read. We use the learned one, because the model already gives it for free with the meaning
vector, and ADR 0004 chose it for that reason. BM25 could be added later if the evals say it is better.

### Why the scores cannot be added

The meaning score is a cosine between vectors of length 1: in our searches the top results are around 0.5. The word score is a sum
of products of weights: around 0.13 at the top. Both numbers depend on the model and on the question, a long question has more words
to match and a higher word score, and neither is a probability (lesson 5). Adding them, or taking their average, mostly lets
whichever scale is larger decide. Scaling both to a common range first (normalising) helps, but the scaling depends on the best
and worst score of that one query, which is a poor measure, and a single very good result squeezes all the others.

**Ranks have no scale problem.** "Third in this list" means the same in every list. That is the whole idea of rank fusion.

### Reciprocal rank fusion (RRF)

For each passage, add up `1 / (k + rank)` over the lists it is in:

| Passage | In the meaning list | In the word list | Score with k = 60 |
| --- | --- | --- | --- |
| A | 1st | 3rd | 1/60 + 1/62 = 0.0328 |
| B | 7th | 1st | 1/66 + 1/60 = 0.0318 |
| C | 6th | 2nd | 1/65 + 1/61 = 0.0318 |
| D | 2nd | not there | 1/61 = 0.0164 |

(These are three real results for the question `MARCH algorithm`, and a fourth added for the picture; the numbers are
the ones the search printed.) Three properties:

- A passage in **both** lists beats one that is first in only one: the two searches agree.
- A passage in only one list still gets in, with a score for that one list. That is how an exact word that meaning
  misses, or a paraphrase that words miss, reaches the results.
- **`k` sets how much the top matters.** With a small `k` such as 2, the first place is worth 50% more than the second (1/2
  against 1/3). With `k` = 60 it is worth only 1.6% more (1/60 against 1/61), so the lists count nearly equally and a place in both
  lists matters most. Qdrant's own default is `k` = 2, which makes the top place count a lot: for the same question it gave the scores 0.75, 0.625, 0.476. We set 60,
  the value from the paper that introduced the method, as a setting that the search eval can tune.

One detail: the paper counts the ranks from 1, Qdrant from 0, so Qdrant's score for first place is `1/k`, not `1/(k+1)`.
With `k` = 60 the difference is below 2%.

The final score of RRF is only a *rank* score. 0.0328 is not "3% relevant"; it says "near the top of both lists".
The top possible score with two lists is about 0.0333 (first in both).

### Candidates

Each search hands over its best **30** passages (ADR 0005), and the fusion keeps the best **8** of the up to 60. Both numbers
are settings (`[search] candidates`, `top`) and starting values. Why 30: the reranker of step 10 will read them, and it
costs time for each one, so more candidates means a slower search. If the right passage is rarely in the first 30, the
eval will say so, and the number goes up.

### One query in Qdrant

Qdrant's Query API takes the whole recipe in one request, and does the work on the server:

```json
{
  "prefetch": [
    {"query": [0.01, ...], "using": "dense",  "limit": 30},
    {"query": {"indices": [124, 7501], "values": [0.27, 0.13]}, "using": "sparse", "limit": 30}
  ],
  "query": {"rrf": {"k": 60}},
  "limit": 8
}
```

Each `prefetch` is a search of its own on one named vector, and the outer `query` says what to do with their results: here,
fuse them by RRF. One request instead of two means one round trip, and no code of ours that merges lists. The code is one
method, `Qdrant.search`, which also accepts one search alone (`mode` `dense` or `sparse`).

### Showing why

The fused result does not say which search found a passage. For learning, and for tuning, that is the interesting part. So
the command asks Qdrant two more questions, the plain meaning search and the plain word search, each for the same 30
candidates, and gives every result its place in each list. These are cheap (a few milliseconds), and the place `-` says that
a search did not have the passage among its 30.

## What the code does

- `index/qdrant.py`: `Qdrant.search(dense, sparse, mode, limit, candidates, rrf_k)` and the `Hit` it returns (id, score, and the
  passage's payload: text, title, author, kind, location, book). Searching a collection that does not exist says to run
  `knowledge_assistant index`.
- `search/books.py`: `search_books` embeds the question, runs the search, and in `hybrid` mode finds each result's place in the
  two single searches.
- `search/report.py`: the lines that are printed; the citation is made by the same function that `passages` uses.
- The command `knowledge_assistant search books "question"` with `--top N`, `--mode hybrid|dense|sparse` and `--full` (the whole
  passage and not its first 300 characters). The command is `search books` and not `search`, because step 8 adds `search wiki`.
- The settings `[search] candidates`, `top` and `rrf_k`; `top` cannot be more than twice the candidates.
- The fake Qdrant of the tests now also answers the query API, with the same rank fusion. 23 new tests.

## Measured on this laptop

| | |
| --- | --- |
| The whole command | 7.3 s, of which about 6.5 s is `uv`, Python and PyTorch starting |
| Loading bge-m3 | 0.5 s |
| Embedding the question | about 105 ms |
| The three searches in Qdrant (10,917 passages) | about 19 ms |

The 15 s limit of the brief covers both sources and the reranker, so the search itself is a small part of it. The cost that a
user would feel is the start of the process, which the API of step 17 does not pay on each question: it keeps the model loaded.

## What the real searches show

| Question | The first results |
| --- | --- |
| `MARCH algorithm` | ATP p. 21-22: meaning #1, words #3. Then two ATP passages that the words put 1st and 2nd and the meaning 7th and 6th: they would have been outside the top 3 by meaning alone |
| `How do I make river water safe to drink?` | ATP pp. 66-67 (meaning #2, words #1), SAS pp. 384-385 (meaning #1, words #4), ATP pp. 68-69: the two searches agree on the topic |
| `Betts` (a surname) | the "About the Authors" page of Anatomy and Physiology: first in both lists |
| a question about stopping bleeding, in another language | first: SAS pp. 408-409 on stopping blood flow, meaning #1, words `-`. Second: a form from the Ship Captain's Guide (`3.2 how did the illness begin...`), words #1, meaning `-` |

The last row is the important one. In the books, which are in English, the question in another language shares no real word with the
text, and the word search returns only passages that happen to share a word piece, (we did not check which):
a form, a passage on Pluto. They are not relevant. In the fused list, a passage that is first in only one list scores the same as another
that is first in the other, so the noise of the word search stands next to the real result. In the first four results of this
question, two are noise. The meaning search alone has the right ones at its top.

This is a known weakness of simple fusion, and the reason ADR 0005 has a reranker: it reads the question and a passage together
and says that the form is not an answer. We do not fix it here by dropping the word search for other languages, which would need
us to tell the language of the question and would lose names that are the same in every language. The evals will say how much
it costs, and the reranker is the planned remedy.

## What this does not do

- **No reranking.** The order is by fused rank, and two passages in the top results may be there for weak reasons (see above).
- **No relevance threshold.** Search always returns the best 8 that exist, even if none answers the question. Whether to answer
  or say "I don't know" is decided later (steps 10 and 11).
- **No language is detected.** The same search is run for any question.
- **The two single searches that explain the ranks are for display.** The API will not need them.
- **The numbers are starting values.** `candidates`, `top`, `rrf_k` and the passage size are tuned with the evals of steps 12 and 13.

## Check

The services must be running and the books indexed (step 6). Search with a question in English:

```bash
uv run knowledge_assistant search books "How do I make river water safe to drink?"
```

Each result has a number, the fused score, its place in the two searches, its citation and the start of the text. At the end:
the times. Now search the same question by one search alone and compare the lists:

```bash
uv run knowledge_assistant search books "How do I make river water safe to drink?" --mode dense --top 5
uv run knowledge_assistant search books "How do I make river water safe to drink?" --mode sparse --top 5
```

An acronym, which the words find and the meaning may rank lower. See which passages have a `words` place much better
than their `meaning` place:

```bash
uv run knowledge_assistant search books "MARCH algorithm"
```

A name that is the same in every language:

```bash
uv run knowledge_assistant search books "Betts"
```

A question in your own language. Compare the three modes and look at which results are real:

```bash
uv run knowledge_assistant search books "<how do I stop bleeding?, in your language>"
uv run knowledge_assistant search books "<how do I stop bleeding?, in your language>" --mode dense
uv run knowledge_assistant search books "<how do I stop bleeding?, in your language>" --mode sparse
```

Read the whole text of the first result, and check the page in the citation in the PDF:

```bash
uv run knowledge_assistant search books "tourniquet" --top 1 --full
```

See what the settings do. Each changes one setting for one command:

```bash
KA_SEARCH__RRF_K=2 uv run knowledge_assistant search books "MARCH algorithm"
```

With `k` = 2 the scores are around 0.5 to 0.8 and the top of each list counts for much more.

Ask Qdrant the same thing yourself, with no code of ours, to see the Query API (this uses a dense vector of 1,024 zeros, so the
result means nothing, but the shape of the request and of the answer is real):

```bash
python3 -c "
import json
print(json.dumps({'query': [0.1]*1024, 'using': 'dense', 'limit': 1, 'with_payload': ['title']}))
" | curl -s -X POST localhost:6333/collections/books/points/query -H 'Content-Type: application/json' -d @- | python3 -m json.tool
```

The tests, which use a fake Qdrant and a tiny model and need neither service:

```bash
uv run pytest -q
```

## Interview angle

**Why combine dense and sparse retrieval?**

They fail in opposite ways. Dense retrieval finds paraphrases and works across languages, but can blur exact names, numbers and
acronyms. Sparse retrieval finds exactly the words, but misses synonyms and cannot cross languages. Running both and merging the
lists covers each one's weakness, which is why hybrid search is the usual default for retrieval-augmented generation.

**How does reciprocal rank fusion work, and why use ranks and not scores?**

Each list gives each passage a rank, and the passage's fused score is the sum of `1/(k + rank)` over the lists it is in. Scores from
different searches are on different scales (a cosine near 0.5, a sum of word weights near 0.13) and are not probabilities, so adding
them lets the larger scale dominate and needs normalisation that depends on the one query. Ranks mean the same in every list, so
they need no calibration. A passage near the top of several lists wins, and a passage that is first in only one list still gets in.

**What does the constant `k` do in RRF?**

It sets how fast the value falls with the rank. A small `k` (such as 2) makes the first place worth much more than the tenth; a
large one (such as 60, the value in the original paper) makes the lists count almost equally and rewards a passage that appears
in several. It is a tunable number, set by measuring retrieval quality on reference questions.

**What is the difference between BM25 and a learned sparse vector?**

Both score a passage by the query words it contains. BM25 uses counted statistics: how rare the word is in the collection (IDF),
how often it is in the passage, with saturation, and the length of the passage. A learned sparse model, such as the one in bge-m3,
has a neural network decide the weight of each word piece in its context, so it can weight an informative word more than a
frequent one and can spread weight to related pieces. Both are stored as an inverted index and searched by a dot product.

**What are the limits of hybrid search with simple fusion, and what do you add?**

The fused score is a rank score and not a relevance, so a passage that one search ranks first by accident can stand next to a
real result; we saw it for a question in a language the books are not written in. The usual remedy is a reranker, a model that
reads the question and each candidate together and scores them on one scale, which then orders a small candidate list. A hybrid
search gets high recall cheaply, and the reranker adds precision on the few passages that matter.

**Why fuse inside the vector database and not in your own code?**

One request replaces two round trips and the merge code, and the database does the fusion next to the data. The cost is that
you use the fusion methods it offers (here RRF, and a score-based one) and cannot invent your own without fetching the lists. For
learning and for tuning, it helped to fetch the single lists as well, to show each result's place in them.

**How would you choose the number of candidates and the final top?**

By measurement, with reference questions that have known right passages: for each value, find how often the right passage is in
the final top (hit@k) and how long the search takes. More candidates raise recall and cost time, mostly in the reranker that reads
them. The starting values (30 and 8) are guesses that the evals of steps 12 and 13 check.
