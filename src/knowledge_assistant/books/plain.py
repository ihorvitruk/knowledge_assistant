"""Plain text files."""

from pathlib import Path

from knowledge_assistant.books.model import Book, BookSkipped, Unit, clean_text


def read_text_file(path: Path) -> Book:
    data = path.read_bytes()

    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16")
    else:
        if b"\x00" in data:
            raise BookSkipped("looks like a binary file, not text")
        # UTF-8 first (a byte order mark is removed); old Windows files use Windows-1252.
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                text = data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise BookSkipped("cannot decode the text: the encoding is not UTF-8 or Windows-1252")

    text = clean_text(text)
    if not text:
        raise BookSkipped("no text found in the file")
    return Book(path, "txt", path.stem, None, (Unit("file", "", text),))
