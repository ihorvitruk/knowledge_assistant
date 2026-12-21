# Lesson 6: Index the books

Plan step 6. ADR 0004 (Qdrant, two vectors for each passage, a fingerprint of each file stored with its
passages), stories 1.1 and 1.2.

By the end of this lesson `uv run knowledge_assistant index` reads the books, cuts them into passages, embeds each
passage on the GPU and stores it in Qdrant with the citation details. A second run does only what changed: a new
book is added, a changed one is replaced, a deleted one disappears, and a run with no changes takes about ten
seconds and does not even load the model. Searching the index is step 7.

All numbers were measured on this laptop on 2026-11-24 with the 21 books of the library.

## Theory in short

What is done here and what for. The details follow in the next part.

**The problem.** After step 5 each passage has two vectors. Answering a question means finding the passages whose
vectors are nearest to the question's. Comparing the question with all 10,917 passages works today, but it grows with
the library. A **vector database** (Qdrant) keeps the vectors on disk with an index that finds the nearest ones fast
(**HNSW**, a layered graph; the answer is approximate, a little exactness for a lot of speed), and filters by the data
stored beside them.

**What is stored.** One **point** for each passage: two named vectors (the meaning vector and the word weights), and a
**payload** with the text and everything a citation needs (title, author, page, file). So a search hit can be shown
without opening the book again.

**The one idea that makes the command useful: re-index only what changed.** Each book gets a **key**, a hash of
everything that decides what its passages look like: the file's content, its title and author, the cutting settings, the
embedding model. The key is stored with every passage. A run compares the keys on disk with the keys in the index:
same key and all passages there means *unchanged*; nothing means *new*; anything else means *changed*; a book in the index
and not on disk is *removed*. No separate list of "what was done last time" exists, since the index itself is the record.

**Why it is safe to stop.** Passage ids are computed from the book and the number, so a repeated write *replaces* a passage
and never duplicates it. New passages are written first, and the old ones of the book are deleted only when the last new
one is in. A run that is stopped leaves a usable index (a book may be half old, half new for a while); the next run
sees it and finishes the book.

**What a run does:** read the books, check Qdrant, let the local model fill in missing titles (lesson 5a), compare the keys,
and load the model *only if* there is something to embed. With nothing changed it takes about ten seconds.

**The mistakes to avoid** (and the questions asked about them): trusting file dates instead of content; random ids
that duplicate on a repeat; deleting the old data before the new is complete; mixing vectors of two models.

## Theory in detail

### What a vector database does

After step 5 every passage has two vectors. To answer a question we embed it the same way and need the
passages whose vectors are *nearest* to the question's vector. With 10,917 passages we could compare the
question with each of them, which is called a **flat** or **brute-force** search: exact, and fine for thousands
of vectors. It grows linearly: 10 million passages would mean 10 million comparisons of 1,024 numbers for every question.

A **vector database** keeps an index that finds the nearest vectors without looking at all of them. It gives up a
little exactness for a lot of speed, so it is called **approximate nearest neighbour** (ANN) search. It also does what
a plain list of vectors cannot: it stores a payload with each vector, filters by the payload, writes safely to disk,
and answers from many programs at once.

### HNSW, the index Qdrant builds

**HNSW** (Hierarchical Navigable Small World) is a graph. Each vector is a node linked to a few nodes that are near
it. The nodes are also put on several layers: the top layer holds a few nodes with long links, and each lower layer holds more
nodes with shorter links, down to the bottom layer that holds all of them.

```
layer 2:   A ─────────────────── F              few nodes, long jumps
layer 1:   A ───── C ─────────── F ─── H        more nodes
layer 0:   A─B─C─D─E─F─G─H─I─J─K─L              every vector, short links to the nearest
```

A search starts at the top, jumps greedily to the node nearest to the question, goes down a layer and repeats; on the
bottom layer it explores the neighbourhood of that spot more carefully. It is like finding a street: first the
country, then the city, then the street. Two settings decide the trade-off, and Qdrant's defaults are what this
collection uses: `m` = 16 (links for each node; more is better and bigger) and `ef_construct` = 100 (how many
candidates are looked at while building; more is better and slower to build). A third, `ef`, is chosen per query.

Qdrant builds the graph only for segments larger than `full_scan_threshold` (10,000 KB of vectors, about 2,500 of ours);
a smaller segment is searched flat. Our 10,917 passages are over that, and the collection reports both vectors as indexed.

### The collection we make

A **collection** is a set of **points**. Ours is called `books`, and each point is one passage:

| Part | What it holds |
| --- | --- |
| `id` | a UUID made from the book's path and the number of the passage (see below) |
| vector `dense` | the 1,024 numbers of the meaning vector; distance **cosine** |
| vector `sparse` | the word weights: token ids and their weights |
| payload | `book`, `key`, `total`, `index`, `title`, `author`, `kind`, `location`, `text`, `tokens`, `model` |

The two vectors have names, so one point carries both and step 7 can search either, or both. Qdrant stores
the sparse vector the way it is: only the token ids that occur, with their weights, in an inverted index.

The payload holds the text, because the answer needs to quote it, and everything a citation needs, so a hit can be
shown without opening the book again. Two payload fields, `book` and `key`, get a **payload index**: without one,
"all points where book is X" would look at every point; with one it goes straight to them.

Cosine distance: the vectors from bge-m3 are normalised to length 1, so the cosine of the angle between two of them is
just their dot product. Qdrant normalises on its own as well.

### Talking to Qdrant

Qdrant has an HTTP API that takes and gives JSON. The code uses it directly through the standard library
(`urllib`, the same as the `check` command), with no client library. The whole client is `index/qdrant.py`, about 100
lines, and each call is a line you could run with `curl`:

| Call | What it does |
| --- | --- |
| `GET /collections/books` | does the collection exist, and with which vector size |
| `PUT /collections/books` | create it, with the two vectors |
| `PUT /collections/books/index` | create a payload index |
| `PUT /collections/books/points?wait=true` | write points |
| `POST /collections/books/points/delete` | delete the points that match a filter |
| `POST /collections/books/points/scroll` | read the payload of all points, page by page |
| `POST /collections/books/points/count` | count them |

`wait=true` makes Qdrant answer only after the data is stored, so "written" means written.

### Making a write safe to repeat: ids

The id of a point is not random. It is a **UUID version 5**: a hash of a fixed namespace and the text
`<path of the book>\n<number of the passage>`. The same passage always gets the same id, so writing it twice
*replaces* it (that is what **upsert** means: update or insert). A run that is stopped and started again does
not leave duplicates, and a changed book overwrites its own passages one by one.

### What "changed" means: the key

A book is indexed again when anything that decides how its passages look has changed. All of that goes into one
short **key**, a hash:

- the **content** of the file (SHA-256 of its bytes, not its date, since a date also changes when a file is only copied);
- the **title and the author** it is cited with, from the catalog, the file or the model (lesson 5a);
- the settings that cut it up: target, overlap and minimum tokens (lesson 4);
- the **embedding model** and its maximum length (lesson 5);
- a number `FORMAT` in the code, that is raised when the code starts to cut or store differently.

Every passage of a book is stored with the key and with `total`, the number of passages the book has. Nothing else is
kept: no list of files, no "last run" file. The index *is* the record, so it cannot get out of step with itself.

A run asks Qdrant for the `book`, `key` and `total` of every point (one pass, a few thousand points a page) and counts. For each book on disk:

| What the index holds for the book | Decision |
| --- | --- |
| nothing | **new** |
| exactly one key, equal to the current one, and `total` points with it | **unchanged** |
| anything else: another key, or two keys, or too few points | **changed** |

and for each book in the index that is not on disk any more: **removed**. This covers the file that was deleted,
the file that cannot be read now, and the file that was renamed (it is a removed book and a new book).

### Stopping halfway

Story 1.2 asks that a stopped run leaves a usable index. The order of work makes it so:

1. Write the **new** passages of the book, a group of 64 at a time (embed, then store).
2. Only when the last group is stored, delete the points of this book that have **another key**.

If the run stops during step 1, the book has some passages with the new key and the rest with the old one. Search still
works, with a mix of old and new text. The next run sees two keys, calls the book **changed**, finishes it, and step 2
removes what is old. If it stops between the steps, the same happens. If it stops while a first-time book is only partly
written, the book has one key but too few points, which is also **changed**. Nothing needs to be cleaned up by hand.

### Why a run with no changes is fast, and what it still costs

A run must *read* every book to know its title (it may come from the file's own metadata) and its file hash. That costs about ten
seconds for 1.1 GB of books, and is the price of not trusting dates. What it skips is the slow part: it does not load the model,
does not cut or embed, and does not write. The run checks Qdrant first and stops at once, with the way to start
it, if Qdrant is not running, before the slow part.

### Titles at index time

This is where the "automatic" part of lesson 5a is used. The run first asks the local model for the titles and authors
of books that lack them (the same code as `catalog --fill`), and uses them for the passages. If Ollama is not running, the
run says so, goes on with the titles it has (a file name for a book that has nothing else), and the books are indexed
**again** by a later run, when the answers are there: their key has changed.

## What the code does

- `index/qdrant.py`: the client above. `Qdrant.ensure_collection`, `upsert`, `delete_book` (all of a book, or all but one key), `state`
  (book → key → points found and expected), `count`. Errors come out as `QdrantError` that says what to do.
- `index/sync.py`: `book_key`, `passage_id`, `make_plan` (new, changed, unchanged, removed) and `apply` (remove, then for each book make the passages, embed
  and store them in groups, then delete what is old). It takes the embedding function as a parameter, so its tests need no model.
- `index/report.py`: the lines that are printed.
- `knowledge_assistant index`: reads the library, checks Qdrant, fills the missing titles, makes the plan, loads the model only if there is
  something to embed, applies the plan, prints the report. Ctrl-C prints that the index is usable and the command can be run again.
- The settings `[index] collection` and `group_size`.
- A fake Qdrant for the tests, in memory, that answers the same JSON calls. 34 new tests, including a stop in the middle of a book, a changed title, a changed
  model and a deleted book.

## Measured on this laptop

| | |
| --- | --- |
| Books | 21 (1.1 GB), 10,917 passages |
| First run | 5 min 15 s, of which about 5 min embedding (about 36 passages a second) |
| Second run, nothing changed | 9.8 s, without loading the model |
| Qdrant storage | 128 MB in the Docker volume |
| Vector in a point | dense 1,024 floats (4 KB), plus about 140 sparse entries (65 to 240 in a sample of 200) |

A first look at the vectors that were stored, with a question in English and one in another language against books in English,
by the meaning vector alone (search proper comes in step 7):

| Question | Best passage |
| --- | --- |
| how do I make water safe to drink? | ATP 3-50.21 Survival, pages 68-69: "Charcoal from a fire can also be used to improve water..." |
| a question about stopping bleeding, in another language | The Ship Captain's Medical Guide, chapter 1, page 16: "This will prevent blood running down into the throat and lungs..." |

The second row was run again on 2026-12-21, after the SAS Survival Handbook left the library; before, its pages 408-409 were the best passage.

## What this does not do

- It does not search for anything yet: there is no `search` command. Step 7 adds it, with the word weights and the
  fusion of the two lists.
- It reads every book on every run, to hash it. A watcher or a date check would be faster, and wrong sometimes.
- One process only: two `index` runs at the same time would work on the same points. They would not damage the index
  (the ids are fixed), but each would do the other's work too.
- A book with no text at all has no passages and is never stored, so every run lists it as new and finds nothing to write.
  The readers of lesson 3 skip such books (scans), so it should not happen with real files.

## Check

Start the services if they are not running (with Colima, `colima start` first), then index the library:

```bash
docker compose up -d
```

```bash
uv run knowledge_assistant index
```

It prints a line for each book, then the totals. Run it again and see that nothing is done, and how long that takes:

```bash
uv run knowledge_assistant index
```

Look at the collection with Qdrant's own API: the number of points, the two vectors and the payload indexes:

```bash
curl -s localhost:6333/collections/books | python3 -m json.tool | head -40
```

Look at one stored passage, with its payload:

```bash
curl -s -X POST localhost:6333/collections/books/points/scroll -H 'Content-Type: application/json' -d '{"limit":1,"with_payload":true}' | python3 -m json.tool
```

Change what a book is cited with, by writing a line in `library/catalog.toml`, and run the index: only that book is done again.

```bash
uv run knowledge_assistant index
```

Stop a run with Ctrl-C after a few books (delete the collection first to have something to stop), and see that the next run
finishes the job and does not repeat the books that are complete:

```bash
curl -X DELETE localhost:6333/collections/books
```

```bash
uv run knowledge_assistant index
```

The tests, which use a fake Qdrant and a tiny model and need neither service:

```bash
uv run pytest -q
```

## Interview angle

**What does a vector database add to a list of embeddings in memory?**

Three things. An index (such as HNSW) that finds the nearest vectors without comparing with all of them, which matters once the
collection is large. Storage: it keeps the vectors and a payload with each on disk, survives a restart, and serves many
programs. And filtering: "the nearest vectors among those with this author or this language" runs inside the search. For a few thousand
vectors a plain array and a matrix product is enough, and Qdrant even skips the index then.

**How does HNSW work, and what do `m` and `ef` do?**

It is a layered graph of nearest neighbours. A search enters at the top layer, where there are few nodes and long links, moves greedily to
the node nearest to the query, drops a layer and repeats, and on the bottom layer explores the neighbourhood around the point it
reached. `m` is the number of links of each node, and `ef_construct` and `ef` are how many candidates are kept while building the
graph and while searching. Bigger values find the true nearest neighbours more often (higher recall) and cost memory and time. The search
is approximate: it can miss the exact nearest vector, and recall is measured, not assumed.

**How do you re-index only what changed?**

Give each unit of work a fingerprint of everything that decides its result: here the content of the file, the title and author, the
chunking settings and the embedding model. Store the fingerprint with the output. On the next run compute the fingerprints again, and redo the units whose
fingerprint is not in the store, and delete the output of units that are gone. Use the content, not the modification time, so a copied file is not redone and a
changed one is never missed.

**How do you make a long job safe to stop?**

Make each write idempotent, with deterministic ids so a repeat replaces and does not duplicate, and order the work so that the old output is deleted only after the
new is complete. Keep the record of progress in the data itself, here the key and the expected count on every
passage, so there is no separate state that can disagree with it. Then "resume" is simply "run again".

**What happens to the index when you change the embedding model?**

Vectors from different models cannot be compared, and may not even have the same size. So the model is part of the fingerprint (every
book is redone), and the collection records the size of the vectors: a different size is refused, with the instruction to delete the collection and
index again. A model change is a re-index, never a mix.

**Why use a UUID made from the path and the passage number, and not a random one?**

A random id makes every write a new point, so a repeated or resumed run would store each passage twice. A deterministic id (a hash of the book's path and the number of the
passage) makes the write an upsert: the same passage replaces itself. The price is that a renamed file gets new ids, and its
old points are removed as a deleted book.
