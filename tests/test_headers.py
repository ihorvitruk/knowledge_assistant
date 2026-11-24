from knowledge_assistant.books.cleanup import remove_running_headers
from knowledge_assistant.books.model import Unit

# Body lines must differ in more than their digits: a line that is the same once
# digits are ignored looks like a running header, as it should.
NAMES = [
    "amber", "basil", "cedar", "dune", "ember", "fjord", "grove", "heath", "iris", "jade",
    "kelp", "lotus", "moss", "nettle", "onyx", "pearl", "quartz", "reed", "sage", "thorn",
]  # fmt: skip


def body(n: int) -> list[str]:
    return [f"The {NAMES[n - 1]} grows near water.", f"Only the {NAMES[n - 1]} has this line."]


def page(number: int, *lines: str) -> Unit:
    return Unit("page", str(number), "\n".join(lines))


def book_with_header(pages: int = 8, header: str = "The Book {n}", footer: str = "") -> list[Unit]:
    units = []
    for n in range(1, pages + 1):
        lines = ([header.format(n=n)] if header else []) + body(n)
        if footer:
            lines.append(footer.format(n=n))
        units.append(page(n, *lines))
    return units


def test_a_running_header_is_removed_even_when_its_page_number_changes():
    units, removed = remove_running_headers(book_with_header(header="The Book {n}"))

    assert removed == 8
    assert all("The Book" not in unit.text for unit in units)
    assert "The cedar grows near water." in units[2].text


def test_a_running_footer_is_removed():
    units, removed = remove_running_headers(
        book_with_header(header="", footer="Access for free at example.org")
    )

    assert removed == 8
    assert all("Access for free" not in unit.text for unit in units)


def test_a_bare_page_number_is_removed():
    units, removed = remove_running_headers(book_with_header(header="", footer="{n}"))

    assert removed == 8
    assert units[4].text == "The ember grows near water.\nOnly the ember has this line."


def test_headers_that_alternate_between_left_and_right_pages_are_removed():
    pages = []
    for n in range(1, 13):
        header = "Book title {n}" if n % 2 else "Chapter name {n}"
        pages.append(page(n, header.format(n=n), *body(n)))

    units, removed = remove_running_headers(pages)

    assert removed == 12
    assert all("Book title" not in u.text and "Chapter name" not in u.text for u in units)


def test_a_header_that_changes_with_the_chapter_is_removed():
    # Chapter 1 pages carry one header and chapter 2 pages another: neither repeats
    # across the whole book, but each repeats among its neighbours.
    pages = []
    for n in range(1, 21):
        header = "Chapter one: water" if n <= 10 else "Chapter two: fire"
        pages.append(page(n, header, *body(n)))

    units, removed = remove_running_headers(pages)

    assert removed == 20
    assert all(u.text.startswith("The ") for u in units)


def test_a_line_that_repeats_only_twice_is_kept():
    pages = book_with_header(header="")
    pages[2] = page(3, "See also", *body(3))
    pages[4] = page(5, "See also", *body(5))

    units, removed = remove_running_headers(pages)

    assert removed == 0
    assert units[2].text.startswith("See also")


def test_only_the_edges_of_a_page_are_checked():
    # "Note" repeats on every page but in the middle, so it is body text.
    pages = [
        page(n, f"Top {NAMES[n - 1]}", f"A {NAMES[n - 1]}", "Note", f"B {NAMES[n - 1]}",
             f"C {NAMES[n - 1]}", f"Bottom {NAMES[n - 1]}")
        for n in range(1, 9)
    ]  # fmt: skip

    units, removed = remove_running_headers(pages)

    assert removed == 0
    assert all("Note" in u.text for u in units)


def test_a_long_line_is_never_taken_for_a_header():
    long_line = "A long sentence that keeps repeating on every page. " * 4
    pages = [page(n, long_line, *body(n)) for n in range(1, 9)]

    _, removed = remove_running_headers(pages)

    assert removed == 0


def test_a_page_that_says_it_is_intentionally_blank_is_dropped():
    pages = book_with_header(header="")
    pages[3] = page(4, "This page intentionally left blank.")

    units, removed = remove_running_headers(pages)

    assert removed == 1
    assert [u.label for u in units] == ["1", "2", "3", "5", "6", "7", "8"]


def test_units_that_are_not_pages_are_left_alone():
    sections = [Unit("section", "One", "Header\nbody"), Unit("section", "Two", "Header\nbody")] * 3

    units, removed = remove_running_headers(sections)

    assert units == sections and removed == 0


def test_a_very_short_book_is_left_alone():
    pages = [page(1, "Header", "body one"), page(2, "Header", "body two")]

    units, removed = remove_running_headers(pages)

    assert units == pages and removed == 0
