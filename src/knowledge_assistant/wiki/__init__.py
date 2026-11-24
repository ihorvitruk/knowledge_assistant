"""Wikipedia and the other ZIM files, searched through kiwix-serve (ADR 0006)."""

from knowledge_assistant.wiki.articles import WikiPassage, article_passages
from knowledge_assistant.wiki.kiwix import Found, Hit, Kiwix, KiwixError, Zim
from knowledge_assistant.wiki.search import WikiResult, WikiSearch, search_wiki

__all__ = [
    "Found",
    "Hit",
    "Kiwix",
    "KiwixError",
    "WikiPassage",
    "WikiResult",
    "WikiSearch",
    "Zim",
    "article_passages",
    "search_wiki",
]
