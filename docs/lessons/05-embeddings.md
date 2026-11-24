# Lesson 5: Embeddings

Plan step 5. ADR 0004 (bge-m3, a meaning vector and a word-weight vector for each passage), ADR 0001
(our own code runs natively, so the model can use the GPU).

By the end of this lesson `uv run knowledge_assistant embed "some text" "another text"` turns each text into
two vectors on the GPU, shows what is in them and how alike the texts are, and
`uv run knowledge_assistant embed --bench 200` measures the speed and the memory on real passages. Nothing is
stored yet: step 6 puts the vectors in the index.

All numbers were measured on this laptop on 2026-11-24 with the real bge-m3 on the Apple GPU.

## Theory in short

What is done here and what for. The details follow in the next part.

**The problem.** Keyword search misses "begin artificial respiration" as an answer to "the casualty is not breathing": no
shared word. An **embedding** is a list of numbers a model makes from a text so that texts with similar meaning get similar
lists. A question and the passages that answer it land close together, so search becomes "find the nearest passages". The model
learns this by **contrastive training**: pairs that belong together are pulled together, others pushed apart. bge-m3 learned it on
more than 100 languages in one space, so a question in one language finds a passage in another.

**Two vectors from one model.** The **dense** vector (1,024 numbers, scaled to length 1) stands for the meaning of the whole
text; similarity is a dot product (cosine). It finds paraphrases and works across languages, but blurs exact terms. The
**sparse** vector gives a learned weight to each word piece that occurs (rare, distinctive pieces weigh more); it finds exact
words, names, numbers and acronyms but knows no synonyms and shares nothing across languages. Step 7 combines them. Scores are
not probabilities: only the ranking matters.

**How we run it.** bge-m3 is an XLM-RoBERTa transformer (24 layers, 568 million parameters). We wrote the two outputs ourselves
(about a hundred lines of PyTorch): dense is the first token's hidden state, normalised; sparse is a small linear layer on every
token, keeping the positive part. It runs on the Apple GPU (MPS, 16-bit), the weights take 1.14 GB. Texts are **batched**,
sorted by length (less padding), with an attention mask so padding does not change a result. Batch 16 was chosen by measuring:
bigger was slower.

**How we know it is right.** From four sides: the weights' checksum; the model card's example reproduced to within 0.0003; a
tiny random model in the tests that checks the properties of our code; and real passages with real questions.

**Measured:** about 15,000 tokens/s, 37 to 41 passages/s; the whole library (10,917 passages) in about 5 minutes.

**Mistakes to avoid:** reading a score as a percentage or setting a fixed threshold before the evals; assuming a bigger batch is
faster; trusting a model implementation with no check against a known result; loading weights from an untrusted source
(a pickle file can run code).

## Theory in detail

### The problem: comparing meaning

A computer compares text by its letters. "The casualty is not breathing" and "begin artificial respiration"
share no important word, yet the second answers the first. Keyword search misses it. We need a way to turn
text into something that can be compared by meaning.

An **embedding** is a list of numbers that a model makes from a text, so that texts with similar meaning get
similar lists. Think of each text as a point in a space with a thousand directions; the model places texts
that mean alike close together. A question and the passages that answer it land near each other, so search
becomes "find the passages nearest to the question".

### How a model learns this

The model is trained on a huge number of pairs of texts that belong together (a question and the passage that
answers it, a sentence and its translation) and on pairs that do not. Training pulls the vectors of matching
pairs together and pushes the others apart. This is called contrastive training. After it, closeness in the
space means relatedness in meaning. bge-m3 was trained this way on text in more than 100 languages, in the
same space, which is why a question in one language can find a passage in another.

### The dense vector

bge-m3 gives each text one vector of **1,024 numbers**: the dense vector. Two things to know:

- **Length 1.** We scale every dense vector to length 1. The similarity of two texts is then just the dot
  product of their vectors, called cosine similarity: 1 for the same direction, 0 for unrelated.
- **The numbers mean nothing alone, and the scores are not probabilities.** A score of 0.63 does not mean
  "63% relevant". Only the ranking is useful: the passages with the highest scores for one question.

The model card has an example that we reproduced. "What is BGE M3?" scored 0.626 against the sentence that
describes BGE M3 and 0.348 against the one that describes BM25; "Defination of BM25" (the spelling is the
model card's) scored 0.350 and 0.678. The right pairs are clearly higher.

### The sparse vector

The second vector has one slot for each of the 250,002 pieces in the model's vocabulary, and almost all the slots
are empty. Only the pieces that occur in the text get a **weight**, and the weight says how much that piece
matters for finding the text. For "What is BGE M3?":

| Piece | Weight |
| --- | --- |
| `3` | 0.270 |
| `GE` | 0.252 |
| `M` | 0.170 |
| `B` | 0.130 |
| `What` | 0.083 |
| `is` | 0.081 |

The model has learned that the rare, distinctive pieces (`GE`, `3`) matter more than common words (`is`,
`What`). It is the idea of classic keyword search, where rare words weigh more, but the weights are learned.
Because only the words present have weights, a sparse vector is stored as a short list of
`(piece number, weight)` pairs.

The **exact-word score** of two texts is the sum, over the pieces they share, of the product of their
weights. Pieces in only one text count for nothing. Note that it is not scaled to 1: a text scored against
itself gives the sum of its squared weights (0.197 for the short query, 0.688 for a long sentence), so it
is for comparing the scores of different passages against one question, not for reading as a percentage.

### Why two vectors

| | Dense | Sparse |
| --- | --- | --- |
| Finds | the same meaning in other words | the same words |
| Good at | paraphrases, questions that do not use the book's words, other languages | exact names, numbers, acronyms, rare terms |
| Weak at | exact terms: a part number and a similar one look alike | synonyms; and a question in another language shares almost no words |

We measured the last point. Four questions in another language, against the English passages:

| | Dense | Sparse |
| --- | --- | --- |
| Best score | 0.61 to 0.69, and the top passage was the right topic each time | 0.001 to 0.008: nothing shared |

So for the books, the dense vector does the cross-language work, and the sparse one needs the question and the
text to share words. That is also why the Wikipedia search translates the keywords into English first
(ADR 0006). Step 7 combines the two for the best of both.

### What is inside the model

bge-m3 is an **XLM-RoBERTa** model, a transformer of the same family as the language model of lesson 2, but built
to read text and not to write it. From `config.json`: 24 layers, a hidden size of 1,024, 16 attention heads, a
vocabulary of 250,002 pieces, and a limit of 8,192 tokens. It has about 568 million parameters. The path of a text:

1. The tokenizer (lesson 4) cuts the text into tokens, and adds a start token `<s>` and an end token `</s>`.
2. The 24 layers turn each token into a vector of 1,024 numbers, the **hidden state**, which now carries the
   token's meaning in its context.
3. **Dense:** take the hidden state of the start token, which has read the whole text, and scale it to length 1.
   `dense = h[0] / |h[0]|`.
4. **Sparse:** put the hidden state of every token through one small linear layer and keep the positive part.
   `weight(token) = max(0, w · h + b)`. If a piece occurs several times, keep its largest weight, and leave out the
   special tokens.

The model's authors also define a third output, one vector for each token, for a more detailed comparison. It
takes much more space, and ADR 0004 does not use it.

We wrote steps 3 and 4 ourselves, about a hundred lines with PyTorch, and did not use a ready-made wrapper,
so each step can be seen.

### Running on the GPU

PyTorch can run on the Apple GPU through a backend called MPS (Metal Performance Shaders). The memory is the
same unified memory as the rest of the machine, so it counts against the budget. On the GPU we use 16-bit
floating-point numbers (`float16`); on the processor, `float32`.

The weights are the biggest part of the memory: 568 million numbers at 2 bytes is 1.14 GB, and PyTorch
reported 1,142,153,984 bytes held by the tensors. At 4 bytes (`float32`) it would be 2.3 GB.

### Batching and padding

The GPU is most efficient when it works on many texts at once, a **batch**. But the texts differ in length,
and a batch is a rectangle, so the short ones are padded to the length of the longest one. Padding is wasted
work, and it must not change the result. Two things take care of both:

- An **attention mask** tells the model which positions are padding, so it ignores them. A test proves it: a
  text embedded alone and the same text inside a batch give the same vectors.
- The texts are **sorted by length** before batching, so the texts in a batch are about equally long, and the
  results are put back in the order of the texts. A test checks the order too.

How big a batch? We measured 200 real passages at six batch sizes:

| Batch size | Tokens per second |
| --- | --- |
| 1 | 13,729 |
| 4 | 15,608 |
| 8 | 15,728 |
| 16 | 15,369 |
| 32 | 13,058 |
| 64 | 12,255 |

From 4 to 16 the differences are inside the noise of repeated runs (one run at 16 gave 14,286). Larger batches
are slower. The memory held by the driver went from 1.18 GB at batch size 1 to 2.26 GB at 4, and stayed there up to 64. We keep 16, in the middle of the flat part. The lesson
of the table: do not assume bigger is faster; measure.

### How we know the vectors are right

An embedding has no right answer to compare with, so we checked it from four sides:

1. **The file.** The checksum (SHA-256) of the 2.27 GB weights file matches the one the model's page publishes.
2. **The published example.** Our dense scores for the model card's example are 0.6259, 0.3476, 0.3500 and 0.6783.
   The card gives 0.6260, 0.3474, 0.3499 and 0.6782 for a run in half precision (and 0.6265, 0.3477, 0.3499 and 0.678
   in another): the same to within 0.0003, the size of the rounding of half precision. The exact-word score of the
   first pair is 0.1955, against 0.19554 on the card. Our code, written from the description, reproduces the authors' code.
3. **A tiny model in the tests.** The tests build a random model of the same architecture, with two small layers
   and 16 numbers, and check the properties of our code: the dense vector has length 1; the same text always gives
   the same vector; padding and batch size do not change the result; the order is kept; the special tokens never
   get a weight; a repeated word keeps its largest weight; a text that is too long is cut. This tests our code, not
   the quality of bge-m3, so it needs no download.
4. **Real passages.** We embedded 539 passages and asked questions (below).

### A note on the weights file

`pytorch_model.bin` is a pickle file, a format that can run code when it is loaded, so loading such a file from
an untrusted source is a risk. We took it from the model's official page and checked its checksum against the one
the page publishes. The small file `sparse_linear.pt` is loaded in a restricted mode that accepts only tensors.

## What the code does

- `embeddings/model.py`: `Embedder`. `Embedder.load` checks that the files are there (and says how to get them), loads
  the model onto the GPU, and refuses weights that do not fit the architecture. `embed(texts)` tokenizes, sorts by
  length, runs the batches, and returns an `Embedding` for each text, with the dense vector and the sparse one
  as `{piece number: weight}`. `sparse_from_weights` is the sparse rule as a function of its own.
- `embeddings/similarity.py`: the dense similarity and the exact-word score.
- `embeddings/report.py` and the `embed` command: describes each text, the two comparison tables, and `--bench N`.
- Settings in `[models]`: `device` (`auto` picks the GPU), `batch_size` and `max_length`.
- 27 new tests.

## Measured on this laptop

| | |
| --- | --- |
| Loading the model | 0.5 to 0.6 s (the file is in the disk cache) |
| Memory | 1.14 GB held by tensors; 2.26 GB held by the GPU driver, which also keeps freed blocks for reuse |
| Speed | about 14,000 to 15,700 tokens/s, about 37 to 41 passages/s |
| The whole library | 10,917 passages, 4.13 million tokens: about 5 minutes |
| A real sample | 539 passages in 13.3 s |

The memory budget (ADR 0004 and the architecture document) had 3 to 4 GB for bge-m3 and the reranker together. The
embedder takes 2.26 GB, so the reranker of step 10 has up to about 1.7 GB; we will see.

## What the vectors find on real passages

We embedded 539 passages (the ATP survival manual and two chapters of the Ship Captain's Guide) and asked six
questions. The top two passages by the dense vector for each:

| Question | Dense: the top passages | Comment |
| --- | --- | --- |
| How do I stop heavy bleeding from a wound? | p. 16: blood, a penetrating wound; p. 16-17: "This procedure will stop the flow of blood" | right topic |
| What should I do if someone is not breathing? | the unconscious casualty (p. 10-11), then "Still not breathing: Begin artificial respiration at once" (p. 11-12) | the question does not use the passages' words |
| Which plants are poisonous to eat? | poison hemlock that looks like wild carrot (p. 42), then "Knowing poisonous plants is as important as knowing edible plants" | |
| tourniquet | the passages that explain the tourniquet | one word is enough |
| MARCH algorithm | the passage with "the following list of actions" for lifesaving treatment | an acronym: the sparse vector's top passage was a different one |
| How can I make river water safe to drink? | "PREPARING WATER ... Isolated persons should remain hydrated" | |

The sparse vector's first choice was the same passage as the dense one in three of the six questions. For the
acronym, and for two of the others, it chose a different passage. Which is better there is for the evals to say.

## What this does not do

- **Nothing is stored.** The vectors are computed and thrown away; step 6 keeps them.
- **The scores of one model say nothing about another's,** and a score is not a probability. Do not set a rule
  such as "above 0.6 is relevant" before the evals show what the numbers mean on our questions.
- **Embedding quality depends on the passages.** The problems of lesson 4 are still there (lost formulas, the
  table of contents, OCR errors); the vectors only reflect the text they are given.
- **The whole library is not embedded yet:** about 5 minutes, once, in step 6.

## Check

The model files were downloaded once by the commands in the next block. They are already in place; this is for a
clean clone. The weights are 2.27 GB:

```bash
mkdir -p models/bge-m3
curl -L -o models/bge-m3/config.json https://huggingface.co/BAAI/bge-m3/resolve/main/config.json
curl -L -o models/bge-m3/sparse_linear.pt https://huggingface.co/BAAI/bge-m3/resolve/main/sparse_linear.pt
curl -L -o models/bge-m3/pytorch_model.bin https://huggingface.co/BAAI/bge-m3/resolve/main/pytorch_model.bin
```

Check the weights against the checksum the publisher gives. The two lines must be the same:

```bash
shasum -a 256 models/bge-m3/pytorch_model.bin
curl -s "https://huggingface.co/api/models/BAAI/bge-m3?blobs=true" | python3 -c 'import json,sys; print([s["lfs"]["sha256"] for s in json.load(sys.stdin)["siblings"] if s["rfilename"]=="pytorch_model.bin"][0])'
```

Reproduce the model card's example. Four texts, two questions and two descriptions:

```bash
uv run knowledge_assistant embed "What is BGE M3?" "Defination of BM25" "BGE M3 is an embedding model supporting dense retrieval, lexical matching and multi-vector interaction." "BM25 is a bag-of-words retrieval function that ranks a set of documents based on the query terms appearing in each document"
```

Each text is described with its tokens and its heaviest words. In the dense table the pairs `[1][3]` and `[2][4]` are
high (0.626 and 0.678) and `[1][4]` and `[2][3]` low (0.348 and 0.350). Look at the sparse table: the diagonal is not
1, and the unrelated pairs are 0.

Try the other-language promise. Put a question in your own language next to an English sentence that answers it, and
a sentence that does not:

```bash
uv run knowledge_assistant embed "How do I stop heavy bleeding?" "<the same question in your language>" "Boil water for one minute to make it safe to drink."
```

The two versions of the question are close in the dense table, and both are far from the third text. In the
sparse table they share nothing.

Measure the speed and the memory on real passages. This cuts the library into passages first, which takes
about 11 seconds, then embeds 200 of them:

```bash
uv run knowledge_assistant embed --bench 200
```

See the effect of the batch size:

```bash
KA_MODELS__BATCH_SIZE=64 uv run knowledge_assistant embed --bench 200
KA_MODELS__DEVICE=cpu uv run knowledge_assistant embed --bench 20
```

The second line runs the same model on the processor, to see what the GPU gives; use a small number, because it
is slow.

Last, run the tests:

```bash
uv run pytest -q
```

## Interview angle

**What is an embedding, and how is the model trained?**

An embedding is a vector of numbers that a model makes from a text, so that texts with similar meaning get close
vectors. The model is trained contrastively: it sees pairs of texts that belong together, such as a question and the
passage that answers it, and pairs that do not, and is trained to pull the first kind together and push the second
apart. Search then becomes finding the nearest vectors.

**What is the difference between a dense and a sparse embedding, and why use both?**

A dense vector is a short list of numbers (here 1,024), all of them non-zero, that stands for the meaning of the whole
text. It finds paraphrases and works across languages, but it can blur exact terms. A sparse vector has one slot per
word piece in the vocabulary, almost all empty, with a learned weight for the pieces that occur. It finds exact
words, names and numbers, but has no notion of synonyms. Using both, in a hybrid search, covers each one's
weakness.

**Why scale dense vectors to length 1 and use cosine similarity?**

Then the similarity is a dot product, which is cheap, and it depends only on the direction of the vectors, not on
their length, so a long text and a short one on the same topic are not penalised. A vector database can search by
dot product efficiently.

**Why does batching speed up embedding, and what is the cost?**

The GPU is built for large parallel work, so one batch of texts uses it far better than the same texts one at a time.
The cost is padding: the texts in a batch are padded to the longest, which is wasted work, so sorting by length
keeps the padding small. An attention mask makes sure the padding does not change the result. Past a point, a larger
batch is not faster: we measured that 32 and 64 were slower than 4 to 16.

**How do you check that you implemented a model correctly, when there is no right answer to compare with?**

From several sides: verify the file by its checksum; reproduce the numbers published for an example by the authors;
test the properties that must hold with a tiny model that needs no download, such as the length of the vector, that
padding and batch size do not change a result, that the order is kept; and look at the results on real data. No single
check is enough, and each catches a different kind of mistake.

**How much memory does a model with 568 million parameters need?**

For the weights, the number of parameters times the bytes of one number: about 1.1 GB at 2 bytes (half precision),
2.3 GB at 4 bytes, and under 0.4 GB at 4 bits. On top of that come the activations of the batch being processed and
any memory the framework keeps for reuse. We measured 1.14 GB for the weights and 2.26 GB held by the GPU driver.

**Why must you not rely on a fixed similarity threshold?**

A similarity score is not a probability. Its range depends on the model, and even on the kind of texts, and a
passage that answers a question can score lower than an unrelated one for a different question. A threshold only
means something after it is measured against questions with known answers, which is what the retrieval evals do.
