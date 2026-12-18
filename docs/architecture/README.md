# Architecture

How V1 is built. The live working copy, with the component and answer-flow diagrams, is the
Architecture doc: https://claude.ai/artifact/8KDKAnRZXnBhovEtTH9NgP

These files are the record: each accepted ADR is written here and committed on its own.

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](adr/0001-where-code-and-models-run.md) | Where our code and the models run | accepted |
| [0002](adr/0002-model-runtime.md) | Model runtime | accepted |
| [0003](adr/0003-answer-model.md) | Answer model | accepted |
| [0004](adr/0004-book-index.md) | Book index: embeddings, vector store, hybrid search | accepted |
| [0005](adr/0005-reranker.md) | Reranker | accepted |
| [0006](adr/0006-wikipedia-search-through-kiwix.md) | Wikipedia search through Kiwix | accepted |
| [0007](adr/0007-answer-pipeline.md) | Answer pipeline: framework or plain code | accepted |
| [0008](adr/0008-api-no-streaming-in-v1.md) | API, no streaming in V1 | accepted |
| [0009](adr/0009-chat-ui.md) | Chat UI | accepted |
| [0010](adr/0010-chat-store.md) | Chat store | accepted |
| [0011](adr/0011-tracing.md) | Tracing | accepted |
| [0012](adr/0012-config-layout-and-start.md) | Config, layout and how the stack starts | accepted |
| [0013](adr/0013-model-providers.md) | Model providers: Ollama and Gemini over the OpenAI-compatible protocol | accepted |

## Memory budget

Everything fits in 48 GB with about 10–15 GB to spare before Langfuse; Langfuse was the one unknown and
was measured in step 14: about 2.2 to 2.5 GB, so it fits and stays. Only one answer model is loaded at a time.

| What | Runs on | Memory | How we know |
| --- | --- | --- | --- |
| macOS and open apps | — | 8–10 GB | estimate |
| Answer model weights, `qwen3.8:27b` | Ollama, GPU | 18 GB | size on disk |
| Answer model context cache, about 16K tokens | Ollama, GPU | 2–4 GB | estimate; measured in the first answer step |
| bge-m3 and the reranker, half precision, with PyTorch | our code, GPU | 3–4 GB | bge-m3 measured in step 5: 1.14 GB of weights, 2.26 GB held by the GPU driver at batch size 16; the reranker is measured in step 10 |
| Qdrant with the book index | Docker | under 1 GB | the books hold about 15.6 million characters, about 10,000 passages |
| kiwix-serve with 13 ZIM files | Docker | under 1 GB | estimate; it reads the files from disk |
| Postgres | Docker | under 0.5 GB | estimate |
| Langfuse stack (6 containers, `--profile tracing`) | Docker | 2.2–2.5 GB | measured in step 14: 2.21 GiB right after start, 2.16 GiB after a traced `ask` (web 0.96–1.3, ClickHouse 0.4–0.7, worker 0.43, the rest about 0.15) |
| **Total without Langfuse** | | **33–38 GB** | |
| **Total with Langfuse** | | **35–41 GB** | |

- macOS lets the GPU use only part of the memory, by default roughly three quarters (about 36 GB here).
  The model, its cache and the two small models together need about 23–26 GB, within that limit.
- The Docker VM (Colima here) gets a fixed 8 GiB (`colima start --cpu 4 --memory 8`) so the services
  cannot squeeze the model. Measured in step 1: Qdrant, Kiwix and Postgres together use about 75 MB at rest.
- Ollama keeps one model loaded (`OLLAMA_MAX_LOADED_MODELS=1`); the model comparison (ADR 0003) loads
  the candidates one after another.
- Langfuse fits (step 14), so ADR 0011 stays as decided and Phoenix is not needed. Note that the Colima VM has 8 GiB and the six containers use about a third of it.

## Open questions

None of these blocks the implementation plan; each is answered by a measurement in an early step and
written back into its ADR.

| Question | Answered in | ADR |
| --- | --- | --- |
| How much memory does the Langfuse stack take with the model loaded? Langfuse or Phoenix? | the first tracing step | 0011 (answered in step 14: about 2.3 GB, Langfuse) |
| Which Ollama engine, llama.cpp or MLX, is faster on our long prompts? | the model comparison | 0002, 0003 |
| Which model is the smallest that passes the gate? | the model comparison | 0003 |
| Do all 13 ZIM files carry a full-text index? | the first Kiwix step | 0006 |
| How do sources and details ride along with a message in assistant-ui? | the first UI step | 0009 (answered in step 18: in the message's `metadata.custom`) |
| Are the starting numbers right: 400-token passages, 30 + 30 candidates, top 8, 3 articles per ZIM? | the first search eval | 0004, 0005, 0006 |
