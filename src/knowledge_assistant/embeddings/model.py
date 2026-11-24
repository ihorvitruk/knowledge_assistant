"""bge-m3 as a function from text to two vectors, run on the GPU (ADR 0004).

The model is the XLM-RoBERTa architecture: it reads the tokens of a text and gives
one vector for each token (the "hidden state"). From those vectors two embeddings
are made, as the model's authors define them:

dense   the hidden state of the first token (<s>), scaled to length 1. One vector of
        1024 numbers that stands for the meaning of the whole text.
sparse  a weight for each token, from a small linear layer on its hidden state:
        weight = max(0, w . hidden + b). Only the tokens in the text have a weight,
        and a word that repeats keeps its largest. It says how much each word
        matters for exact matching.

We write this ourselves, in about a hundred lines, with PyTorch and transformers,
instead of using a ready-made wrapper, so each step can be seen.
"""

import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from tokenizers import Encoding, Tokenizer
from transformers import XLMRobertaModel
from transformers.utils import logging as transformers_logging

BASE_URL = "https://huggingface.co/BAAI/bge-m3/resolve/main"
SPECIAL_TOKENS = ("<s>", "</s>", "<pad>", "<unk>")
WEIGHT_FILES = ("model.safetensors", "pytorch_model.bin")
FILES = ("config.json", "sparse_linear.pt", "tokenizer.json")


class EmbedderMissing(Exception):
    """Model files are missing; the message names them and says how to get them."""


@dataclass(eq=False)
class Embedding:
    dense: np.ndarray  # float32, length 1
    sparse: dict[int, float]  # token id -> weight, only for tokens in the text


@dataclass(frozen=True)
class MemoryUse:
    allocated_bytes: int  # held by tensors: the model and the batch in use
    driver_bytes: int  # held by the GPU driver, which also keeps freed blocks for reuse


def resolve_device(name: str) -> str:
    if name == "auto":
        return "mps" if torch.backends.mps.is_available() else "cpu"
    if name in ("mps", "cpu"):
        return name
    raise ValueError(f"unknown device '{name}': use auto, mps or cpu")


def sparse_from_weights(
    token_ids: Sequence[int], weights: Sequence[float], special_ids: set[int]
) -> dict[int, float]:
    """The sparse embedding of one text: for each token id, its largest weight above zero.

    Special tokens (start, end, padding, unknown) carry no meaning and are left out.
    """
    sparse: dict[int, float] = {}
    for token_id, weight in zip(token_ids, weights, strict=True):
        if token_id in special_ids or weight <= 0:
            continue
        if weight > sparse.get(token_id, 0.0):
            sparse[token_id] = float(weight)
    return sparse


class Embedder:
    def __init__(
        self,
        model: XLMRobertaModel,
        sparse_head: torch.nn.Linear,
        tokenizer: Tokenizer,
        device: str,
        batch_size: int,
    ) -> None:
        self.device = device
        self.dtype = next(model.parameters()).dtype
        self.batch_size = batch_size
        self._model = model
        self._sparse_head = sparse_head
        self._tokenizer = tokenizer
        self._pad_id = tokenizer.token_to_id("<pad>")
        self._special_ids = {
            token_id
            for token in SPECIAL_TOKENS
            if (token_id := tokenizer.token_to_id(token)) is not None
        }

    @classmethod
    def load(
        cls, folder: Path, *, device: str = "auto", batch_size: int = 16, max_length: int = 1024
    ) -> "Embedder":
        missing = [name for name in FILES if not (folder / name).is_file()]
        if not any((folder / name).is_file() for name in WEIGHT_FILES):
            missing.append("pytorch_model.bin (the weights)")
        if missing:
            commands = "\n".join(
                f"  curl -L -o {folder / name} {BASE_URL}/{name}"
                for name in ("config.json", "sparse_linear.pt", "pytorch_model.bin")
            )
            raise EmbedderMissing(
                f"the model files in {folder} are incomplete; missing: {', '.join(missing)}.\n"
                f"Download them once with:\n  mkdir -p {folder}\n{commands}"
            )

        device = resolve_device(device)
        dtype = torch.float16 if device == "mps" else torch.float32

        tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        tokenizer.no_padding()  # we pad each batch ourselves
        tokenizer.enable_truncation(max_length=max_length)

        # The checkpoint also holds a pooling layer that this model does not use; the loader
        # reports it as unexpected. Silence that report, but fail if any weight is MISSING.
        previous = transformers_logging.get_verbosity()
        transformers_logging.set_verbosity_error()
        transformers_logging.disable_progress_bar()
        try:
            model, info = XLMRobertaModel.from_pretrained(
                folder, add_pooling_layer=False, dtype=dtype, output_loading_info=True
            )
        finally:
            transformers_logging.set_verbosity(previous)
            transformers_logging.enable_progress_bar()
        if info["missing_keys"]:
            raise EmbedderMissing(
                f"the weights in {folder} do not fit the model; missing: {sorted(info['missing_keys'])[:5]}"
            )
        model = model.to(device).eval()
        head = torch.nn.Linear(model.config.hidden_size, 1)
        head.load_state_dict(torch.load(folder / "sparse_linear.pt", map_location="cpu", weights_only=True))
        head = head.to(device=device, dtype=dtype).eval()
        return cls(model, head, tokenizer, device, batch_size)

    def count_tokens(self, texts: Sequence[str]) -> list[int]:
        """The tokens of each text as the model reads them, including the start and end tokens."""
        encodings = self._tokenizer.encode_batch(list(texts), add_special_tokens=True)
        return [len(encoding.ids) for encoding in encodings]

    def token_text(self, token_id: int) -> str:
        return self._tokenizer.id_to_token(token_id) or "?"

    def memory(self) -> MemoryUse | None:
        """GPU memory in use, or None on the CPU."""
        if self.device != "mps":
            return None
        return MemoryUse(torch.mps.current_allocated_memory(), torch.mps.driver_allocated_memory())

    def embed(self, texts: Sequence[str]) -> list[Embedding]:
        """One Embedding for each text, in the order of the texts."""
        if not texts:
            return []
        encodings = self._tokenizer.encode_batch(list(texts), add_special_tokens=True)

        # Texts in a batch are padded to the longest, and the padding is wasted work.
        # Sorting by length keeps the texts in a batch about equally long.
        order = sorted(range(len(texts)), key=lambda number: len(encodings[number].ids))
        results: list[Embedding | None] = [None] * len(texts)
        for start in range(0, len(order), self.batch_size):
            batch = order[start : start + self.batch_size]
            for number, embedding in zip(batch, self._run([encodings[n] for n in batch]), strict=True):
                results[number] = embedding
        return results  # type: ignore[return-value]

    @torch.inference_mode()
    def _run(self, encodings: list[Encoding]) -> list[Embedding]:
        length = max(len(encoding.ids) for encoding in encodings)
        ids = torch.full((len(encodings), length), self._pad_id, dtype=torch.long)
        mask = torch.zeros((len(encodings), length), dtype=torch.long)
        for row, encoding in enumerate(encodings):
            ids[row, : len(encoding.ids)] = torch.tensor(encoding.ids)
            mask[row, : len(encoding.ids)] = 1
        ids, mask = ids.to(self.device), mask.to(self.device)

        hidden = self._model(input_ids=ids, attention_mask=mask).last_hidden_state
        dense = torch.nn.functional.normalize(hidden[:, 0].float(), dim=-1).cpu().numpy()
        weights = torch.relu(self._sparse_head(hidden)).squeeze(-1).float().cpu()

        return [
            Embedding(
                dense=dense[row],
                sparse=sparse_from_weights(
                    encoding.ids, weights[row, : len(encoding.ids)].tolist(), self._special_ids
                ),
            )
            for row, encoding in enumerate(encodings)
        ]


def timed_load(folder: Path, **options) -> tuple[Embedder, float]:
    """Load the model and say how many seconds it took."""
    started = time.perf_counter()
    embedder = Embedder.load(folder, **options)
    return embedder, time.perf_counter() - started
