"""Build small book files for tests, so the tests never depend on real books.

The happy paths are also tested with real files made by pandoc (see
tests/fixtures/README.md); these builders make the odd cases: a scanned PDF, a
protected PDF, an EPUB with DRM, a text file in an old encoding.
"""

import io
import zipfile
from pathlib import Path

import torch
from pypdf import PdfReader, PdfWriter
from tokenizers import Tokenizer, models, pre_tokenizers, processors
from transformers import XLMRobertaConfig, XLMRobertaForSequenceClassification, XLMRobertaModel

# --- PDF ---------------------------------------------------------------------


def _pdf_string(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(pages: list[str], title: str = "", author: str = "") -> bytes:
    """A valid PDF with one text line per line of each page's text.

    A page whose text is "" has no text at all, like a page of a scanned book.
    """
    page_count = len(pages)
    objects: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: (
            "<< /Type /Pages /Kids ["
            + " ".join(f"{4 + 2 * i} 0 R" for i in range(page_count))
            + f"] /Count {page_count} >>"
        ).encode(),
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    for index, text in enumerate(pages):
        page_id, content_id = 4 + 2 * index, 5 + 2 * index
        objects[page_id] = (
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R /Resources << /Font << /F1 3 0 R >> >> >>"
        ).encode()
        if text:
            lines = " T* ".join(f"({_pdf_string(line)}) Tj" for line in text.split("\n"))
            stream = f"BT /F1 12 Tf 72 720 Td 14 TL {lines} ET"
        else:
            stream = ""
        objects[content_id] = f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream".encode()

    info_id = None
    if title or author:
        info_id = 4 + 2 * page_count
        objects[info_id] = (
            f"<< /Title ({_pdf_string(title)}) /Author ({_pdf_string(author)}) >>".encode()
        )

    out = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += f"{number} 0 obj\n".encode() + objects[number] + b"\nendobj\n"
    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode() + b"0000000000 65535 f \n"
    for number in sorted(objects):
        out += f"{offsets[number]:010d} 00000 n \n".encode()
    info = f" /Info {info_id} 0 R" if info_id else ""
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R{info} >>\n".encode()
    out += f"startxref\n{xref_at}\n%%EOF\n".encode()
    return bytes(out)


def make_protected_pdf(pages: list[str], password: str = "secret") -> bytes:
    """A PDF that cannot be opened without a password."""
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(make_pdf(pages))))
    writer.encrypt(password, algorithm="RC4-128")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


# --- EPUB --------------------------------------------------------------------

CONTAINER_XML = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""


def xhtml(body: str, title: str = "t") -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><head>'
        f"<title>{title}</title><style>.x {{ color: red }}</style></head>"
        f"<body>{body}</body></html>"
    )


def make_epub(
    path: Path,
    chapters: list[str],
    *,
    title: str = "Test Book",
    author: str = "Test Author",
    nav_text: str = "NAV-ONLY-TEXT",
    encryption_xml: str | None = None,
    container_xml: str | None = CONTAINER_XML,
) -> Path:
    """An EPUB whose chapters are the given XHTML bodies, in this order.

    The navigation document is in the manifest but not in the spine, as in a
    real EPUB, so a reader that walks the manifest instead of the spine fails.
    """
    manifest = ['<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>']
    spine = []
    for number in range(len(chapters)):
        manifest.append(
            f'<item id="c{number}" href="ch{number}.xhtml" media-type="application/xhtml+xml"/>'
        )
        spine.append(f'<itemref idref="c{number}"/>')
    creator = f"<dc:creator>{author}</dc:creator>" if author else ""
    opf = (
        '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<dc:title>{title}</dc:title>{creator}</metadata>"
        f"<manifest>{''.join(manifest)}</manifest><spine>{''.join(spine)}</spine></package>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        if container_xml is not None:
            archive.writestr("META-INF/container.xml", container_xml)
        if encryption_xml is not None:
            archive.writestr("META-INF/encryption.xml", encryption_xml)
        archive.writestr("OEBPS/content.opf", opf)
        archive.writestr("OEBPS/nav.xhtml", xhtml(f"<nav><ol><li>{nav_text}</li></ol></nav>"))
        for number, body in enumerate(chapters):
            archive.writestr(f"OEBPS/ch{number}.xhtml", xhtml(body))
    return path


def encryption_xml(algorithm: str) -> str:
    return (
        '<?xml version="1.0"?><encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container"'
        ' xmlns:enc="http://www.w3.org/2001/04/xmlenc#">'
        f'<enc:EncryptedData><enc:EncryptionMethod Algorithm="{algorithm}"/>'
        '<enc:CipherData><enc:CipherReference URI="OEBPS/ch0.xhtml"/></enc:CipherData>'
        "</enc:EncryptedData></encryption>"
    )


FONT_OBFUSCATION = "http://www.idpf.org/2008/embedding"
ADOBE_DRM = "http://www.w3.org/2001/04/xmlenc#aes128-cbc"

# --- DOCX --------------------------------------------------------------------

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def make_docx(
    path: Path,
    paragraphs: list[tuple[str, str]],
    *,
    title: str = "",
    author: str = "",
) -> Path:
    """A DOCX with (style id, text) paragraphs; a style id of "" means no style."""
    body = []
    for style, text in paragraphs:
        style_xml = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
        body.append(f"<w:p>{style_xml}<w:r><w:t>{text}</w:t></w:r></w:p>")
    document = (
        f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{W_NS}">'
        f"<w:body>{''.join(body)}</w:body></w:document>"
    )
    core = (
        '<?xml version="1.0"?><cp:coreProperties '
        'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<dc:title>{title}</dc:title><dc:creator>{author}</dc:creator></cp:coreProperties>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", document)
        archive.writestr("docProps/core.xml", core)
    return path


# --- tokenizer ---------------------------------------------------------------


def make_tokenizer(path: Path) -> Path:
    """A tiny tokenizer file that counts words and punctuation marks, like bge-m3's file in miniature."""
    tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    path.parent.mkdir(parents=True, exist_ok=True)
    tokenizer.save(str(path))
    return path


# --- a tiny embedding model --------------------------------------------------

TINY_HIDDEN = 16
TINY_WORDS = (
    "water boil river fire shelter knot rope signal food cold warm tree stone wind snow "
    "bandage wound pressure bleeding tourniquet the a is to for and of in on it you can"
).split()


def make_tiny_embedding_model(folder: Path) -> Path:
    """A random bge-m3 in miniature: the same files and architecture, 2 small layers.

    It has a tokenizer that adds <s> and </s> like XLM-RoBERTa's, a random body, and
    a sparse head whose output stays positive, so that every word gets a weight.
    """
    folder.mkdir(parents=True, exist_ok=True)

    vocab = {"<s>": 0, "<pad>": 1, "</s>": 2, "<unk>": 3}
    vocab.update({word: 4 + number for number, word in enumerate(TINY_WORDS)})
    tokenizer = Tokenizer(models.WordLevel(vocab, unk_token="<unk>"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer.post_processor = processors.TemplateProcessing(
        single="<s> $A </s>", special_tokens=[("<s>", 0), ("</s>", 2)]
    )
    tokenizer.save(str(folder / "tokenizer.json"))

    torch.manual_seed(0)
    config = XLMRobertaConfig(
        vocab_size=len(vocab),
        hidden_size=TINY_HIDDEN,
        num_hidden_layers=2,
        num_attention_heads=2,
        intermediate_size=32,
        max_position_embeddings=128,
        pad_token_id=1,
        bos_token_id=0,
        eos_token_id=2,
    )
    XLMRobertaModel(config, add_pooling_layer=False).save_pretrained(folder)

    head = torch.nn.Linear(TINY_HIDDEN, 1)
    head.weight.data = 0.5 * torch.randn(1, TINY_HIDDEN)  # different weights for different words
    head.bias.data.fill_(8.0)  # large enough that relu(...) stays positive
    torch.save(head.state_dict(), folder / "sparse_linear.pt")
    return folder


# --- a tiny reranker -----------------------------------------------------------


def make_tiny_reranker_model(folder: Path) -> Path:
    """A random bge-reranker in miniature: the same files and architecture, 2 small layers, one output."""
    folder.mkdir(parents=True, exist_ok=True)

    vocab = {"<s>": 0, "<pad>": 1, "</s>": 2, "<unk>": 3}
    vocab.update({word: 4 + number for number, word in enumerate(TINY_WORDS)})
    tokenizer = Tokenizer(models.WordLevel(vocab, unk_token="<unk>"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer.post_processor = processors.TemplateProcessing(
        single="<s> $A </s>",
        pair="<s> $A </s> </s> $B </s>",  # as XLM-RoBERTa joins two texts
        special_tokens=[("<s>", 0), ("</s>", 2)],
    )
    tokenizer.save(str(folder / "tokenizer.json"))

    torch.manual_seed(0)
    config = XLMRobertaConfig(
        vocab_size=len(vocab),
        hidden_size=TINY_HIDDEN,
        num_hidden_layers=2,
        num_attention_heads=2,
        intermediate_size=32,
        max_position_embeddings=128,
        pad_token_id=1,
        bos_token_id=0,
        eos_token_id=2,
        num_labels=1,
    )
    XLMRobertaForSequenceClassification(config).save_pretrained(folder)
    return folder
