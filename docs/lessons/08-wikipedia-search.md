# Lesson 8: Wikipedia search

Plan step 8. ADR 0006 (kiwix-serve, the top 3 articles of each ZIM, passages scored by meaning), stories 2.1
(configure the ZIM files) and 2.3 (search and read the articles).

By the end of this lesson `uv run knowledge_assistant zims` lists the 13 ZIM files with their language, size and
whether they can be searched, and `uv run knowledge_assistant search wiki "question" --keywords "english words"` finds
the best passages in Wikipedia and the other ZIM files, each with its article, its ZIM, its section and a link that
opens the article on the local Kiwix server. No language model is involved yet; the keywords are typed by hand until
step 9 makes them from the question.

All numbers were measured on this laptop on 2026-11-24 on the real ZIM files (13 files, 60.7 GB).

## Theory in short

What is done here and what for. The details follow in the next part.

**The problem.** The books are indexed by us (step 6). Wikipedia has 19 million articles in a 52.7 GB file; indexing it
ourselves with embeddings is far beyond V1, and the brief rules it out. But a **ZIM file** already carries a full-text
search index, and **kiwix-serve** (a Docker service since step 1) serves the articles as web pages and answers searches
over HTTP. So Wikipedia is not indexed by us: it is *searched where it lives*.

**Two stages.** A full-text search is a **keyword** search: it needs the words the article uses, in English, and its
order is poor (for "tourniquet bleeding" the first hit was a metal album). So it is used only to *collect candidates*:
the top 3 articles of each ZIM. Then our own code reads those articles, cuts them into passages the way the books are cut,
embeds the passages and the question with bge-m3 *at question time*, and keeps the passages nearest to the question by
meaning. A cheap wide search, then an accurate narrow ranking: the same shape as the reranking of step 10.

**What a result carries.** The article title, the ZIM, the section (`Water purification > Treatment`), the score and the
link to the article on the local server (story 2.3).

**Many ZIM files.** Every ZIM that kiwix-serve serves is searched, at the same time, except the ones turned off in the
settings (`[wiki] disabled`). A ZIM **without a full-text index** cannot be searched: 8 of the 13 here have none, so the
`zims` command flags them and the search skips them and says so.

**What we learned.** With English keywords the passages are good (`river water purification boiling` finds Water
purification, Appropedia's emergency guide and MDWiki's portable water page). With a question in another language as the keywords, **nothing is
found**, because the full-text search only matches words. That is the reason for step 9. The same article can come from
two ZIM files (Wikipedia and MDWiki), and embedding hundreds of passages at question time takes seconds.

**Speed.** kiwix-serve answers in about 0.5 s. Embedding 200 to 370 passages takes 3 to 7 s. This is the largest cost of
search so far, against the 15 s limit of the brief.

**Mistakes to avoid:** sending a question to a keyword search; indexing 52 GB when the file already has an index; trusting the
order of a keyword search; reading the footer, the references and the lists of links as text.

## Theory in detail

### ZIM files and Kiwix

A **ZIM file** (the openZIM format) is an archive of a website, made to be read offline: the pages as HTML, their images,
metadata (title, language, date), a **title index** and, in many files, a **full-text index**. The files in `library/zim`
are of the kinds that the [Kiwix project](https://www.kiwix.org) publishes: Wikipedia, MDWiki (a medical encyclopedia),
Appropedia (appropriate technology), two Stack Exchange sites, and some practical collections. **kiwix-serve** opens all
of them and serves them over HTTP; it is the `kiwix` service of `docker-compose.yml` (lesson 1).

The Wikipedia file is the `nopic` flavour, which has the text and no pictures: 52.7 GB.

### Three calls

The whole client (`wiki/kiwix.py`, about 130 lines, standard library only) uses three kinds of request:

| Request | Answers |
| --- | --- |
| `GET /catalog/v2/entries` | an OPDS feed (Atom XML): for each ZIM its title, language, article count, tags and the path of its pages |
| `GET /search?content=<id>&pattern=<words>&pageLength=3&format=xml` | an RSS feed: the best articles of one ZIM, each with title, link, a snippet and the number of words |
| `GET /content/<id>/<article>` | the article as an HTML page |

The **content id** is the file name without `.zim`, for example `wikipedia_en_all_nopic_2026-06`; it is in every link. The
catalog also has a shorter *name* (`wikipedia_en_all`); a ZIM can be named by either in the settings.

One entry of the catalog, trimmed, shows what we use:

```xml
<entry>
  <title>MDWiki Medical Encyclopedia</title>
  <language>eng</language>
  <name>mdwiki_en_all</name>
  <tags>medical;mdwiki;_pictures:yes;_videos:no;_details:yes;_ftindex:yes</tags>
  <articleCount>363797</articleCount>
  <link type="text/html" href="/content/mdwiki_en_all_maxi_2025-11" />
</entry>
```

The tag `_ftindex:yes` says that the file has a full-text index; `_ftindex:no` says it has not.

### The full-text index, and what it cannot do

The index inside a ZIM is an inverted index (the same idea as the sparse vectors of lesson 7): for each word, the list of
the articles that contain it. A search looks up the words of the keywords and ranks the articles by its own weighting.
We did not look inside; what we can see is the order, and it is rough. The first hit for `tourniquet bleeding` in Wikipedia was
*Stop the Bleeding (Tourniquet album)*, ahead of *Emergency tourniquet*.

Two consequences. The words must be the words the article uses, in the language of the ZIM, so a question in another language
finds **nothing**: with that question as keywords, all five searches came back empty. And the order cannot be trusted, which is why we do not take the
first passage of the first article: we take a few articles and rank their *passages* ourselves.

8 of the 13 files have no full-text index: the five small "library" files (one or a few pages each, so `articles` is 1), and the
three LibreTexts files. The `zims` command shows them as `skipped: no full-text index`, and the search lists them under
`not used`. To make one searchable, the file must be rebuilt by its publisher with an index; we do not try.

### From an article to passages

The page of an article is HTML: a title (`h1`), paragraphs, sections (`h2`, `h3`), lists, tables, and the end matter. The books
already have the tools for this, so nothing new was written for the text itself:

1. `parse_html_blocks` (lesson 3, the EPUB reader) turns the HTML into headings and paragraphs.
2. `units_from_blocks` cuts them at the headings of level 2 and 3, so a passage is about one section, and gives each unit
   the trail of its headings.
3. Sections that are not text for a reader are dropped: *See also*, *References*, *External links*, *Notes*, *Further
   reading*, *Bibliography*, and the line "This article is issued from Wikipedia" at the end.
4. `make_passages` (lesson 4) packs the sentences of each section into passages of about 400 tokens.

The result is a `WikiPassage`: the ZIM title, the article title, the section, the text, and the link.

A table comes out as a series of short cells, one for each paragraph, as for a book. It is noise, but small, and the
meaning score of such a passage is low, so it falls out of the best 30.

### Scoring by meaning, at question time

The passages of the fetched articles are embedded with bge-m3 (the meaning vector), the **question** is embedded the same
way, and each passage is scored by its cosine similarity to the question. The best 30 are kept (ADR 0006), and `--top`
chooses how many are printed. Nothing is stored: the vectors exist for this question and are thrown away.

Why the meaning vector and not the word weights: the question and the keywords are the user's words and the article's words
by now, so word matching has already been done by Kiwix; what is left is to find *which parts* answer. The meaning vector does
this, and it works whatever the language of the question.

Why embed at question time and not in advance: Wikipedia has 19 million articles, and we cannot know which three will be wanted. The cost is
speed (below). Caching the vectors of an article that was asked about before is possible later.

### At the same time

A search of a ZIM and the reading of an article wait for the network, not for the processor, so they run in a pool of
8 threads: the searches of all ZIMs together, then the reading of all articles together. In our run the Kiwix part took
0.5 s for 5 searches and 12 articles. The embedding runs on the GPU afterwards, in one piece.

A failure of one ZIM or one article does not stop the search: it goes to the list `not used` with its reason, and the others
are used. Only when kiwix-serve cannot be reached at all does the command stop, with the way to start it. In the finished
assistant this means "the answer comes from the books and says that Wikipedia was not available" (story 2.3).

### The settings

```toml
[wiki]
articles_per_zim = 3  # the top articles of each ZIM that are fetched and cut into passages
passages = 30         # the best passages that are kept, to go to the reranker
disabled = []         # ZIM files not to search, by name with or without the date
```

To turn a ZIM off without deleting it (story 2.1): `disabled = ["appropedia_en_all"]`. To add one, put the file in
`library/zim` and run `docker compose restart kiwix`; the `zims` command also names a file that is on disk and not yet served.

## What the code does

- `wiki/kiwix.py`: `Kiwix` with `zims()` (the catalog), `search(zim, keywords, limit)` and `fetch(link)`; `Zim`, `Hit`, `Found` and
  `KiwixError`, whose message says how to start the service.
- `wiki/articles.py`: `article_passages` turns the HTML of an article into `WikiPassage` objects with the books' own code.
- `wiki/search.py`: `search_wiki` chooses the ZIM files, searches and reads at the same time, embeds and ranks; it returns
  the results, what was skipped and why, and the counts.
- `wiki/report.py`: the lines that are printed. The commands are `knowledge_assistant zims` and
  `knowledge_assistant search wiki "question" [--keywords "words"] [--top N] [--full]`.
- The setting `[wiki]`. A fake kiwix-serve in the tests (a catalog, a search for each ZIM, the pages) answers the same requests.
  39 new tests, including a ZIM that fails, an article that is missing, a ZIM turned off by either of its names, and Kiwix that is down.

## Measured on this laptop

| | Question with keywords | The question as the keywords |
| --- | --- | --- |
| Question | `How do I make river water safe to drink?` | the same |
| Keywords | `river water purification boiling` | the question |
| Articles read, passages scored | 12 articles, 204 passages | 12 articles, 369 passages |
| kiwix-serve (5 searches, 12 pages) | 0.5 s | 0.9 s |
| Embedding | 3.0 s (about 68 passages/s) | 6.6 s (about 56 passages/s) |
| Whole command | 11.9 s, of which about 6.5 s is starting Python and PyTorch | |

The embedding is the main cost, and it grows with the number of passages, which grows with the length of the articles. Wikipedia
articles are long. The 15 s limit of the brief covers the books, Wikipedia,
the reranker and the answer's first word; step 10 and the evals will say whether `articles_per_zim = 3` is affordable.

## What the real searches show

| Question and keywords | The first results |
| --- | --- |
| `How do I make river water safe to drink?` with `river water purification boiling` | Wikipedia *Water purification* (twice, two sections), Appropedia *Water supply and purification for emergencies*, MDWiki *Portable water purification*: the right articles from three ZIM files |
| the same question, the question as the keywords | MDWiki *Raw water*, and two answers of the Outdoors Stack Exchange site on safe water sources: relevant too, but by luck of the words |
| that question as the keywords | nothing found: no article of the 5 ZIMs matched |
| the same question with `bleeding tourniquet hemorrhage control` | Appropedia *Hemorrhage Control > Direct Pressure*, then *Internal bleeding > Stopping the bleeding* from MDWiki and from Wikipedia |

Two things to notice in the table. First, the **same article from two ZIM files**: *Portable water purification* is in
Wikipedia and in MDWiki, with the same text, and both come back with the same score. The reranker will see both; removing duplicates
is a later choice. Second, the **question in another language** works only when the keywords are English words, which
is the job of step 9: the language model turns the question into keywords before this search.

## What this does not do

- **No keywords from the question.** `--keywords` is typed by hand until step 9. Without it the question itself goes to the
  search, which works for a plain English question and not for any other language.
- **No reranking** (added in step 10, lesson 10). The score is the similarity of the meaning vectors; Wikipedia and the books are not yet in one ranked list
  (step 10), and the two scores are on different scales.
- **No store.** Every question reads and embeds its articles again.
- **No duplicates removed** between ZIM files, and no cap on what is embedded (both added in step 10, lesson 10: copies are found by runs of words, and at most 20 passages per article and 150 in all are embedded).
- **Only the meaning vector.** The word weights of bge-m3 are not used here.
- **The 8 ZIM files without an index are not searched.**

## Check

The services must be running (`docker compose up -d`). List the ZIM files:

```bash
uv run knowledge_assistant zims
```

13 files, 60.7 GB: 5 searched, 8 without a full-text index. Check one number against the disk:

```bash
ls -l library/zim/*.zim | awk '{s+=$5} END {print s/1e9 " GB"}'
```

Search with keywords. Look at the articles, the sections and the links, and open one of the links in a browser:

```bash
uv run knowledge_assistant search wiki "How do I make river water safe to drink?" --keywords "river water purification boiling" --top 5
```

Read the whole text of the best passage:

```bash
uv run knowledge_assistant search wiki "How do I make river water safe to drink?" --keywords "river water purification boiling" --top 1 --full
```

The question as the keywords, in English and then in your language, and see the difference:

```bash
uv run knowledge_assistant search wiki "How do I make river water safe to drink?" --top 3
uv run knowledge_assistant search wiki "<how do I stop bleeding?, in your language>" --top 3
uv run knowledge_assistant search wiki "<how do I stop bleeding?, in your language>" --keywords "bleeding tourniquet hemorrhage control" --top 3
```

Ask Kiwix yourself, with no code of ours, to see the XML (the first command is the catalog of one ZIM, the second a search):

```bash
curl -s "localhost:8080/catalog/v2/entries?count=1" | head -30
curl -s "localhost:8080/search?content=wikipedia_en_all_nopic_2026-06&pattern=tourniquet+bleeding&pageLength=3&format=xml" | head -30
```

Turn a ZIM off for one command, and see the `zims` table change:

```bash
KA_WIKI__DISABLED='["appropedia_en_all"]' uv run knowledge_assistant zims
```

The tests, which use a fake Kiwix and a tiny model and need neither service:

```bash
uv run pytest -q
```

## Interview angle

**Why not build an index for Wikipedia like the one for the books?**

Wikipedia is 19 million articles. Suppose ten passages each (an assumption): at our speed of about 40 passages a second that is
about two months of GPU time, and at 4 KB a vector some 800 GB, for questions that touch a few articles. A ZIM file already has a full-text index, so we use it for what it does well, finding candidate articles
by their words, and do the expensive meaning ranking only on the few passages of the few articles that were found. It is
cheaper to bring the compute to the candidates than to prepare everything in advance.

**What is a two-stage retrieval, and why is it used?**

A cheap method that is fast over a huge collection and has high recall (here the full-text search, which returns the top
articles), followed by an accurate method that is slow and is applied to a few candidates (here the meaning vectors, and later a
reranker). The first stage decides what *can* be found, the second the order. The usual failure is a first stage that does not
bring the right candidate, which no second stage can repair.

**A keyword search returns poor results for a long natural-language question. Why, and what do you do?**

A keyword search matches words, so a question full of function words and in the wrong language, or one that does not use the
article's words, finds the wrong articles or nothing. The usual remedy is to turn the question into keywords first,
often with a language model, which can also translate them into the language of the index. That is step 9 here.

**How would you search several sources at the same time, and what if one fails?**

The searches wait for the network, so they run concurrently, in threads or with async code, and the results are collected. Each source's failure is
caught on its own and recorded with a reason, so that the others still answer and the user is told what was not used. Only
when no source can be reached is it an error of the whole.

**How do you turn HTML into text for retrieval?**

Parse it into blocks (headings and paragraphs), drop what is not content (scripts, navigation, reference lists, licence lines), cut it
at headings so that a passage is about one section, and keep the trail of headings as the address for a citation. Here the
reader of the EPUB books and the passage cutter of the books were reused, which is the argument for building them as parts.

**Why embed at question time, and what does it cost?**

When the set of candidates is not known in advance and the whole collection is too large to prepare, the embedding has to be done
for the candidates when the question arrives. It costs latency, which here is the largest part of the search: about 60 passages a
second on the GPU, so 200 to 370 passages take 3 to 7 seconds. It can be reduced by fewer or shorter articles, by caching the vectors
of articles already seen, or by a first filter that drops passages before embedding.

**What are the risks of relying on a service you did not write?**

It can be down, slow or different from what you expect (a ZIM without an index; the same article in two files). So the client
has one place that talks to it, errors that say what to do, a timeout, and the rest of the system treats "Wikipedia was not
available" as a normal result and not as a crash.
