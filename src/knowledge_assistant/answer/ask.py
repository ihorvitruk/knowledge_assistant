"""The steps of an answer that the command line and the API share (stories 3.1, 3.3, 4.2).

The two differ only in how the model is called: `ask` reads the stream in its own thread and prints it, the API reads
it in the event loop so a Stop can cancel it. What goes in (`prepare`) and what comes out (`finish`) is the same code.
"""

from dataclasses import dataclass

from knowledge_assistant.answer.citations import Citations, check_citations
from knowledge_assistant.answer.prompt import build_messages
from knowledge_assistant.answer.sources import Source, sources_from
from knowledge_assistant.chats.record import answer_details
from knowledge_assistant.chats.store import AnswerDetails
from knowledge_assistant.llm import Generation
from knowledge_assistant.search.combined import Combined


@dataclass(frozen=True)
class Prompt:
    sources: list[Source]  # the numbered passages given to the model
    messages: list[dict]


@dataclass(frozen=True)
class Answered:
    text: str
    citations: Citations
    details: AnswerDetails


def prepare(question: str, found: Combined) -> Prompt:
    """Number the found passages as sources and build the two messages for the model."""
    sources = sources_from(found.results)
    return Prompt(sources, build_messages(question, sources))


def finish(provider: str, model: str, found: Combined, prompt: Prompt, generation: Generation, trace_id: str | None = None) -> Answered:
    """Check the citation marks of the answer and collect the details of how it was made (`trace_id`: its trace, if any)."""
    citations = check_citations(generation.text, len(prompt.sources))
    details = answer_details(provider, model, found, prompt.sources, citations.cited, citations.unknown, generation, trace_id)
    return Answered(generation.text, citations, details)
