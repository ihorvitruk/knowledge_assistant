"""DOCX files: a zip archive; the text is in word/document.xml, one <w:p> per paragraph."""

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from knowledge_assistant.books.model import Block, Book, BookSkipped, units_from_blocks

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
CORE_DC = "{http://purl.org/dc/elements/1.1/}"
HEADING_STYLE = re.compile(r"heading\s*([1-9])", re.IGNORECASE)


def _heading_level(paragraph: ET.Element) -> int | None:
    style = paragraph.find(f"{W}pPr/{W}pStyle")
    style_id = (style.get(f"{W}val") if style is not None else "") or ""
    match = HEADING_STYLE.fullmatch(style_id.strip())
    if match:
        return int(match.group(1))
    if style_id.strip().lower() == "title":
        return 1
    # A document in another language names its heading styles differently, but a
    # heading still carries an outline level (0 is the top level).
    outline = paragraph.find(f"{W}pPr/{W}outlineLvl")
    if outline is not None and (outline.get(f"{W}val") or "").isdigit():
        return int(outline.get(f"{W}val")) + 1
    return None


def _paragraph_text(paragraph: ET.Element) -> str:
    parts = []
    for element in paragraph.iter():
        if element.tag == f"{W}t":
            parts.append(element.text or "")
        elif element.tag == f"{W}tab":
            parts.append("\t")
        elif element.tag in (f"{W}br", f"{W}cr"):
            parts.append("\n")
    return "".join(parts)


def _metadata(archive: zipfile.ZipFile) -> tuple[str | None, str | None]:
    try:
        core = ET.fromstring(archive.read("docProps/core.xml"))
    except (KeyError, ET.ParseError):
        return None, None

    def text(tag: str) -> str | None:
        element = core.find(tag)
        if element is None or not element.text or not element.text.strip():
            return None
        return " ".join(element.text.split())

    return text(f"{CORE_DC}title"), text(f"{CORE_DC}creator")


def read_docx(path: Path) -> Book:
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as error:
        raise BookSkipped(
            "not a valid DOCX (it is not a zip archive; it may be protected by a password)"
        ) from error

    with archive:
        try:
            document = ET.fromstring(archive.read("word/document.xml"))
        except (KeyError, ET.ParseError) as error:
            raise BookSkipped("not a valid DOCX (no readable word/document.xml)") from error
        title, author = _metadata(archive)

    # Paragraphs inside tables come out in order too: iter() walks the whole tree.
    blocks = [Block(_heading_level(p), _paragraph_text(p)) for p in document.iter(f"{W}p")]
    units = units_from_blocks(blocks)
    if not units:
        raise BookSkipped("no text found in the DOCX")
    return Book(
        path, "docx", title or path.stem, author, tuple(units),
        title_from="metadata" if title else "file name",
        author_from="metadata" if author else "none",
    )
