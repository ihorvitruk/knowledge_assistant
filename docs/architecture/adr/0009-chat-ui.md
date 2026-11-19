# ADR 0009: Chat UI

Status: accepted, 2026-11-19

## Context

The owner preferences name React and TypeScript with the Vercel AI SDK and assistant-ui. ADR 0008
removed streaming from V1, and the AI SDK's chat hook is built around a stream. The chat needs: a
message thread, a list of past chats, the source list and a details panel under each answer, a model
picker, rating buttons, a working indicator and Stop (Epics 4 and 5). The interface text is in English.

## Options

| Option | For | Against |
| --- | --- | --- |
| A. React + TypeScript + assistant-ui, with its local runtime and our own adapter | ready chat parts (thread, composer, Stop, chat list) with our own backend; the adapter can return the whole answer now and stream later; what many AI products use | a library to learn; the chat list needs an adapter to our API |
| B. React + Vercel AI SDK chat hook | widely used | built for streaming; without a stream it adds little |
| C. React chat written from scratch | nothing hidden | weeks of UI work that is not AI engineering |
| D. Streamlit or Gradio | Python only, very fast to start | hard to shape into this chat (panels, chat list); not what products are built with |

## Decision

A, React + TypeScript + assistant-ui, without the Vercel AI SDK in V1.

- assistant-ui's local runtime gets one adapter function: it sends the question to `POST /api/chat`
  with the abort signal, so Stop cancels the request, and returns the whole answer
  ([assistant-ui docs](https://www.assistant-ui.com/docs/runtimes/custom/local-runtime)).
- The list of past chats uses its remote thread list adapter over `GET /api/chats` and
  `DELETE /api/chats/{id}`.
- The source list, the details panel, the model picker and the rating buttons are our own small
  components around its message view.
- In V1.1 the same adapter turns into a stream (it can yield parts as they arrive); whether the AI SDK
  is needed then is decided then.
- The app is built with Vite. During lessons it runs on Vite's dev server; for daily use FastAPI serves
  the built files, so the chat opens at the API's own address.

## Consequences

- How sources and details ride along with a message in assistant-ui is checked in the first UI step
  and noted in this ADR.
- Node.js is needed to build the UI; the README says which version.
- The UI talks only to our API, never to Ollama or the other services directly.
