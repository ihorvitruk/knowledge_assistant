# Lesson 3: Reading the books

Plan step 3. Stories: 1.1 (index the books: the reading part), 1.3 (keep what a citation needs), 1.5
(see what is in the library). ADR 0004 (passages and the 400-token size).

By the end of this lesson `uv run knowledge_assistant books --dry-run` reads every book in
`library/books/`, reports each one with its size, and lists the files it could not use together with the
reason. Nothing is indexed yet: this step only turns files into clean text with addresses.

All numbers were measured on this laptop on 2026-11-24 with the 21 PDF books in the library.

## Theory in short

What is done here and what for. The details follow in the next part.

**The problem.** Every later step wants plain text and, for each piece, where it came from. Books arrive as four kinds of
file made for different purposes. If the text that comes out is wrong (glued words, headers on every page, missing pages),
search finds the wrong passages and the answer model quotes them, and nothing later can repair it. So reading is a step of its
own, and the way to trust it is to look at what it produced (`books --dry-run`).

**What is inside each format.** **TXT**: bytes plus an encoding (UTF-8, then Windows-1252). **PDF**: a page description,
not a document; there are only pages, and a *scan* has no text layer at all (skipped; OCR is not in V1). **EPUB**: a zip of
XHTML; read the *spine* (reading order), not the manifest (every file). **DOCX**: a zip of XML; one paragraph per `<w:p>`,
headings by style.

**Units.** The reader returns not one string per book but **units** with an address: a page (PDF), a section under a heading
(EPUB, DOCX), the whole file (TXT). This is kept now because it is cheap here and impossible to recover once the book is one
string. Citations need it (story 1.3).

**Skip with a reason, never stop.** Each file gives a `Book` or a `SkippedFile` with a plain reason (a scan, a protected or
broken file, DRM, an unsupported format). One catch-all sits at the loop over the folder; everywhere else errors are specific.

**Choices.** `pypdfium2` for PDF (ten times faster than `pypdf` with the same text, and a licence that allows selling; PyMuPDF
is AGPL). The standard library is enough for EPUB and DOCX. Tests combine small built files for the odd cases with real files
made by pandoc.

**Measured:** 21 books, 6,396 pages, 15.4 million characters, 8.5 s, about 9,650 passages of 400 tokens.

**Mistakes to avoid:** joining the text before keeping the addresses; reading the EPUB manifest; hiding a bad file or failing
the whole run for it; choosing a library without checking its licence; trusting the text without looking at it.

## Theory in detail

### Why reading is a step of its own

Every later step wants the same thing: plain text, and for each piece of text, where it came from. But
books arrive as four different kinds of file, made by different programs for different purposes. If the
text that comes out of them is wrong (words glued together, headers repeated on every page, pages
missing), search will find the wrong passages and the answer model will quote them. Nothing later can
repair that. It is the rule "garbage in, garbage out", and the only way to know the reading is good is to
look at what it produced, which is what `books --dry-run` is for.

### What is inside each format

**TXT** is bytes plus an encoding. Most text today is UTF-8, sometimes with a byte order mark at the
start; older Windows files use Windows-1252, where `caf\xe9` means "café". Read a Windows-1252 file as
UTF-8 and you get garbage characters (mojibake) or an error. We try UTF-8 first, then Windows-1252, and
skip a file that is neither, or that contains zero bytes (a binary file).

**PDF** is a page description, not a document. It says "draw these glyphs at these positions on page 12".
There are no paragraphs and no chapters, only pages, so the page number is the natural address. Two
consequences:

- A PDF may be a **scan**: each page is one picture and there is no text at all. Reading it needs OCR
  (recognising letters in an image), which is not part of V1. A scan that someone already ran through OCR
  carries a hidden text layer and reads fine. So the question is "does the page have a text layer", and
  we skip a book when fewer than 10% of its pages have any text.
- The text comes out in the order the program drew it, with the line breaks of the page. The first page
  of the ATP survival manual shows the cost: its running header reads `\x14\x1b6HSWHPEHU\x15\x13\x14\x1b`.
  That is "September 2018" in a font whose character codes are all shifted by 29 (`S` is code 83, `6` is
  code 54), so the PDF has no real text for it. We remove the control characters, but not the shifted
  letters. This is what real PDFs are like.

**EPUB** is a zip archive of XHTML files. Opening it is a chain: `META-INF/container.xml` names the
package file; the package file has a **manifest** (every file in the book) and a **spine** (the reading
order). Here is the real package file that pandoc made for the test book, trimmed:

```xml
<manifest>
  <item id="nav"         href="nav.xhtml"            media-type="application/xhtml+xml" properties="nav" />
  <item id="title_page"  href="text/title_page.xhtml" media-type="application/xhtml+xml" />
  <item id="ch001_xhtml" href="text/ch001.xhtml"     media-type="application/xhtml+xml" />
  <item id="ch002_xhtml" href="text/ch002.xhtml"     media-type="application/xhtml+xml" />
</manifest>
<spine toc="ncx">
  <itemref idref="title_page" />
  <itemref idref="ch001_xhtml" />
  <itemref idref="ch002_xhtml" />
</spine>
```

The navigation page `nav.xhtml` is in the manifest but not in the spine. If we read every file in the
manifest we would read the table of contents as if it were the book, so we read the spine only.

Metadata (title, author) is in the same package file, as Dublin Core elements (`dc:title`,
`dc:creator`). An EPUB with **DRM** is encrypted, and its text cannot be read; we recognise it by an
`encryption.xml` that uses a method other than the font obfuscation that many unprotected books use.

**DOCX** is also a zip archive, of XML files (Office Open XML). The text is in `word/document.xml`: one
`<w:p>` for each paragraph, with the text in `<w:t>` elements inside it. A heading is a paragraph whose
style is `Heading1`, `Heading2` and so on. This is what pandoc made for the test book:

```
Title     | Sample Survival Book
Heading1  | First chapter
FirstParagraph | The first chapter opens with a short paragraph about knots...
Heading2  | A section inside the first chapter
Compact   | Tie the rabbit hole.
Heading1  | Second chapter
```

Paragraphs inside tables are `<w:p>` too, so walking all of them in order picks up tables. A document in
another language may name its heading styles differently; a heading also carries an outline level, which
we use as a second way to recognise it. A DOCX protected by a password is not a zip archive at all (it is
an encrypted container), so for that case the message says the file is "not a valid DOCX" and may be
protected. The old `.doc` format is binary and is not supported; Word can save it as DOCX.

### Units: the address of a piece of text

A citation must say where the text came from (story 1.3). So the reader does not return one big string
per book. It returns **units**, each with a kind and a label:

| Format | Unit | Label |
| --- | --- | --- |
| PDF | one page | the page number: `228` |
| EPUB, DOCX | the text under a heading | the trail of headings: `First chapter > A section inside the first chapter` |
| TXT | the whole file | empty |

We keep this now, at the reading stage, because it is cheap here and impossible to recover later: once
the text of a book is one string, the page boundaries are gone.

For EPUB and DOCX the code first turns the file into a stream of **blocks** (a heading with its level, or
a paragraph), then cuts the stream at headings of level 1 and 2 with one function, so both formats follow
the same rules. Deeper headings stay inside the text. A heading with no text of its own does not make an
empty unit; it still shows in the trail of the section below it. Text before the first heading gets an
empty label.

### Skip with a reason, never stop (story 1.1)

A library of hundreds of files will contain a bad one. The reader never stops the run for it: each file
gives either a `Book` or a `SkippedFile` with a reason in plain words. The reasons we produce:

- a scan, with no text layer
- a PDF protected by a password
- a file that is not a valid PDF, EPUB or DOCX (broken, or the wrong extension)
- an EPUB protected by DRM
- a file with no text at all
- a text file in an unknown encoding, or a binary file
- an unsupported format (an image, a `.doc`)

Hidden files and folders (`.gitkeep`, `.DS_Store`) are ignored without a word; they are not books. The
one place that catches every kind of error is the loop over the folder, so that a bug in a reader on one
odd file becomes a line in the report, not a lost run. Everywhere else, errors are specific.

### Choosing the libraries

For PDF we compared `pypdfium2` (Google's PDFium) and `pypdf` on two real books:

| Library | Speed | Text |
| --- | --- | --- |
| pypdfium2 | about 800 to 900 pages/s | the same |
| pypdf | about 60 to 85 pages/s | the same |

PDFium is ten times faster with equal text, and its license (BSD-3-Clause and Apache-2.0) allows what the
course may need. PyMuPDF, another common choice, is licensed under the AGPL, which would force us to share the
source of anything we build on it or to buy a commercial license; we did not measure it. License matters here because the course may
be sold. `pypdf` stays as a test-only dependency, used to make a password-protected PDF for a test.

For EPUB and DOCX the standard library is enough: `zipfile` to open the archive, `xml.etree` to read the
XML, `html.parser` for the XHTML. About 100 lines each, and every step is visible, which is the point of
this project.

One honest caveat: Python's `xml.etree` is not hardened against maliciously built XML (such as an entity
expansion bomb), and a zip file can hold a huge file that expands in memory. The books here are your own
files on your own laptop, so we accept it. A service that read uploads from strangers would use
`defusedxml` and size limits.

### Testing readers

Two kinds of test files work together. Small files built in the tests make the odd cases exact: a scan, a
password-protected PDF, an EPUB with DRM, a text file in an old encoding. Two real files made by pandoc
(`tests/fixtures/sample.epub`, `sample.docx`) check the readers against the structure that real tools
produce, which a hand-built file can get wrong. Neither needs pandoc to run the tests.

## What the code does

- `books/model.py`: `Book`, `Unit`, `SkippedFile`, the `clean_text` function, and `units_from_blocks`.
- `books/pdf.py`, `epub.py`, `docx.py`, `plain.py`: one reader for each format. `htmlblocks.py` turns
  XHTML into blocks.
- `books/__init__.py`: `read_book` for one file, `read_library` for a folder.
- `books/report.py` and the `books` command in `cli.py`: the printed report. Without `--dry-run` the
  command asks for it and points to `knowledge_assistant index` (step 6).
- 60 new tests.

## Measured on this laptop

| | |
| --- | --- |
| Books read | 21 PDFs, 0 skipped |
| Pages | 6,396 (a few empty pages are left out) |
| Characters | 15,446,440 after cleaning (15.9 million before: trailing spaces, extra blank lines, control characters) |
| Time | 8.5 s for the whole library |
| Estimate | about 3.9 million tokens, about 9,650 passages of 400 tokens |

The estimate agrees with the count made earlier with `pdftotext` (about 9,740 passages), and with the
"about 10,000 passages" in the memory budget.

## What the output does not fix

The readers give the text of each page, and no more. These real problems are visible in the books and are
not solved yet; each will show up in the search evals if it hurts:

- Running headers and footers repeat on every page (`Chapter 2`, `2-8 ATP 3-50.21`).
- Words are split by a hyphen at the end of a line.
- Two-column pages, tables and formulas come out in reading order that is only roughly right.
- The title in a PDF's metadata is often wrong or empty: the ATP manual says `Chapter 1`, and the 15
  chapter files of the Ship Captain's Medical Guide have no title, so their file names are used. Titles
  matter in citations, so a way to correct a title will be needed.

## Check

Read the whole library:

```bash
uv run knowledge_assistant books --dry-run
```

Prints one `ok` line for each of the 21 books with its format, units (pages) and characters, then the
totals. The columns are the status, the format, the units (a page for a PDF), the characters, and the file.

Check one number by an independent tool. The page count of the ATP manual should match its units:

```bash
pdfinfo library/books/atp-3-50-21-survival-2018.pdf | grep Pages
```

It says 228 pages, the same as the `units` column.

See the other formats and the skipped files. This builds a small demo folder with an EPUB, a DOCX, a text
file, a broken PDF and an image, and removes it afterwards:

```bash
DEMO=$(mktemp -d)
cp tests/fixtures/sample.epub tests/fixtures/sample.docx "$DEMO"
echo "Boil water for one minute." > "$DEMO/notes.txt"
echo "not a pdf" > "$DEMO/broken.pdf"
touch "$DEMO/photo.jpg"
KA_LIBRARY__BOOKS_DIR="$DEMO" uv run knowledge_assistant books --dry-run
rm -r "$DEMO"
```

The EPUB and the DOCX were made from the same text, and both give 4 units and 311 characters. The broken
PDF and the image are listed as `SKIP` with a `why:` line, and the run goes on. The command exits with 0
because skipped files are information, not a failure.

Last, run the tests:

```bash
uv run pytest -q
```

## Interview angle

**Why does a PDF have no paragraphs, and how do you tell that a PDF is a scan?**

A PDF describes how to draw glyphs at positions on a page; it does not store the structure of the
document, so the only reliable unit is the page. A scan is a PDF whose pages are images: asking each page
for its text returns nothing. We count the pages that have any text and treat the book as a scan when
fewer than 10% do. Reading it then needs OCR, which turns the image into text.

**In an EPUB, what is the difference between the manifest and the spine?**

The manifest lists every file in the book: chapters, styles, images, the navigation page. The spine is
the ordered list of the files that make up the reading order. To read the book you follow the spine; the
manifest is only the catalogue of what exists. Reading the manifest would pull in the table of contents
and other pages that are not the book's text.

**Why keep page numbers and heading trails when reading, and not add them later?**

Once the text of a book has been joined into one string, the boundaries are gone and cannot be recovered.
Citations need an address, so the reader returns units that carry it. Keeping it costs almost nothing at
this stage.

**How should a batch job treat one bad file among many?**

It should not fail the whole run, and it should not hide the problem either. Each item gets a result: a
success, or a skip with a specific reason. The report lists both, so a person can fix the file, and the
exit status says whether the run itself worked. A single catch-all is placed at the loop boundary only.

**Why check a library's license in a project that may be sold?**

A copyleft license such as the AGPL requires that software built on the library is published under the same
terms, including when it is offered as a service. For a product or a course that may be sold, that can be
unacceptable, so the license is a requirement like speed or quality, and is checked before the choice.

**What goes wrong when you read a text file with the wrong encoding?**

The same bytes mean different characters in different encodings, so you get garbled text (mojibake) such
as `cafÃ©` for `café`, or a decoding error. UTF-8 is the common default, so try it first; fall back to
the legacy Windows-1252 that older files use; and report a file that is neither.

**How do you know that the text extraction is good enough?**

Look at what it produces, then measure its effect. Printing the size and a sample of each book finds the
obvious failures (empty pages, scans). The real test is downstream: whether search finds the passages a
careful reader finds by hand. That is what the retrieval evals measure, so a reading problem shows up as a
lower hit rate on the questions that depend on those pages.
