"""PDF files, read with PDFium (through pypdfium2).

A PDF stores where to draw each piece of text on a page. It has no paragraphs
or chapters, only pages. Some PDFs are scans: each page is a picture with no
text at all, and reading those needs OCR, which is not part of V1.
"""

import re
from pathlib import Path

import pypdfium2 as pdfium

from knowledge_assistant.books.cleanup import remove_running_headers
from knowledge_assistant.books.model import Book, BookSkipped, Unit, clean_text

# A scan may still have a stray page number as text on a few pages. A book is
# treated as a scan when fewer than this share of its pages has any text.
MIN_SHARE_OF_PAGES_WITH_TEXT = 0.1


def page_text(raw: str) -> str:
    """The text of one page, cleaned.

    PDFium writes a hyphen that fell at the end of a line, as in "self-aid", as the
    character U+FFFE and drops the line break. Put the hyphen back.
    """
    return clean_text(raw.replace("\ufffe", "-"))


def read_pdf(path: Path) -> Book:
    try:
        document = pdfium.PdfDocument(str(path))
    except pdfium.PdfiumError as error:
        if "password" in str(error).lower():
            raise BookSkipped("the PDF is protected by a password") from error
        # PDFium words it as "Failed to load document (PDFium: Data format error)."
        match = re.search(r"PDFium: ([^)]*)\)", str(error))
        raise BookSkipped(f"not a valid PDF ({match.group(1) if match else error})") from error

    try:
        units = []
        page_count = len(document)
        for index in range(page_count):
            page = document[index]
            text_page = page.get_textpage()
            try:
                text = page_text(text_page.get_text_range())
            finally:
                text_page.close()
                page.close()
            if text:
                units.append(Unit("page", str(index + 1), text))
        metadata = document.get_metadata_dict()
    finally:
        document.close()

    if page_count == 0:
        raise BookSkipped("the PDF has no pages")
    if len(units) / page_count < MIN_SHARE_OF_PAGES_WITH_TEXT:
        raise BookSkipped(
            "no text layer: the pages are pictures, so it looks like a scan "
            "(reading scans needs OCR, which is not part of V1)"
        )

    units, removed_lines = remove_running_headers(units)

    title = " ".join(clean_text(metadata.get("Title", "")).split())
    author = " ".join(clean_text(metadata.get("Author", "")).split())
    return Book(
        path, "pdf", title or path.stem, author or None, tuple(units), removed_lines,
        title_from="metadata" if title else "file name",
        author_from="metadata" if author else "none",
    )
