"""Turn the XHTML inside an EPUB into headings and paragraphs, using only the standard library."""

from html.parser import HTMLParser

from knowledge_assistant.books.model import Block

HEADINGS = {f"h{level}" for level in range(1, 7)}
# Tags that end the paragraph being collected, so text on two sides of one never runs together.
BLOCK_TAGS = HEADINGS | {
    "p", "div", "li", "ul", "ol", "tr", "td", "th", "table", "section", "article",
    "blockquote", "pre", "figure", "figcaption", "dt", "dd", "header", "footer",
    "aside", "nav", "caption", "hr",
}  # fmt: skip
# Tags whose content is not text for a reader.
SKIPPED_TAGS = {"head", "script", "style", "template"}


class _Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[Block] = []
        self._text: list[str] = []
        self._heading: int | None = None
        self._skipping = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in SKIPPED_TAGS:
            self._skipping += 1
        elif self._skipping:
            return
        elif tag == "br":
            # A line break inside a heading is a space; elsewhere it ends the paragraph.
            if self._heading is None:
                self._end_block()
            else:
                self._text.append(" ")
        elif tag in BLOCK_TAGS:
            self._end_block()
            if tag in HEADINGS:
                self._heading = int(tag[1])

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIPPED_TAGS:
            self._skipping = max(0, self._skipping - 1)
        elif self._skipping:
            return
        elif tag in BLOCK_TAGS:
            self._end_block()
            if tag in HEADINGS:
                self._heading = None

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            self._text.append(data)

    def _end_block(self) -> None:
        text = " ".join("".join(self._text).split())
        self._text.clear()
        if text:
            self.blocks.append(Block(self._heading, text))


def parse_html_blocks(markup: str) -> list[Block]:
    collector = _Collector()
    collector.feed(markup)
    collector.close()
    collector._end_block()
    return collector.blocks
