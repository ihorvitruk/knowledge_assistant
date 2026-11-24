import dataclasses
import json
from pathlib import Path

import pytest

from knowledge_assistant.books import Book, Unit
from knowledge_assistant.books.auto import AutoEntry, AutoStore
from knowledge_assistant.books.catalog import Catalog, load_catalog
from knowledge_assistant.books.titles import (
    fill,
    front_matter,
    is_printed,
    is_weak_title,
    normalise,
    pending,
    suggest,
)

ROOT = Path("books")
FRONT = (
    "ATP 3-50.21 SURVIVAL\n\nHeadquarters, Department of the Army\n\n"
    "PAUL PETER URONE, STATE UNIVERSITY\nROGER HINRICHS, COLLEGE AT OSWEGO"
)


def make_book(
    name: str = "a.pdf", text: str = FRONT, title: str | None = None, author: str | None = None, **provenance
) -> Book:
    path = ROOT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * 10)
    return Book(
        path, "pdf", title or path.stem, author, (Unit("page", "1", text),),
        title_from=provenance.get("title_from", "metadata" if title else "file name"),
        author_from=provenance.get("author_from", "metadata" if author else "none"),
    )


def answer(title=None, author=None):
    return lambda system, user: {"title": title, "author": author}


# --- titles that cannot be used --------------------------------------------------------


@pytest.mark.parametrize(
    "title",
    ["", "  ", "Chapter 1", "chapter 12", "Untitled", "Microsoft Word - report.doc", "report.pdf",
     "mcga-shs_capt_guide_chap7", "12345", "ab"],
)  # fmt: skip
def test_titles_that_say_nothing_are_weak(title):
    assert is_weak_title(title, Path("mcga-shs_capt_guide_chap7.pdf"))


@pytest.mark.parametrize("title", ["College Physics 2e", "Survival", "Anatomy and Physiology 2e", "ATP 3-50.21 Survival"])
def test_real_titles_are_not_weak(title):
    assert not is_weak_title(title, Path("some-file.pdf"))


# --- is the claim printed in the book? ---------------------------------------------------


def test_text_is_compared_without_case_quotes_punctuation_or_a_leading_article():
    assert normalise("The Ship Captain’s Medical-Guide, 22nd edition!") == "ship captains medical guide 22nd edition"
    assert normalise("  SAS   Survival\nHandbook ") == "sas survival handbook"


def test_a_claim_that_is_printed_in_the_text_is_accepted():
    assert is_printed("ATP 3-50.21 Survival", FRONT)
    assert is_printed("headquarters, department of the army", FRONT)


def test_a_claim_that_is_not_in_the_text_is_refused():
    assert not is_printed("Field Manual of Everything", FRONT)


def test_a_claim_may_be_a_part_of_a_printed_line_but_not_a_rewrite_of_it():
    assert is_printed("Survival", FRONT)
    assert not is_printed("Survival Manual 3-50.21", FRONT)


def test_a_list_of_names_is_accepted_when_each_name_is_printed():
    assert is_printed("Paul Peter Urone, Roger Hinrichs", FRONT, names=True)
    assert is_printed("Paul Peter Urone and Roger Hinrichs", FRONT, names=True)


def test_a_list_of_names_is_refused_when_one_name_is_not_printed():
    assert not is_printed("Paul Peter Urone, Someone Else", FRONT, names=True)


def test_nothing_is_never_printed():
    assert not is_printed(None, FRONT)
    assert not is_printed("", FRONT)


# --- asking the model ----------------------------------------------------------------------


def test_the_front_pages_are_the_first_three_units_cut_to_a_length():
    book = Book(ROOT / "a.pdf", "pdf", "t", None, tuple(Unit("page", str(n), f"page{n} " * 400) for n in range(1, 6)))

    text = front_matter(book, max_characters=500)

    assert len(text) <= 500 and text.startswith("page1")
    assert "page4" not in front_matter(book, max_characters=100_000)


def test_what_the_model_reports_and_the_book_prints_is_kept():
    book = make_book()

    result = suggest(book, "a.pdf", answer("ATP 3-50.21 Survival", "Headquarters, Department of the Army"), "m")

    assert (result.title, result.author) == ("ATP 3-50.21 Survival", "Headquarters, Department of the Army")
    assert result.rejected == ()


def test_what_the_model_makes_up_is_refused_and_named():
    book = make_book()

    result = suggest(book, "a.pdf", answer("The Great Survival Book", "Headquarters, Department of the Army"), "m")

    assert result.title is None
    assert result.author == "Headquarters, Department of the Army"
    assert result.rejected == ("title: The Great Survival Book",)


def test_nothing_found_is_a_result_too():
    result = suggest(make_book(), "a.pdf", answer(None, None), "m")

    assert (result.title, result.author) == (None, None)


def test_the_file_name_and_the_folder_count_as_evidence():
    book = make_book("ship-captains-medical-guide-22nd-edition/chap3.pdf", text="General nursing. Introduction.")

    result = suggest(book, "ship-captains-medical-guide-22nd-edition/chap3.pdf", answer("The Ship Captain's Medical Guide, 22nd edition", None), "m")

    assert result.title == "The Ship Captain's Medical Guide, 22nd edition"


def test_an_answer_that_is_not_text_is_ignored():
    result = suggest(make_book(), "a.pdf", lambda system, user: {"title": 42, "author": ["x"]}, "m")

    assert (result.title, result.author) == (None, None)


def test_the_question_names_the_folder_and_the_file_and_shows_the_pages():
    seen = {}

    def chat(system, user):
        seen.update(system=system, user=user)
        return {"title": None, "author": None}

    suggest(make_book("sub/a.pdf"), "sub/a.pdf", chat, "m")

    assert "Folder: sub\nFile name: a.pdf" in seen["user"] and "ATP 3-50.21 SURVIVAL" in seen["user"]
    assert "exactly as" in seen["system"] and "null" in seen["system"] and "folder" in seen["system"]


def test_a_book_that_is_not_in_a_folder_has_no_folder_line():
    seen = {}

    def chat(system, user):
        seen["user"] = user
        return {"title": None, "author": None}

    suggest(make_book("a.pdf"), "a.pdf", chat, "m")

    assert seen["user"].startswith("File name: a.pdf")


def test_a_folder_name_written_as_a_file_name_is_not_a_title():
    book = make_book("ship-captains-medical-guide-22nd-edition/chap3.pdf", text="General nursing.")

    result = suggest(book, "ship-captains-medical-guide-22nd-edition/chap3.pdf", answer("ship-captains-medical-guide-22nd-edition", None), "m")

    assert result.title is None
    assert result.rejected == ("title: ship-captains-medical-guide-22nd-edition (it is a file name, not a title)",)


def test_a_title_with_a_hyphen_is_not_mistaken_for_a_file_name():
    book = make_book(text="COVID-19 Field Guide")

    assert suggest(book, "a.pdf", answer("COVID-19 Field Guide", None), "m").title == "COVID-19 Field Guide"


# --- the store -------------------------------------------------------------------------------


def entry(book: Book, title="T", author="A") -> AutoEntry:
    stat = book.path.stat()
    return AutoEntry(stat.st_size, stat.st_mtime_ns, title, author, "m", "2026-11-24")


def test_the_store_keeps_what_it_is_given_across_a_save_and_a_load(tmp_path):
    book = make_book()
    store = AutoStore(tmp_path / "auto.json")
    store.put("a.pdf", entry(book, "Real", "Someone"))
    store.save()

    loaded = AutoStore.load(tmp_path / "auto.json")

    assert loaded.get("a.pdf") == entry(book, "Real", "Someone")


def test_an_entry_is_stale_when_the_file_has_changed():
    book = make_book()
    store = AutoStore(None)
    store.put("a.pdf", entry(book))
    assert store.is_fresh("a.pdf", book.path)

    book.path.write_bytes(b"a different, longer file")

    assert not store.is_fresh("a.pdf", book.path)


def test_a_store_that_cannot_be_read_is_empty_and_will_be_rebuilt(tmp_path):
    (tmp_path / "auto.json").write_text("{not json")

    assert AutoStore.load(tmp_path / "auto.json").get("a.pdf") is None


def test_the_store_file_is_plain_json_that_a_person_can_read(tmp_path):
    book = make_book()
    store = AutoStore(tmp_path / "auto.json")
    store.put("a.pdf", entry(book, "Real", None))
    store.save()

    data = json.loads((tmp_path / "auto.json").read_text())

    assert data["books"]["a.pdf"]["title"] == "Real" and data["books"]["a.pdf"]["author"] is None


# --- the layers ---------------------------------------------------------------------------------


def catalog_with(book: Book, human: str = "", title="Auto Title", author="Auto Author") -> Catalog:
    base = Catalog()
    if human:
        Path("catalog.toml").write_text(human)
        base = load_catalog(Path("catalog.toml"))
    store = AutoStore(None)
    store.put("a.pdf", entry(book, title, author))
    return dataclasses.replace(base, auto=store)


def test_a_title_that_is_only_the_file_name_is_replaced_by_the_automatic_one():
    book = make_book()

    result = catalog_with(book).apply(book, ROOT)

    assert (result.title, result.title_from) == ("Auto Title", "auto")
    assert (result.author, result.author_from) == ("Auto Author", "auto")


def test_a_good_title_from_the_file_is_kept():
    book = make_book(title="College Physics 2e")

    result = catalog_with(book).apply(book, ROOT)

    assert (result.title, result.title_from) == ("College Physics 2e", "metadata")
    assert (result.author, result.author_from) == ("Auto Author", "auto")  # it had no author


def test_a_weak_title_and_the_author_that_came_with_it_are_both_replaced():
    book = make_book(title="Chapter 1", author="Hawkins, Katrina L Ms CTR USARMY TRADOC")

    result = catalog_with(book).apply(book, ROOT)

    assert (result.title, result.author) == ("Auto Title", "Auto Author")


def test_a_title_the_model_did_not_find_leaves_the_weak_one_and_the_author_from_the_file():
    book = make_book(title="Chapter 1", author="From the file")

    result = catalog_with(book, title=None, author=None).apply(book, ROOT)

    assert (result.title, result.author) == ("Chapter 1", "From the file")


def test_the_catalog_you_write_beats_the_automatic_one():
    book = make_book()

    result = catalog_with(book, human='["a.pdf"]\ntitle = "Mine"\nauthor = "Me"\n').apply(book, ROOT)

    assert (result.title, result.title_from) == ("Mine", "catalog")
    assert (result.author, result.author_from) == ("Me", "catalog")


def test_the_automatic_author_fills_in_beside_a_title_you_wrote():
    book = make_book()

    result = catalog_with(book, human='["a.pdf"]\ntitle = "Mine"\n').apply(book, ROOT)

    assert (result.title, result.title_from) == ("Mine", "catalog")
    assert (result.author, result.author_from) == ("Auto Author", "auto")


def test_a_stale_automatic_entry_is_ignored():
    book = make_book()
    catalog = catalog_with(book)
    book.path.write_bytes(b"the file was replaced by another one")

    assert catalog.apply(book, ROOT) == book


# --- filling ------------------------------------------------------------------------------------------


def test_only_books_that_lack_a_title_or_an_author_are_asked_about():
    needs_title = make_book("a.pdf", author="Someone")
    needs_author = make_book("b.pdf", title="A Real Title")
    complete = make_book("c.pdf", title="A Real Title", author="Someone")
    from_catalog = make_book("d.pdf", title_from="catalog", author_from="catalog")

    asked = pending([needs_title, needs_author, complete, from_catalog], ROOT, Catalog(None, (), AutoStore(None)))

    assert [b.path.name for b in asked] == ["a.pdf", "b.pdf"]


def test_filling_asks_once_and_remembers_the_answer(tmp_path):
    book = make_book()
    store = AutoStore(tmp_path / "auto.json")
    catalog = Catalog(None, (), store)
    questions = []

    def chat(system, user):
        questions.append(user)
        return {"title": "ATP 3-50.21 Survival", "author": None}

    first = fill([book], ROOT, catalog, chat, "m", today="2026-11-24")
    second = fill([catalog.apply(book, ROOT)], ROOT, catalog, chat, "m", today="2026-11-24")

    assert len(questions) == 1 and second == []
    assert first[0].title == "ATP 3-50.21 Survival"
    assert AutoStore.load(tmp_path / "auto.json").get("a.pdf").title == "ATP 3-50.21 Survival"


def test_a_book_where_nothing_was_found_is_not_asked_again():
    book = make_book(text="plain chapter text with no title page")
    catalog = Catalog(None, (), AutoStore(None))
    questions = []

    def chat(system, user):
        questions.append(1)
        return {"title": None, "author": None}

    fill([book], ROOT, catalog, chat, "m", today="x")
    fill([catalog.apply(book, ROOT)], ROOT, catalog, chat, "m", today="x")

    assert len(questions) == 1


def test_a_changed_file_is_asked_about_again():
    book = make_book()
    catalog = Catalog(None, (), AutoStore(None))
    questions = []

    def chat(system, user):
        questions.append(1)
        return {"title": None, "author": None}

    fill([book], ROOT, catalog, chat, "m", today="x")
    book.path.write_bytes(b"the file was replaced by another one")
    fill([catalog.apply(book, ROOT)], ROOT, catalog, chat, "m", today="x")

    assert len(questions) == 2


def test_the_progress_is_saved_when_a_later_question_fails(tmp_path):
    first, second = make_book("a.pdf"), make_book("b.pdf")
    store = AutoStore(tmp_path / "auto.json")
    calls = []

    def chat(system, user):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("the model went away")
        return {"title": "ATP 3-50.21 Survival", "author": None}

    with pytest.raises(RuntimeError):
        fill([first, second], ROOT, Catalog(None, (), store), chat, "m", today="x")

    assert AutoStore.load(tmp_path / "auto.json").get("a.pdf") is not None
    assert AutoStore.load(tmp_path / "auto.json").get("b.pdf") is None


def test_each_result_is_reported_as_it_comes():
    seen = []

    fill([make_book("a.pdf"), make_book("b.pdf")], ROOT, Catalog(None, (), AutoStore(None)),
         answer(None, None), "m", today="x", on_result=lambda number, total, result: seen.append((number, total, result.name)))

    assert seen == [(1, 2, "a.pdf"), (2, 2, "b.pdf")]
