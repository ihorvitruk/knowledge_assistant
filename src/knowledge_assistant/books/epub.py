"""EPUB files: a zip archive of XHTML files, read in the order the book says.

An EPUB points to its package file from META-INF/container.xml. The package
file lists every file (the manifest) and the reading order (the spine). Only
the spine is read: the manifest also holds the navigation page, styles and
images.
"""

import posixpath
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from knowledge_assistant.books.htmlblocks import parse_html_blocks
from knowledge_assistant.books.model import Book, BookSkipped, clean_text, units_from_blocks

CONTAINER = "{urn:oasis:names:tc:opendocument:xmlns:container}"
OPF = "{http://www.idpf.org/2007/opf}"
DC = "{http://purl.org/dc/elements/1.1/}"
XMLENC = "{http://www.w3.org/2001/04/xmlenc#}"
# Fonts are often obfuscated with these methods; that is not DRM, the text stays readable.
FONT_OBFUSCATION = {"http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC"}
HTML_TYPES = {"application/xhtml+xml", "text/html"}


def _has_drm(archive: zipfile.ZipFile) -> bool:
    try:
        root = ET.fromstring(archive.read("META-INF/encryption.xml"))
    except (KeyError, ET.ParseError):
        return False
    return any(
        method.get("Algorithm") not in FONT_OBFUSCATION
        for method in root.iter(f"{XMLENC}EncryptionMethod")
    )


def _first_text(root: ET.Element, tag: str) -> str | None:
    element = root.find(f".//{tag}")
    if element is None or not element.text or not element.text.strip():
        return None
    return " ".join(element.text.split())


def read_epub(path: Path) -> Book:
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as error:
        raise BookSkipped("not a valid EPUB (it is not a zip archive)") from error

    with archive:
        try:
            container = ET.fromstring(archive.read("META-INF/container.xml"))
            rootfile = container.find(f".//{CONTAINER}rootfile").attrib["full-path"]
        except (KeyError, AttributeError, ET.ParseError) as error:
            raise BookSkipped("not a valid EPUB (no readable META-INF/container.xml)") from error

        if _has_drm(archive):
            raise BookSkipped("protected by DRM, so its text cannot be read")

        try:
            package = ET.fromstring(archive.read(rootfile))
        except (KeyError, ET.ParseError) as error:
            raise BookSkipped("not a valid EPUB (the package file cannot be read)") from error

        manifest = {
            item.get("id"): (item.get("href", ""), item.get("media-type", ""))
            for item in package.iter(f"{OPF}item")
        }
        folder = posixpath.dirname(rootfile)
        blocks = []
        for reference in package.iter(f"{OPF}itemref"):
            href, media_type = manifest.get(reference.get("idref"), ("", ""))
            if not href or media_type not in HTML_TYPES:
                continue
            name = posixpath.normpath(posixpath.join(folder, urllib.parse.unquote(href.split("#")[0])))
            try:
                data = archive.read(name)
            except KeyError:
                continue
            blocks.extend(parse_html_blocks(data.decode("utf-8-sig", errors="replace")))

        units = units_from_blocks(blocks)
        if not units:
            raise BookSkipped("no text found in the EPUB (it may contain only images)")

        title = _first_text(package, f"{DC}title")
        author = _first_text(package, f"{DC}creator")
        return Book(
            path, "epub", clean_text(title) if title else path.stem, author, tuple(units),
            title_from="metadata" if title else "file name",
            author_from="metadata" if author else "none",
        )
