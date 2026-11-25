"""Searching the index: a question in, the best passages out."""

from knowledge_assistant.search.books import Result, search_books
from knowledge_assistant.search.combined import Candidate, Combined, Ranked, SearchFailed, search_all

__all__ = ["Candidate", "Combined", "Ranked", "Result", "SearchFailed", "search_all", "search_books"]
