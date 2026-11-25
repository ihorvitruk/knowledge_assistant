"""bge-reranker-v2-m3 as a function from (question, passages) to scores, run on the GPU (ADR 0005).

The embedding model of step 5 reads the question and each passage *separately* and compares two vectors.
A reranker is a **cross-encoder**: it reads the question and one passage *together*, as one text

    <s> question </s></s> passage </s>

so every word of the question can attend to every word of the passage. That is slower (one pass of the model
for each pair, nothing can be prepared in advance) and much more exact, which is why it is used only on
the few dozen candidates that the cheap searches have found.

The model is bge-m3's architecture (XLM-RoBERTa, 24 layers) with a small classification head on the first
token: dense -> tanh -> one number. That number, the logit, is large for a passage that answers the question
and negative for one that does not. We pass it through a sigmoid so the score is between 0 and 1; the order
is the same as the order of the logits.
"""

from collections.abc import Sequence
from pathlib import Path

import torch
from tokenizers import Encoding, Tokenizer
from transformers import XLMRobertaForSequenceClassification
from transformers.utils import logging as transformers_logging

from knowledge_assistant.embeddings.model import resolve_device

BASE_URL = "https://huggingface.co/BAAI/bge-reranker-v2-m3/resolve/main"
FILES = ("config.json", "tokenizer.json", "model.safetensors")
MAX_QUESTION_CHARACTERS = 2000  # a question is never cut by the token limit, so a huge one is cut here


class RerankerMissing(Exception):
    """Model files are missing; the message names them and says how to get them."""


class Reranker:
    def __init__(
        self,
        model: XLMRobertaForSequenceClassification,
        tokenizer: Tokenizer,
        device: str,
        batch_size: int,
    ) -> None:
        self.device = device
        self.batch_size = batch_size
        self._model = model
        self._tokenizer = tokenizer
        self._pad_id = tokenizer.token_to_id("<pad>")

    @classmethod
    def load(
        cls, folder: Path, *, device: str = "auto", batch_size: int = 16, max_length: int = 512
    ) -> "Reranker":
        missing = [name for name in FILES if not (folder / name).is_file()]
        if missing:
            commands = "\n".join(f"  curl -L -o {folder / name} {BASE_URL}/{name}" for name in FILES)
            raise RerankerMissing(
                f"the reranker files in {folder} are incomplete; missing: {', '.join(missing)}.\n"
                f"Download them once with:\n  mkdir -p {folder}\n{commands}"
            )

        device = resolve_device(device)
        dtype = torch.float16 if device == "mps" else torch.float32

        tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        tokenizer.no_padding()  # we pad each batch ourselves
        # A long passage is cut at its end; the question, the first text of the pair, is never cut.
        tokenizer.enable_truncation(max_length=max_length, strategy="only_second")

        previous = transformers_logging.get_verbosity()
        transformers_logging.set_verbosity_error()
        transformers_logging.disable_progress_bar()
        try:
            model, info = XLMRobertaForSequenceClassification.from_pretrained(
                folder, dtype=dtype, output_loading_info=True
            )
        finally:
            transformers_logging.set_verbosity(previous)
            transformers_logging.enable_progress_bar()
        if info["missing_keys"]:
            raise RerankerMissing(
                f"the weights in {folder} do not fit the model; missing: {sorted(info['missing_keys'])[:5]}"
            )
        return cls(model.to(device).eval(), tokenizer, device, batch_size)

    def score(self, question: str, passages: Sequence[str]) -> list[float]:
        """One score between 0 and 1 for each passage, in the order of the passages. Larger is better."""
        if not passages:
            return []
        question = question.strip()[:MAX_QUESTION_CHARACTERS]
        encodings = self._tokenizer.encode_batch([(question, text) for text in passages], add_special_tokens=True)

        # As in the embedder: a batch is padded to its longest text, so sorting by length wastes less work.
        order = sorted(range(len(passages)), key=lambda number: len(encodings[number].ids))
        scores: list[float] = [0.0] * len(passages)
        for start in range(0, len(order), self.batch_size):
            batch = order[start : start + self.batch_size]
            for number, value in zip(batch, self._run([encodings[n] for n in batch]), strict=True):
                scores[number] = value
        return scores

    @torch.inference_mode()
    def _run(self, encodings: list[Encoding]) -> list[float]:
        length = max(len(encoding.ids) for encoding in encodings)
        ids = torch.full((len(encodings), length), self._pad_id, dtype=torch.long)
        mask = torch.zeros((len(encodings), length), dtype=torch.long)
        for row, encoding in enumerate(encodings):
            ids[row, : len(encoding.ids)] = torch.tensor(encoding.ids)
            mask[row, : len(encoding.ids)] = 1
        logits = self._model(input_ids=ids.to(self.device), attention_mask=mask.to(self.device)).logits
        return torch.sigmoid(logits.squeeze(-1).float()).cpu().tolist()
