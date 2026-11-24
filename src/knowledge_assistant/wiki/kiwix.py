"""A small client for kiwix-serve: the list of ZIM files, a full-text search in one of them, an article.

kiwix-serve answers in XML (its catalog is an OPDS feed, its search an RSS feed) and serves each article as
an HTML page. Each ZIM has a *content id*, its file name without `.zim`, which is in every link to it.
"""

import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass

START_HINT = "start the services with: docker compose up -d"


class KiwixError(Exception):
    """kiwix-serve could not be reached or refused a request; the message says what to do."""


@dataclass(frozen=True)
class Zim:
    id: str  # the content id: the file name without .zim, as it is in the links
    name: str  # the catalog name: the same without the date (and, for Wikipedia, without the flavour)
    title: str
    language: str
    flavour: str
    articles: int
    fulltext: bool  # whether the file carries a full-text index, so that it can be searched

    def matches(self, wanted: str) -> bool:
        """Is `wanted` this ZIM, by its content id or by its catalog name?"""
        return wanted in (self.id, self.name)


@dataclass(frozen=True)
class Hit:
    title: str
    link: str  # the path of the article on the server, as kiwix-serve gives it
    words: int


@dataclass(frozen=True)
class Found:
    hits: list[Hit]
    total: int  # how many articles matched, of which `hits` are the best


def _tag(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _child(element: ET.Element, name: str) -> ET.Element | None:
    return next((child for child in element if _tag(child) == name), None)


def _text(element: ET.Element, name: str) -> str:
    child = _child(element, name)
    return (child.text or "").strip() if child is not None else ""


def _number(text: str) -> int:
    return int(text.replace(",", "").strip() or 0)


class Kiwix:
    def __init__(self, base_url: str, *, timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _get(self, path: str, what: str) -> bytes:
        url = f"{self.base_url}{path}"
        try:
            with urllib.request.urlopen(url, timeout=self.timeout) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            raise KiwixError(f"kiwix-serve at {self.base_url} could not give {what} (HTTP {error.code})") from error
        except (OSError, ValueError) as error:
            reason = error.reason if isinstance(error, urllib.error.URLError) else error
            raise KiwixError(f"no answer from kiwix-serve at {self.base_url}: {reason}\n{START_HINT}") from error

    def _xml(self, path: str, what: str) -> ET.Element:
        try:
            return ET.fromstring(self._get(path, what))
        except ET.ParseError as error:
            raise KiwixError(f"kiwix-serve at {self.base_url} answered {what} in a form that is not XML") from error

    def zims(self) -> list[Zim]:
        """Every ZIM file kiwix-serve serves."""
        feed = self._xml("/catalog/v2/entries?count=1000", "its catalog")
        zims = []
        for entry in feed:
            if _tag(entry) != "entry":
                continue
            link = next((c.get("href", "") for c in entry if _tag(c) == "link" and c.get("type") == "text/html"), "")
            tags = _text(entry, "tags").split(";")
            zims.append(
                Zim(
                    id=link.rstrip("/").rsplit("/", 1)[-1],
                    name=_text(entry, "name"),
                    title=_text(entry, "title"),
                    language=_text(entry, "language"),
                    flavour=_text(entry, "flavour"),
                    articles=_number(_text(entry, "articleCount")),
                    fulltext="_ftindex:yes" in tags,
                )
            )
        return zims

    def search(self, zim_id: str, keywords: str, *, limit: int) -> Found:
        """The best `limit` articles of one ZIM for the keywords, by its full-text search."""
        query = urllib.parse.urlencode({"content": zim_id, "pattern": keywords, "pageLength": limit, "format": "xml"})
        try:
            channel = self._xml(f"/search?{query}", f"a search in {zim_id}")
        except KiwixError as error:
            raise KiwixError(f"search in {zim_id} failed: {error}") from error
        channel = _child(channel, "channel")
        hits, total = [], 0
        for element in channel if channel is not None else []:
            if _tag(element) == "totalResults":
                total = _number(element.text or "")
            elif _tag(element) == "item":
                hits.append(Hit(_text(element, "title"), _text(element, "link"), _number(_text(element, "wordCount"))))
        return Found(hits, total)

    def fetch(self, link: str) -> str:
        """The HTML page of an article, from the link a search gave."""
        return self._get(link, f"the page {link}").decode("utf-8", errors="replace")
