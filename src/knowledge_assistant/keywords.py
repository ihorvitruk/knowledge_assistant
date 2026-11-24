"""Turn a question in any language into English keywords for the full-text search of Wikipedia (ADR 0003).

The full-text search of a ZIM file matches words, and the ZIM files are in English. So the one language-model
step of the search asks the model for English keywords, and the code checks what comes back. A question that
is already in English gets keywords too, without the filler words.
"""

from collections.abc import Callable
from dataclasses import dataclass

MAX_KEYWORDS = 8

SYSTEM = """You turn a question into keywords for the full-text search of English Wikipedia.

The question may be in any language. Always answer with English keywords.

Rules:
- Use 2 to 4 keywords: single words or short phrases, the most specific first. Every extra keyword narrows the search, so do not pad the list and do not repeat a term in other words.
- Keep only what names the subject. Drop question words, articles, pronouns and other filler.
- Translate everything into English. Write the name of a person, a place, an organization or a thing the way English Wikipedia titles its article, not as it is written in the question and not word by word. For example, the main station of a city is "<City> railway station".
- If the question describes something in plain words and English has a usual term for it, use the term. Prefer the common English term to a scientific or Latin name, unless the question uses one.
- Do not answer the question and do not explain.

Reply with one JSON object and nothing else: {"keywords": ["...", "..."]}"""

Chat = Callable[[str, str], dict]  # (instructions, the question) -> the model's JSON answer


class KeywordsError(Exception):
    """The model did not give usable keywords."""


@dataclass(frozen=True)
class Keywords:
    words: tuple[str, ...]

    @property
    def query(self) -> str:
        """The keywords as the text that the full-text search takes."""
        return " ".join(self.words)


def make_keywords(question: str, chat: Chat) -> Keywords:
    question = question.strip()
    if not question:
        raise ValueError("the question is empty")
    answer = chat(SYSTEM, question)

    wanted = answer.get("keywords")
    if isinstance(wanted, str):
        wanted = [wanted]
    words: list[str] = []
    seen: set[str] = set()
    for item in wanted if isinstance(wanted, list) else []:
        word = item.strip() if isinstance(item, str) else ""
        if word and word.casefold() not in seen:
            seen.add(word.casefold())
            words.append(word)
    if not words:
        raise KeywordsError("the model did not give any keywords")
    return Keywords(tuple(words[:MAX_KEYWORDS]))
