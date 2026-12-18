"""The HTTP API over the pipeline (ADR 0008, step 17).

`POST /api/chat` answers one question and returns the whole answer as JSON. It takes 60 to 120 seconds, so the
request can be cancelled: when the client goes away (the chat's Stop button), the work is cancelled, and the
connection to Ollama is closed, which stops the model. Only one question is answered at a time: the model and the
GPU are shared, so a second one at the same moment would make both slower, and it gets "429 busy" at once.

The models, Qdrant and Postgres are opened once, by `server.py`, and given here; the tests give fakes.
"""

import asyncio
import contextlib
from collections.abc import Callable

import psycopg
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from knowledge_assistant import scores, tracing
from knowledge_assistant.answer import ask as answer_steps
from knowledge_assistant.api import schemas
from knowledge_assistant.chats.store import ChatStore, ChatStoreError
from knowledge_assistant.checks import run_checks
from knowledge_assistant.config import Settings
from knowledge_assistant.llm import LLMError, astream_chat
from knowledge_assistant.providers import NoFreeQuota, get_provider, provider_statuses
from knowledge_assistant.search import Combined, SearchFailed

Search = Callable[..., Combined]  # (question, top, keywords, llm=None) -> the ranked passages; `llm` names the model the question goes to
DISCONNECT_POLL_SECONDS = 0.25
BUSY_GRACE_SECONDS = 2.0  # a question right after a Stop may arrive before the server has seen the Stop
STATUS_CLIENT_CLOSED = 499  # nobody reads this one: the client is gone (nginx's name for it)


def create_app(settings: Settings, search: Search, store: ChatStore, busy_grace_seconds: float = BUSY_GRACE_SECONDS) -> FastAPI:
    app = FastAPI(title="Knowledge Assistant", description="Answers from the books and offline Wikipedia, with sources.")
    state = {"busy": False}
    no_quota: set[str] = set()  # models that said "no free quota"; kept in memory until the server stops (Google's list cannot say it)

    def stored(call, *args):
        """A call into the chat store, as plain words when it fails."""
        try:
            return call(*args)
        except (ChatStoreError, psycopg.Error) as error:
            raise HTTPException(503, f"the chat store does not work: {error}") from error

    @app.post("/api/chat", response_model=schemas.ChatReply)
    async def ask(body: schemas.ChatRequest, request: Request):
        if body.chat_id is not None and await asyncio.to_thread(stored, store.get_chat, body.chat_id) is None:
            raise HTTPException(404, f"there is no chat {body.chat_id}")
        waited = 0.0
        while state["busy"] and waited < busy_grace_seconds:
            await asyncio.sleep(DISCONNECT_POLL_SECONDS / 5)
            waited += DISCONNECT_POLL_SECONDS / 5
        if state["busy"]:
            raise HTTPException(429, "another question is being answered; wait for it or stop it")
        state["busy"] = True
        try:
            work = asyncio.create_task(_answer(settings, search, body, no_quota))
            answered = await _until_the_client_leaves(request, work)
            if answered is None:
                return Response(status_code=STATUS_CLIENT_CLOSED)
        finally:
            state["busy"] = False
        reply = await asyncio.to_thread(stored, _save, store, body, answered)
        _with_trace_links(settings, reply)
        return reply

    @app.get("/api/chats", response_model=list[schemas.ChatSummaryOut])
    def chats():
        return stored(store.list_chats)

    @app.get("/api/chats/{chat_id}", response_model=schemas.ChatOut)
    def chat(chat_id: int):
        found = stored(store.get_chat, chat_id)
        if found is None:
            raise HTTPException(404, f"there is no chat {chat_id}")
        return _with_trace_links(settings, schemas.ChatOut.model_validate(found, from_attributes=True))

    @app.delete("/api/chats/{chat_id}", status_code=204)
    def delete_chat(chat_id: int):
        if not stored(store.delete_chat, chat_id):
            raise HTTPException(404, f"there is no chat {chat_id}")

    @app.put("/api/messages/{message_id}/rating", response_model=schemas.RatingOut)
    async def rate(message_id: int, body: schemas.RatingIn):
        """Rate an answer, or change its rating. The score goes to the answer's trace if there is one; if Langfuse is down the rating is still saved."""
        value = 1 if body.value == "up" else -1
        saved = await asyncio.to_thread(stored, store.rate, message_id, value, body.comment)
        if saved is None:
            raise HTTPException(404, f"there is no answer {message_id}")
        trace_id = await asyncio.to_thread(stored, store.get_answer_trace_id, message_id)
        sent = await asyncio.to_thread(scores.send_rating, settings, message_id, trace_id, value, saved.comment)
        if sent:
            await asyncio.to_thread(stored, store.mark_sent_to_trace, message_id)
        return schemas.RatingOut.model_validate(saved, from_attributes=True).model_copy(update={"sent_to_trace": sent})

    @app.delete("/api/messages/{message_id}/rating", status_code=204)
    async def unrate(message_id: int):
        """Take the rating back, and its score off the trace."""
        if not await asyncio.to_thread(stored, store.unrate, message_id):
            raise HTTPException(404, f"answer {message_id} has no rating")
        trace_id = await asyncio.to_thread(stored, store.get_answer_trace_id, message_id)
        await asyncio.to_thread(scores.remove_rating, settings, message_id, trace_id)

    @app.get("/api/rating-guide", include_in_schema=False)
    def rating_guide():
        """The guide of story 5.3 as Markdown, for the panel next to the rating buttons."""
        guide = settings.api.rating_guide
        if not guide.is_file():
            raise HTTPException(404, f"the rating guide {guide} does not exist")
        return PlainTextResponse(guide.read_text(encoding="utf-8"), media_type="text/markdown; charset=utf-8")

    @app.get("/api/books/{path:path}", include_in_schema=False)
    def book(path: str):
        """A PDF of the library, for the source cards (`#page=N` in the link opens it at that page). Nothing else is served."""
        root = settings.library.books_dir.resolve()
        file = (root / path).resolve()
        if file.suffix.lower() != ".pdf" or not file.is_relative_to(root) or not file.is_file():
            raise HTTPException(404, "there is no such book")
        return FileResponse(file, media_type="application/pdf")

    @app.get("/api/models", response_model=schemas.ModelsOut)
    def models():
        """Every provider and its models. Never fails: a provider that cannot answer is listed as unavailable, with a hint."""
        return schemas.ModelsOut(
            default_provider=settings.llm.provider,
            default_model=settings.llm.answer_model,
            providers=[schemas.ProviderOut(**vars(status)) for status in provider_statuses(settings, no_quota)],
        )

    @app.get("/api/health", response_model=schemas.HealthOut)
    def health():
        checks = run_checks(settings)  # the same checks as `knowledge_assistant check`
        return schemas.HealthOut(ok=all(c.ok for c in checks), checks=[schemas.CheckOut(**vars(c)) for c in checks])

    _serve_the_ui(app, settings.api.ui_dir)  # last: the API routes above are matched first
    return app


def _with_trace_links(settings: Settings, out):
    """Fill `trace_url` of every answer that has a trace id (Langfuse opens `/trace/<id>` in its project). Returns `out`."""
    messages = out.messages if isinstance(out, schemas.ChatOut) else [out.question, out.answer]
    for message in messages:
        if message.answer is not None and message.answer.trace_id:
            message.answer.trace_url = f"{settings.tracing.url.rstrip('/')}/trace/{message.answer.trace_id}"
    return out


UI_NOT_BUILT = (
    "<!doctype html><title>Knowledge Assistant</title><body style='font-family:sans-serif;max-width:40em;margin:3em auto'>"
    "<h1>The chat UI is not built yet</h1><p>The API works (see <a href='/docs'>/docs</a>). To build the chat:</p>"
    "<pre>cd ui\nnpm install\nnpm run build</pre><p>then reload this page.</p></body>"
)


def _serve_the_ui(app: FastAPI, ui_dir) -> None:
    """The built chat UI at `/` (ADR 0009): `index.html`, and the files Vite made under `/assets`.

    Without a build, `/` says how to make one. `index.html` is read when it is asked for; the `/assets` folder exists
    only after a build, so restart `serve` after the first build.
    """
    assets = ui_dir / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="ui-assets")

    @app.get("/", include_in_schema=False)
    def index():
        page = ui_dir / "index.html"
        return FileResponse(page) if page.is_file() else HTMLResponse(UI_NOT_BUILT)


async def _answer(settings: Settings, search: Search, body: schemas.ChatRequest, no_quota: set[str]) -> answer_steps.Answered:
    """Search, then write the answer. The search runs in a thread and cannot be interrupted; the model can."""
    provider = body.provider or settings.llm.provider
    model = body.model or settings.llm.answer_model
    changes = {"provider": provider, "answer_model": model}
    if provider != settings.llm.provider and settings.llm.keywords_provider is None:
        changes["keywords_model"] = None  # the keywords go where the answer goes (so a local choice sends nothing online): to the same model
    llm = settings.llm.model_copy(update=changes)
    writer = settings.model_copy(update={"llm": llm})
    try:
        get_provider(writer)  # a provider without a key is refused now, not after the search
    except LLMError as error:
        raise HTTPException(502, str(error)) from error
    top = body.top or settings.search.top
    # One trace for the whole question, like `ask` (step 14).
    with tracing.span("ask", input=body.question, trace_name="ask", tags=["ask", "rag"], environment="chat") as step:
        try:
            found = await asyncio.to_thread(search, body.question, top, None, llm)
        except SearchFailed as error:
            raise HTTPException(502, str(error)) from error
        prompt = answer_steps.prepare(body.question, found)
        try:
            generation = await astream_chat(writer, prompt.messages, thinking=body.thinking)
        except NoFreeQuota as error:
            no_quota.add(error.model)  # the picker greys this model out from now on
            raise HTTPException(502, str(error)) from error
        except LLMError as error:
            raise HTTPException(502, str(error)) from error
        answered = answer_steps.finish(provider, model, found, prompt, generation, step.trace_id)
        step.output(answered.text)
        step.metadata(cited=answered.citations.cited, unknown_citations=answered.citations.unknown, keywords=found.keywords)
        return answered


async def _until_the_client_leaves(request: Request, work: asyncio.Task):
    """Wait for `work`. If the client disconnects first, cancel it and return None."""
    try:
        while True:
            done, _ = await asyncio.wait({work}, timeout=DISCONNECT_POLL_SECONDS)
            if done:
                return work.result()
            if await request.is_disconnected():
                return None
    finally:
        if not work.done():
            work.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await work


def _save(store: ChatStore, body: schemas.ChatRequest, answered: answer_steps.Answered) -> schemas.ChatReply:
    """Save the question and its answer, in a new chat unless `chat_id` is given, and return both as saved."""
    if body.chat_id is None:
        chat_id = store.start_chat(body.question)
    else:
        chat_id = body.chat_id
        store.add_question(chat_id, body.question)
    store.add_answer(chat_id, answered.text, answered.details)
    chat = store.get_chat(chat_id)
    question, answer = chat.messages[-2], chat.messages[-1]
    return schemas.ChatReply.model_validate(
        {"chat_id": chat_id, "title": chat.title, "question": question, "answer": answer}, from_attributes=True
    )
