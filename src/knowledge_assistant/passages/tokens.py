"""Counting tokens the way the embedding model does (ADR 0004).

A passage of "400 tokens" means 400 tokens of bge-m3, so we load the tokenizer
file of that model. The file is downloaded once into the models folder; after
that nothing needs the internet.
"""

from collections.abc import Callable, Sequence
from pathlib import Path

from tokenizers import Tokenizer

# Takes texts and returns the number of tokens in each.
TokenCounter = Callable[[Sequence[str]], list[int]]


class TokenizerMissing(Exception):
    """The tokenizer file is not where the settings say; the message tells how to get it."""


def tokenizer_path(models_dir: Path, embedding: str) -> Path:
    return models_dir / embedding / "tokenizer.json"


def load_token_counter(path: Path) -> TokenCounter:
    if not path.is_file():
        raise TokenizerMissing(
            f"the tokenizer file {path} does not exist. Download it once with:\n"
            f"  mkdir -p {path.parent} && curl -L -o {path} "
            "https://huggingface.co/BAAI/bge-m3/resolve/main/tokenizer.json"
        )
    tokenizer = Tokenizer.from_file(str(path))
    # The file may ask for padding or a length limit, which would change the counts.
    tokenizer.no_padding()
    tokenizer.no_truncation()

    def count(texts: Sequence[str]) -> list[int]:
        encodings = tokenizer.encode_batch(list(texts), add_special_tokens=False)
        return [len(encoding.ids) for encoding in encodings]

    return count
