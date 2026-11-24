from pathlib import Path

import pytest

from knowledge_assistant.books import BookSkipped, read_book


def write(name: str, data: bytes) -> Path:
    file = Path(name)
    file.write_bytes(data)
    return file


def test_a_text_file_is_one_unit():
    book = read_book(write("notes.txt", b"First line.\nSecond line.\n"))

    assert book.format == "txt"
    assert book.title == "notes"
    assert book.author is None
    assert [(unit.kind, unit.label) for unit in book.units] == [("file", "")]
    assert book.units[0].text == "First line.\nSecond line."


def test_a_byte_order_mark_is_removed():
    book = read_book(write("notes.txt", "﻿Hello".encode("utf-8")))

    assert book.units[0].text == "Hello"


def test_windows_line_breaks_become_plain_ones():
    book = read_book(write("notes.txt", b"one\r\ntwo\r\n"))

    assert book.units[0].text == "one\ntwo"


def test_an_old_windows_encoding_is_read_when_utf8_fails():
    book = read_book(write("notes.txt", b"caf\xe9"))

    assert book.units[0].text == "café"


def test_a_file_that_cannot_be_decoded_is_skipped():
    with pytest.raises(BookSkipped, match="encoding"):
        read_book(write("notes.txt", b"abc\x81\x8d"))


def test_a_binary_file_is_skipped():
    with pytest.raises(BookSkipped, match="binary"):
        read_book(write("notes.txt", b"abc\x00def"))


def test_an_empty_file_is_skipped():
    with pytest.raises(BookSkipped, match="no text"):
        read_book(write("notes.txt", b"  \n\n "))
