# Lesson 9: Keywords into English

Plan step 9. ADR 0003 (the answer model also makes the keywords), ADR 0007 (two language-model calls around code
that does the rest), story 2.2.

By the end of this lesson `uv run knowledge_assistant keywords "question in any language"` prints English search keywords
as a JSON object, and `uv run knowledge_assistant search wiki "question"` uses them on its own: the language model turns the
question into keywords, the full-text search of the ZIM files uses the keywords, and the passages are ranked against the
question as in lesson 8. This is the one language-model step of the search.

All numbers were measured on this laptop on 2026-11-24 with `qwen3.8:27b` in Ollama and the real ZIM files.

## Theory in short

What is done here and what for. The details follow in the next part.

**The problem.** Lesson 8 ended with a gap: the full-text search of a ZIM file matches *words*, the ZIM files are in English, and
a question in another language found **nothing**. Even in English, a whole question is a poor query: it is full of filler
(`how do I`, `to`), and the words may not be the words of the article.

**The step.** Ask the language model to turn the question into a few **English keywords**: translate, drop the filler, and write
the names the way English Wikipedia writes them (the main station of Lviv, asked about in another language, becomes
`Lviv railway station`). The reply is one JSON object, `{"keywords": ["...", "..."]}`.

**Prompt design.** The instructions are short and say: what the task is, that the question may be in any language, the rules
(2 to 4 keywords, most specific first, English forms of names, no explanation), and the exact shape of the reply. The prompt is
in English only. The temperature is 0 and thinking is off, so the call is short and steady.

**JSON without forced structure.** Ollama's MLX engine cannot force the shape of the answer, so the reply is asked for in the
prompt and *checked in code*: it must be a list of texts, which are trimmed, de-duplicated and cut to 8. Anything else is an
error.

**It fails softly.** If Ollama is down or the answer has no keywords, the search warns and uses the question itself as the
keywords, which still works for a question in English.

**What we learned.** The fewer keywords, the more articles: Kiwix behaves as if every word must be in the article, so
each extra keyword narrows the search. Going from "2 to 6" to "2 to 4" keywords in the prompt gave, for one question, 12 articles instead of 7 and
cut the embedding time from 18.8 s to 2.6 s. The model keeps a Latin species name now and then,
and Wikipedia's own search does not always forgive it.

**Speed.** About 1 to 5 seconds when the model is loaded, 16 s for the first call after a cold start. LLM steps have no time
limit in the brief, and the time is printed on its own.

**Mistakes to avoid:** sending the question itself to a word search; padding the keywords; trusting the shape of an LLM's reply
without checking it; failing the whole search because the keywords step failed.

## Theory in detail

### Why the question cannot be the query

A full-text search is an inverted index: for each word, the list of articles that contain it (lesson 8). A query is a few words,
and the search finds the articles that contain them. A question is a poor query for three reasons:

- **Another language.** The index holds English words. The words of a question in another language are not in it, and nothing comes
  back (lesson 8 measured this: all five searches empty).
- **Filler.** `How do I make river water safe to drink?` has `how`, `do`, `I`, `make`, `to`. Words that are in almost every
  article carry nothing, and if every word must match, they only narrow the search by chance.
- **Other words.** The user says `safe to drink`, the article says `potable`. A person would search for `water purification`.

So between the question and the search there is a step that does what a person does: decide *what the question is about*, in the
words an English article would use. A language model is good at this, and it is the only step of the search that needs one.

### The call

The code is `keywords.py`, about 50 lines. It sends the instructions (`SYSTEM`) and the question, and gets one JSON object back:

```
question:  <a question about stopping heavy bleeding from a wound, in another language>
reply:     {"keywords": ["hemorrhage", "first aid", "wound care"]}
```

The keywords are joined with spaces into the query for the full-text search (`hemorrhage first aid wound care`). The
question itself is **not** thrown away: it is still the thing that the passages are scored against by meaning (lesson 8). The keywords
only decide which articles are fetched.

### The instructions

```
You turn a question into keywords for the full-text search of English Wikipedia.

The question may be in any language. Always answer with English keywords.

Rules:
- Use 2 to 4 keywords: single words or short phrases, the most specific first. Every extra keyword narrows the search,
  so do not pad the list and do not repeat a term in other words.
- Keep only what names the subject. Drop question words, articles, pronouns and other filler.
- Translate everything into English. Write the name of a person, a place, an organization or a thing the way English
  Wikipedia titles its article, not as it is written in the question and not word by word. For example, the main station
  of a city is "<City> railway station".
- If the question describes something in plain words and English has a usual term for it, use the term. Prefer the common
  English term to a scientific or Latin name, unless the question uses one.
- Do not answer the question and do not explain.

Reply with one JSON object and nothing else: {"keywords": ["...", "..."]}
```

What each part does:

| Part | Why |
| --- | --- |
| The task in one line, with the target (full-text search of English Wikipedia) | the model writes for a search engine, not for a reader |
| "The question may be in any language" | it must not answer in the language of the question, nor refuse |
| "2 to 4 keywords ... every extra keyword narrows the search" | the number was found by experiment, below |
| Names "the way English Wikipedia titles its article" | story 2.2: an article is found by its title, and a title is not a word-by-word translation |
| "Do not answer the question" | a model likes to answer; here an answer is noise |
| The exact shape of the JSON | the code parses it |

The prompt has no example in another language, and no language is named: the project's rule is that the text says "any
language". The one example in it is English.

### JSON, and what to check

With a server that can force a schema (structured output), the shape of the reply is guaranteed. Ollama's MLX engine, which runs
this model, cannot (lesson 5a: `501 - structured output is unavailable`). So the prompt asks for JSON, `chat_json` (lesson 5a) parses it
and asks again once if it is not JSON, and then the **code checks the content**:

- the value of `keywords` must be a list (one text is taken as a list of one);
- each item must be a text; others are dropped; items are trimmed, empty ones dropped, and a repeat (in any case) dropped;
- no more than 8 are kept;
- if nothing is left, it is an error (`KeywordsError`).

The check makes a wrong shape a clear error and not a strange search. The rule is general: *a format that is only requested
is not guaranteed, so validate what you use*.

### Soft failure

A search that cannot make keywords is still better than no search. If Ollama is not running, or the reply has no usable keywords,
the command says so on stderr and **searches with the question itself**. For a question in English that is what lesson 8
measured, and it works; for another language it finds nothing, and the output says `the question itself, since the model gave
none`. The command that makes only the keywords (`keywords`) stops with an error instead, since that is all it does.

### How many keywords

Kiwix returned few articles for long keyword lists, as if every word had to be in the article. We measured it. The same six
questions with a prompt that allowed 2 to 6 keywords (run A) and one that asks for 2 to 4 (run B):

| Question (about) | Run A: keywords, articles read, passages | Run B: keywords, articles read, passages |
| --- | --- | --- |
| making river water safe | 5, 12, 185 | 3, 12, 197 |
| stopping heavy bleeding | 4, 11, 179 | 3, 11, 142 |
| a snake bite | 5, 1, 20 | 3, 1, 20 |
| a knot used in sailing | 5, 4, 56 | 3, 7, 38 |
| a shelter in a winter forest | 5, 7, 732 | 3, 12, 186 |
| the main station of Lviv | 3, 6, 26 | 1, 6, 33 |

Run B is better in two rows (the knot, the shelter) and the same in the others. The row with 732 passages deserves a note: in run A the seven articles included
a long question-and-answer page, and the embedding of its passages took **18.8 s**, longer than the whole 15 s limit of the brief;
in run B the embedding took 2.6 s. The number of keywords is a lever on the cost, but it is not a cap: a long article can still come, and a limit on the
passages of one article is a candidate for step 10.

The snake bite is the case that did not improve: the model gave `Vipera berus`, the Latin name of the adder, in both runs, and only
one article matched. The prompt asks for the common term and the model still used the scientific one. This is the kind of thing the evals of steps 12 and 13 will count; we do
not chase it with more rules here.

## What the code does

- `keywords.py`: `SYSTEM`, `make_keywords(question, chat)` and `Keywords` (the words, and `query`, which joins them).
  `KeywordsError` when nothing usable comes back. It takes the model call as a parameter, so its tests need no model.
- The command `knowledge_assistant keywords "question"`: the JSON object on stdout (so it can be piped), and on stderr the search
  words and the model's name and time.
- `search wiki` makes the keywords when `--keywords` is not given and prints them with their source: `made by qwen3.8:27b in 2.3 s`,
  `typed by you`, or `the question itself, since the model gave none`.
- 23 new tests. The existing tests of `search wiki` were given `--keywords`, so they never depend on whether an Ollama is running
  on the machine.

## Measured on this laptop

Thirteen questions in eight languages, with the final instructions (the questions themselves are in the other-language version of this lesson, `09-keywords-into-english.uk.md`):

| Question (about) | Keywords | Seconds |
| --- | --- | --- |
| making river water safe (English) | water purification, drinking water, boiling | 4.8 |
| stopping heavy bleeding | hemorrhage, first aid, wound care | 3.0 |
| the main railway station of Lviv | Lviv railway station | 1.6 |
| lighting a fire in the rain with no matches | fire starting, rain, friction fire, bow drill | 2.3 |
| how a tourniquet works | Tourniquet, First aid, Hemorrhage control | 2.5 |
| the MARCH algorithm in combat medicine | MARCH algorithm, combat medicine, Tactical Combat Casualty Care | 2.6 |
| when the Tower of Pisa was built and why it leans | Leaning Tower of Pisa, construction, tilt | 2.2 |
| a knot used in sailing | clove hitch, knot, rope | 2.2 |
| who Taras Shevchenko is | Taras Shevchenko | 1.6 |
| calories a person needs on a hike | caloric intake, hiking, energy requirements | 2.1 |
| what to do after a snake bite | Vipera berus, snake bite, first aid | 3.4 |
| why the sky is blue (English) | Rayleigh scattering, Atmospheric optics | 7.1 |
| a shelter of branches in a winter forest | snow shelter, winter survival, forest shelter | 4.7 |

All are usable keywords in English. The names come out in the English form (`Leaning Tower of Pisa`, `Taras Shevchenko`,
`Lviv railway station`), which is what story 2.2 asked for, and the technical term is found when the question uses plain words
(`bleeding` gives `hemorrhage`; `why is the sky blue` gives `Rayleigh scattering`). The time is 1.1 to 7 s once the model is loaded; the
first call after a cold start took 16.1 s, mostly the loading of the model (lesson 2). The spread of the times is partly the length of the
answer and partly the machine; we did not repeat each many times.

## What the search finds now

The same six questions, whole pipeline, the best result of each:

| Question (about) | The best passage |
| --- | --- |
| making river water safe | an Outdoors Stack Exchange answer on water treatment, then Wikipedia *Water treatment > Drinking water treatment* |
| stopping heavy bleeding | an Outdoors answer on where to tie a band to stop bleeding, then Wikipedia *Bleeding > Management* |
| a snake bite | Wikipedia *Adder > Venom* (the only article that matched) |
| a knot used in sailing | Appropedia *Knots*, then an Outdoors answer on loop knots and hitches |
| a shelter in a winter forest | an Outdoors answer *Quick and easy winter shelter for kids to build* |
| the main station of Lviv | Wikipedia *Lviv railway station* |

Before this step, the questions in another language found nothing at all.

## What this does not do

- **No check of the keywords' quality.** We looked at 13 questions. The number and kinds of questions for a real measure come with the
  evals (steps 12 and 13).
- **No fix for the cost of long articles.** The keywords make it less likely, not impossible; see the 18.8 s above.
- **The same section can fill the top.** Overlapping passages of one long answer can take several places of the results; the
  reranker and a limit per article are for later.
- **One try.** The model is asked once (twice if the reply is not JSON). It is not asked to improve a search that found little.
- **The keywords are not in a trace yet.** They are printed; story 2.2 wants them in the answer's steps and in the trace, which come with steps 11 and 14.

## Check

Ollama must be running with the model, and the services up. Make keywords for a question in English and then in your own language
(the first call after a cold start is slow):

```bash
uv run knowledge_assistant keywords "How do I make river water safe to drink?"
uv run knowledge_assistant keywords "<how do I stop heavy bleeding from a wound?, in your language>"
```

The JSON object is the output; the line under it (on stderr) has the search words and the time. The names of places and people are
the interesting test; ask about a city's main railway station in your language and see the English form:

```bash
uv run knowledge_assistant keywords "<which is the main railway station of Lviv?, in your language>"
```

The whole search from a question, with no keywords typed:

```bash
uv run knowledge_assistant search wiki "<how do I stop heavy bleeding from a wound?, in your language>" --top 3
```

The line `keywords:` says where they came from. Type your own keywords and see that the model is not asked:

```bash
uv run knowledge_assistant search wiki "How do I make river water safe to drink?" --keywords "water purification" --top 3
```

See the soft failure: point the command at a port where no Ollama runs (this changes one setting for one command):

```bash
KA_OLLAMA__BASE_URL=http://localhost:1/v1 uv run knowledge_assistant search wiki "How do I make river water safe to drink?" --top 3
```

It warns on stderr, says `the question itself`, and still finds passages (the question is in English). See the command that only
makes keywords fail the same way:

```bash
KA_OLLAMA__BASE_URL=http://localhost:1/v1 uv run knowledge_assistant keywords "water"
```

The tests, which use fakes and need neither Ollama nor the services:

```bash
uv run pytest -q
```

## Interview angle

**Why turn a question into keywords before a search, when the search could take the question?**

A keyword search matches words. A whole question has filler words, can be in a language that the index does not hold, and
does not use the document's own vocabulary. Rewriting it into the few words that name the subject, in the language of the index,
is **query rewriting** (here also translation): it raises the chance that the right documents are among the candidates, which no later
stage can repair.

**How do you get JSON from a model that cannot force a schema?**

Say in the prompt exactly the shape you want, set the temperature to 0 and turn thinking off, parse the reply leniently (it may
be wrapped in a code block), ask again once if it is not JSON, and then validate the content in code: types, empty values, repeats,
a maximum length. Treat a wrong shape as an error with a clear message. The format is requested, not guaranteed, so what you use is checked.

**What makes a good prompt for a narrow task like this one?**

A clear one-line task with its purpose, the input's variability (here, any language), a short list of concrete rules, the exact output
format, and what *not* to do (do not answer). It is tested on a set of real inputs, the output is read, and one rule is changed at a time. Here
the change from "2 to 6" to "2 to 4" keywords came from looking at how many articles each version found. More rules do not always help: the Latin
name persisted although a rule asked against it.

**What happens to the search if the language model fails, and how do you design for it?**

The step is a convenience on top of a search that can still work: the fallback is the question itself, which is right for English and weak
for other languages. The failure is shown (a warning, and the source of the keywords in the output), not hidden, and the rest of the pipeline goes on. A
step that can fail should degrade the result, not stop the whole.

**Why does an extra keyword reduce the number of results?**

A full-text search over an inverted index combines the words of the query, and when it requires all of them, each extra word keeps only the
articles that also contain it. So a long list that adds synonyms or loosely related words can leave one article or none, where two or three words give twelve.
Fewer, more specific words give more candidates; the ranking by meaning afterwards picks the right passages from them.

**Why write names the way English Wikipedia titles them?**

An article is found most reliably by its title, and a title is the established English form of the name, not a transliteration or a
word-by-word translation of how a question wrote it. A model that knows the encyclopedia can give `Lviv railway station` from a question in
another language, and then the search reaches the article that has that title.
