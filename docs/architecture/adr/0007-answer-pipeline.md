# ADR 0007: Answer pipeline

Status: accepted, 2026-11-19

## Context

The owner preferences name PydanticAI for the agent. Since then the product settled on a fixed
pipeline with no agent loop: two LLM calls (translate the keywords, write the answer) around code that
searches and ranks. The brief also asks for no framework magic in V1, so every step is visible, and
keeps frameworks for the later cloud version, where they are compared.

## Options

| Option | For | Against |
| --- | --- | --- |
| A. Plain Python: the official OpenAI client against Ollama, Pydantic for data, asyncio for the parallel searches | every step is our own code and easy to explain; nothing hidden; fits two fixed calls | we write the small glue ourselves: prompts, retries, parsing citations |
| B. PydanticAI | typed agents, structured output and streaming out of the box | built around agents and tools we do not use; a layer between the lesson and the call |
| C. LangChain or LlamaIndex | ready RAG pieces | the most hidden logic; planned for the cloud version instead |
| D. DSPy | prompts tuned by optimization | a different way of working, better as a later experiment |

## Decision

A, plain Python.

- Each step is a plain async function with typed input and output (Pydantic models): translate,
  search the books, search Wikipedia, rerank, write the answer.
- The searches run at the same time with asyncio; the answer is streamed token by token.
- The keyword translation asks for JSON that matches a schema; the answer is plain text with citation
  marks [1], [2], which our code checks: every mark must point to a passage that was given.
- The prompt keeps the rules apart from the passages: the passages sit inside clear delimiters and are
  named as data, never instructions (story 3.5).

## Consequences

- PydanticAI and LangChain are not used in V1; the cloud version compares them against this baseline
  on the same evals.
- Tracing (ADR 0011) wraps each function, so the steps in the trace are the functions in the code.
- Moving to an agent later means adding a loop around the same functions, not rewriting them.
