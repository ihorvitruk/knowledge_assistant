"""The lines that `knowledge_assistant embed` prints."""

from collections.abc import Sequence
from dataclasses import dataclass

from knowledge_assistant.embeddings.model import Embedder, Embedding, MemoryUse
from knowledge_assistant.embeddings.similarity import dense_similarity, lexical_score

SHOWN_WORDS = 6  # the heaviest words of the sparse vector that are printed


def _short(text: str, width: int = 60) -> str:
    return text if len(text) <= width else text[: width - 3] + "..."


def describe(embedder: Embedder, number: int, text: str, tokens: int, embedding: Embedding) -> list[str]:
    first = " ".join(f"{value:.4f}" for value in embedding.dense[:4])
    length = float((embedding.dense**2).sum() ** 0.5)
    heaviest = sorted(embedding.sparse.items(), key=lambda item: -item[1])[:SHOWN_WORDS]
    words = ", ".join(f"{embedder.token_text(token)} {weight:.3f}" for token, weight in heaviest)
    return [
        f'[{number}] "{_short(text)}"  ({tokens} tokens)',
        f"    dense:  {len(embedding.dense)} numbers, length {length:.3f}; first four: {first}",
        f"    sparse: {len(embedding.sparse)} words have a weight; heaviest: {words}",
    ]


def _matrix(title: str, count: int, value) -> list[str]:
    lines = [title, " " * 5 + "".join(f"{f'[{j + 1}]':>8}" for j in range(count))]
    for i in range(count):
        lines.append(f"{f'[{i + 1}]':<5}" + "".join(f"{value(i, j):>8.3f}" for j in range(count)))
    return lines


def comparison(embeddings: Sequence[Embedding]) -> list[str]:
    count = len(embeddings)
    return [
        "",
        *_matrix(
            "dense similarity (cosine: 1 is the same meaning, 0 unrelated)",
            count,
            lambda i, j: dense_similarity(embeddings[i].dense, embeddings[j].dense),
        ),
        "",
        *_matrix(
            "exact-word score (sparse: shared words, weighted)",
            count,
            lambda i, j: lexical_score(embeddings[i].sparse, embeddings[j].sparse),
        ),
    ]


@dataclass(frozen=True)
class Benchmark:
    passages: int
    tokens: int
    seconds: float
    batch_size: int
    library_passages: int
    library_tokens: int
    memory: MemoryUse | None

    @property
    def tokens_per_second(self) -> float:
        return self.tokens / self.seconds


def _duration(seconds: float) -> str:
    if seconds < 90:
        return f"{seconds:.0f} seconds"
    if seconds < 5400:
        return f"{seconds / 60:.0f} minutes"
    return f"{seconds / 3600:.1f} hours"


def benchmark_lines(result: Benchmark) -> list[str]:
    lines = [
        f"embedded {result.passages:,} passages ({result.tokens:,} tokens) in {result.seconds:.1f} s, "
        "after one warm-up batch",
        f"speed: {result.passages / result.seconds:.1f} passages/s, "
        f"{result.tokens_per_second:,.0f} tokens/s (batch size {result.batch_size})",
    ]
    if result.memory:
        lines.append(
            f"memory: {result.memory.allocated_bytes / 1e9:.2f} GB held by tensors, "
            f"{result.memory.driver_bytes / 1e9:.2f} GB by the GPU driver"
        )
    estimate = result.library_tokens / result.tokens_per_second
    lines.append(
        f"the whole library has {result.library_passages:,} passages ({result.library_tokens:,} tokens): "
        f"about {_duration(estimate)} at this speed"
    )
    return lines
