# Lesson 2: The first call to the model

Plan step 2. ADRs: 0002 (the runtime), 0003 (the model).

By the end of this lesson `uv run knowledge_assistant ask --no-search "..."` answers from the model
alone and prints the numbers that describe how the answer was made: tokens, time to the first token,
speed and memory.

All numbers in this lesson were measured on this laptop on 2026-11-24 with `qwen3.8:27b` in Ollama
0.40.13. They are examples of how to read the output, not promises; they will differ on another
machine, and some of them (the long prompt) change an architecture decision, as the last part says.

## Theory in short

What is done here and what for. The details follow in the next part.

**What a model does.** It predicts the next **token** (a piece of text: a word, a fragment, punctuation) given the text so far,
and writes an answer by doing this over and over. Other languages need more tokens per word, so they cost more.

**Two phases with different limits.** **Prefill**: the model reads the whole prompt at once, limited by computing power; it
is the wait before the first token. **Decode**: it writes one token at a time and must read all its weights from memory for
each, limited by memory speed; it is the writing speed. In RAG the prompt is long (passages) and the answer short, so
prefill decides how long the user waits. We measured 71 tokens/s of prefill and 11 to 16 tokens/s of decode.

**Memory.** The weights are 27.8 billion numbers; **quantization** (here 4 bits) shrinks them to 18.5 GB and also speeds up
decoding, at a small cost in accuracy. The **KV cache** keeps what the model computed for earlier tokens and grows with the
context (about 0.25 MB per token here). **Prompt caching** reuses the cache when a new prompt starts with the same tokens, so
put what never changes (instructions) first and what changes (passages, question) last.

**Behaviour to know.** A cold start reads the model from disk (10 s against 0.2 s warm). Ollama unloads a model after
5 minutes idle. A **thinking** model writes reasoning tokens before the answer; they cost time and can be turned off with
`reasoning_effort`.

**The call.** Our code uses only the OpenAI-compatible `POST /v1/chat/completions`, with **streaming**, because only a stream
shows when the first token arrives. The `ask` command prints the answer on stdout and the numbers on stderr.

**The finding that matters:** a RAG prompt of 3,000 to 4,000 tokens means a 40 to 55 second wait for the first word on this
setup. This is recorded for step 15 (model comparison), not fixed here.

**Mistakes to avoid:** judging memory by the process size (the weights are in GPU memory); changing the start of a prompt on
every request (loses the cache); assuming the first request is typical (it is the cold one).

## Theory in detail

### What a language model does

A language model does one thing: given some text, it predicts the next piece of text. To write an
answer it does this over and over, appending each predicted piece to the text and predicting again.

The "piece" is a **token**. A tokenizer cuts text into tokens: whole common words, fragments of rarer
words, punctuation, spaces. Each token is a number the model can work with, and the tokenizer turns
numbers back into text. In English a token is roughly three quarters of a word. Text in other languages
usually needs more tokens per word, so the same question costs more in them.

Before the question reaches the model, the chat is wrapped in a template of special tokens that mark
who speaks. That is why a 12-word question was measured at 26 prompt tokens.

### Two phases: prefill and decode

Every answer has two phases with different bottlenecks. This is the most useful thing to know about
running a model.

| | Prefill | Decode |
| --- | --- | --- |
| What happens | the model reads the whole prompt at once and builds its internal state | the model writes the answer one token at a time |
| Limited by | computing power: all prompt tokens are processed in parallel | memory speed: for every new token the model must read all its weights from memory |
| It shows up as | the wait before the first token (time to first token) | the speed of writing (tokens per second) |
| Grows with | the length of the prompt | the length of the answer |
| Measured here | 2,799 tokens took 39.45 s, about 71 tokens/s | 11 to 16 tokens/s |

A rough check of the decode side: 11.5 tokens/s times the 18.5 GB of weights is about 210 GB/s, which is
the speed at which this GPU read the weights from memory. Decode speed is therefore set mostly by the
size of the weights, not by how clever the code is.

This is why a **mixture-of-experts** model (such as `qwen3.6:35b-a3b`, only about 3B parameters active
per token) writes much faster than a **dense** model of similar size: it reads far fewer weights for
each token. The brief prefers dense models for accuracy, so that model is on the ADR 0003 shortlist
only for comparison.

For a RAG system the prompt is long (a question plus several passages, a few thousand tokens) and the
answer is short. So prefill, not decode, decides how long the user waits for the first word.

### Quantization

A model's knowledge is its weights: 27.8 billion numbers. Stored with 16 bits each, they would need
about 56 GB, more than we want in 48 GB. **Quantization** stores each weight with fewer bits. Our model
uses `nvfp4`, a 4-bit format with scale factors, and the file is 18.5 GB.

The gain is twofold: less memory, and faster decoding, because fewer bytes are read per token. The
price is a small loss of accuracy. So "the smallest model that passes the eval" (ADR 0003) has two
knobs: how many parameters, and how many bits per parameter.

### Context window and the KV cache

To predict the next token, the model looks at all earlier tokens. Recomputing their keys and values for
every new token would be far too slow, so the model keeps them in memory: the **KV cache**. It grows
with every token of prompt and answer.

We saw this directly. The memory that `ollama ps` reports for the model grew from 18.5 GB at the first
request to 19.8 GB after the long prompt, which added about 0.7 GB for roughly 2,800 tokens, about
0.25 MB per token (a rough figure from one measurement). The model supports a context of 262,144
tokens, and Ollama chose 98,304 for this laptop. The memory is used as the cache fills, not reserved up
front, so a filled context would cost many GB. The memory budget assumed 16K tokens (about 4 GB), and
the measurement agrees. Capping the context size is a later step.

### Prompt caching

The second request in our test reported `21 from the cache`: the server kept the KV cache of the
previous prompt, saw that the new prompt started with the same tokens, and skipped their prefill. The
time to the first token fell from 10.07 s to 0.22 s. (The 10 s also included loading the model; the
next part.)

The rule that follows: put what does not change first (the instructions) and what changes last (the
retrieved passages and the question), so that the unchanged beginning can be served from the cache.

### Cold start and keep-alive

The first request after the model was unloaded had to read 18.5 GB from disk: 10.07 s to the first
token, against 0.22 s warm. Ollama keeps a model loaded for 5 minutes after the last request (the
`UNTIL` column of `ollama ps`) and then unloads it. The brief asks for a warm-up call at start; that
comes later.

### Thinking models

Some models write reasoning tokens before the answer. The API streams them in a separate field
(`reasoning`), apart from the answer (`content`), but they count as generated tokens and cost time.
With the model's default thinking level, a two-sentence answer took 11.2 s, of which 5.9 s was thinking;
with thinking off, 4.9 s.

The standard OpenAI parameter `reasoning_effort` controls it, and `none` turns thinking off. The levels
a model accepts are model-specific: `ollama show qwen3.8:27b` lists `false`, `low`, `medium`, `xhigh`,
with `medium` as the default. ADR 0003 says to try the answer with thinking on and off in the eval.

### The API, and why we stream

Our code calls only `POST /v1/chat/completions`, the OpenAI-compatible endpoint (ADR 0002). The
request carries the model name and the list of messages. With `stream: true` the reply is a series of
small `data:` lines (server-sent events), each holding a few characters. With
`stream_options: {"include_usage": true}` the last line carries the token counts.

The V1 API will return the whole answer at once (ADR 0008), but this function streams anyway, for two
reasons: streaming is the only way to measure the time to the first token, and V1.1 will pass the
stream on to the chat.

### Where the memory shows

A process-level tool is misleading here. The Ollama runner process showed a resident size (RSS) of only
0.3 to 1.1 GB, while the machine's wired memory was 20.3 GB: the model's weights live in GPU memory
that the system wires down, not in the process's own heap. Ask Ollama instead: `ollama ps`, or `/api/ps`,
which is what `ask` uses to print the memory line. That call is Ollama-only. It is a diagnostic kept in
one function (`loaded_model_info`) that returns nothing if the server cannot answer, so the answer path
stays plain OpenAI.

## What the code does

- `llm.py`: `stream_chat` sends the chat and reads the stream with the official `openai` client,
  measuring the time to the first token, to the first answer token and the total. It returns a
  `Generation` with the text and the numbers. Errors become `LLMError` with a message that says what to
  do (Ollama not running, model not installed, server error). `format_stats` turns the numbers into
  lines.
- `cli.py`: the `ask` command. The answer goes to stdout and the numbers to stderr, so the answer can be
  piped to a file. Without `--no-search` it says that search comes in steps 3 to 10.
- Settings: `ollama.timeout_seconds`, how long to wait with no data arriving. It only catches a hung
  server; answers are not limited in time.
- Tests: a fake Ollama (a small HTTP server that streams scripted chunks) and a scripted clock make the
  timing exact and the tests independent of the real model.

## Measured on this laptop

| Run | Prompt | Answer | First token | Total | Speed |
| --- | --- | --- | --- | --- | --- |
| A. cold start, thinking off | 26 tokens | 58 tokens | 10.07 s | 15.1 s | 11.5 tokens/s |
| B. the same, warm | 26 tokens, 21 cached | 54 tokens | 0.22 s | 4.9 s | 11.2 tokens/s |
| C. thinking at default | 24 tokens, 21 cached | 174 tokens | 0.21 s, answer at 6.14 s | 11.2 s | 15.7 tokens/s |
| D. long prompt, thinking off | 2,799 tokens | 72 tokens | 39.45 s | 44.3 s | 14.7 tokens/s |

## What this changes in the plan

Run D matters. A RAG prompt with the eight passages from ADR 0005 is about 3,000 to 4,000 tokens. At
71 tokens/s of prefill, the user would wait 40 to 55 seconds for the first word, even with the answer
short. The brief says LLM time is not limited, so this is not a failure, but it will dominate every
eval run (25 questions would take about 20 minutes on the prefill alone) and the chat.

Ollama ran this model with the `mlx` engine, and ADR 0002 flagged exactly this risk: the blogs found MLX
writing faster but reading long prompts slower than llama.cpp. We have not measured that comparison; it
is part of step 15. It may also lead to fewer or shorter passages, a smaller model or a different
engine. This lesson only records the number, so that the decision is made on evidence.

## Check

Ollama must be running, and the model installed:

```bash
ollama list
```

Ask a question with thinking turned off:

```bash
uv run knowledge_assistant ask --no-search --thinking none "What is a token in a language model? Answer in two sentences."
```

The answer prints first. Below it come the numbers: prompt and answer tokens, time to first token,
total time, speed and memory. Run exactly the same command again: the prompt line now says how many
tokens came from the cache, and the first token comes in well under a second.

Ask with the model's default thinking, and compare the total time and the `thinking` line:

```bash
uv run knowledge_assistant ask --no-search "What is a token in a language model? Answer in two sentences."
```

See a cold start. Unload the model, then ask again:

```bash
ollama stop qwen3.8:27b
uv run knowledge_assistant ask --no-search --thinking none "What is a token in a language model? Answer in two sentences."
```

See what a long prompt does to the time to the first token. This sends about 12,000 characters of a
book as the prompt:

```bash
TEXT=$(pdftotext -f 20 -l 40 library/books/atp-3-50-21-survival-2018.pdf - | tr -s '\n ' | head -c 12000)
uv run knowledge_assistant ask --no-search --thinking none "Summarize the following text in one sentence.

$TEXT"
```

Last, see the error messages. Each of these changes one setting for one command only:

```bash
KA_OLLAMA__BASE_URL=http://localhost:1/v1 uv run knowledge_assistant ask --no-search "Say hello."
KA_OLLAMA__ANSWER_MODEL=nope uv run knowledge_assistant ask --no-search "Say hello."
```

The first says it cannot reach Ollama and how to start it. The second says the model is not installed
and gives the `ollama pull` command. Both exit with code 1.

The model stays in memory for 5 minutes after the last request. To free the memory at once, run
`ollama stop qwen3.8:27b`.

## Interview angle

**What are prefill and decode, and what limits each?**

Prefill processes the whole prompt in parallel and builds the model's internal state; it is limited by
computing power and decides the time to the first token. Decode then generates one token at a time,
and each token needs all the weights read from memory, so it is limited by memory bandwidth and decides
the tokens per second. Long prompts with short answers, as in RAG, are prefill-bound.

**What is the KV cache, and why does it matter for memory?**

For every token the model has seen, it stores the keys and values that attention needs, so it does not
recompute them for each new token. The cache grows linearly with the number of tokens in the context,
so a long context costs a lot of memory on top of the weights. We measured about 0.25 MB per token on
this model, which is why the context size is a budget decision.

**Why does quantization make decoding faster, not only the file smaller?**

Decoding is limited by how fast the weights can be read from memory. With 4 bits per weight instead of
16, a token needs a quarter of the bytes, so the same memory bandwidth gives more tokens per second. The
cost is a small loss of accuracy.

**What is the time to first token, and what drives it in a RAG system?**

It is the time from sending the request until the first generated token arrives. It is made of loading
the model if it is cold, and of prefill. In RAG the prompt carries the retrieved passages, so prefill
grows with how many passages and how long they are; that is usually the largest share of the wait.

**What is prompt caching, and how do you design prompts for it?**

The server keeps the KV cache of a previous prompt, and a new prompt that starts with the same tokens
skips their prefill. To benefit, put the part that never changes (instructions, rules) at the start of
the prompt and the part that changes (retrieved passages, the question) at the end.

**Why is a mixture-of-experts model faster than a dense model of the same total size?**

A mixture-of-experts model routes each token through only a few of its experts, so it reads only the
active part of the weights per token, such as 3B of 35B. Decoding is memory-bound, so reading less
means faster. Its total memory footprint is still the full 35B, and the brief expects dense models to
be more accurate.

**Why stream the response if the user sees the whole answer at once?**

Streaming is the only way to see when the first token arrives, which separates prefill from decode and
shows where the time goes. It also makes later features, showing the answer as it is written, a small
change instead of a rewrite.
