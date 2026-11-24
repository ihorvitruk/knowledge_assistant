"""A small client for Qdrant's REST API: only the calls the index needs.

Qdrant speaks JSON over HTTP. Each passage is one "point" with two named vectors, a payload (the
citation details and the text) and an id. The calls are plain requests, so what is sent is easy to see.
"""

import json
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass, field

START_HINT = "start the services with: docker compose up -d"


class QdrantError(Exception):
    """Qdrant could not be reached or refused a request; the message says what to do."""


@dataclass
class Point:
    id: str  # a UUID: the same book and passage number always give the same one
    dense: list[float]  # the meaning vector
    sparse: dict[int, float]  # the word weights: token id -> weight
    payload: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Hit:
    id: str
    score: float  # on the scale of the search that made it: cosine, word weights, or the rank fusion
    payload: dict  # the passage: text, title, author, kind, location, book, ...


MODES = ("hybrid", "dense", "sparse")
HIT_FIELDS = ["book", "index", "title", "author", "kind", "location", "text", "tokens"]


def _condition(key: str, value: str) -> dict:
    return {"key": key, "match": {"value": value}}


class Qdrant:
    def __init__(self, base_url: str, collection: str, *, timeout: float = 60.0, page_size: int = 1000) -> None:
        self.base_url = base_url.rstrip("/")
        self.collection = collection
        self.timeout = timeout
        self.page_size = page_size

    # --- the one place that sends a request --------------------------------------------------

    def _call(self, method: str, path: str, body: dict | None = None, *, missing_ok: bool = False) -> dict | None:
        url = f"{self.base_url}{path}"
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            if error.code == 404 and missing_ok:
                return None
            detail = error.read().decode(errors="replace")
            try:
                detail = json.loads(detail)["status"]["error"]
            except (ValueError, KeyError, TypeError):
                pass
            raise QdrantError(f"Qdrant at {self.base_url} refused {method} {path} (HTTP {error.code}): {detail}") from error
        except (OSError, ValueError) as error:  # no connection, a timeout, or an answer that is not JSON
            reason = error.reason if isinstance(error, urllib.error.URLError) else error
            raise QdrantError(f"no answer from Qdrant at {self.base_url}: {reason}\n{START_HINT}") from error

    def _path(self, *parts: str) -> str:
        return "/".join(["/collections", self.collection, *parts])

    # --- the collection ------------------------------------------------------------------------

    def ensure_collection(self, dense_size: int) -> None:
        """Make sure the collection exists with a meaning vector of this size and the word-weight vector."""
        found = self._call("GET", self._path(), missing_ok=True)
        if found is not None:
            have = found["result"]["config"]["params"]["vectors"]["dense"]["size"]
            if have != dense_size:
                raise QdrantError(
                    f"the collection '{self.collection}' holds vectors of {have} numbers, but this model makes "
                    f"{dense_size}. It was made by another model: delete it and re-index "
                    f"(curl -X DELETE {self.base_url}/collections/{self.collection}, then run the index command)"
                )
            return
        self._call(
            "PUT",
            self._path(),
            {
                "vectors": {"dense": {"size": dense_size, "distance": "Cosine"}},
                "sparse_vectors": {"sparse": {}},
            },
        )
        for name in ("book", "key"):  # the fields we filter by: an index makes each filter fast
            self._call("PUT", self._path("index") + "?wait=true", {"field_name": name, "field_schema": "keyword"})

    # --- writing ---------------------------------------------------------------------------------

    def upsert(self, points: list[Point]) -> None:
        """Add the points, or replace the ones that have the same id. Returns when they are stored."""
        body = {
            "points": [
                {
                    "id": point.id,
                    "vector": {
                        "dense": point.dense,
                        "sparse": {
                            "indices": sorted(point.sparse),
                            "values": [point.sparse[token] for token in sorted(point.sparse)],
                        },
                    },
                    "payload": point.payload,
                }
                for point in points
            ]
        }
        self._call("PUT", self._path("points") + "?wait=true", body)

    def delete_book(self, book: str, *, except_key: str | None = None) -> None:
        """Delete the points of a book, all of them or all but those with this key."""
        filter_: dict = {"must": [_condition("book", book)]}
        if except_key is not None:
            filter_["must_not"] = [_condition("key", except_key)]
        self._call("POST", self._path("points", "delete") + "?wait=true", {"filter": filter_})

    # --- reading ---------------------------------------------------------------------------------

    def _scroll(self) -> Iterator[dict]:
        offset = None
        while True:
            body = {"limit": self.page_size, "with_payload": ["book", "key", "total"], "with_vector": False}
            if offset is not None:
                body["offset"] = offset
            answer = self._call("POST", self._path("points", "scroll"), body, missing_ok=True)
            if answer is None:  # no collection yet: nothing is indexed
                return
            yield from answer["result"]["points"]
            offset = answer["result"].get("next_page_offset")
            if offset is None:
                return

    def state(self) -> dict[str, dict[str, tuple[int, int]]]:
        """What is indexed: for each book, for each key, (points found, points the book should have)."""
        found: dict[str, dict[str, tuple[int, int]]] = {}
        for point in self._scroll():
            payload = point["payload"]
            keys = found.setdefault(payload["book"], {})
            count, _ = keys.get(payload["key"], (0, 0))
            keys[payload["key"]] = (count + 1, payload["total"])
        return found

    def count(self) -> int:
        answer = self._call("POST", self._path("points", "count"), {"exact": True}, missing_ok=True)
        return 0 if answer is None else answer["result"]["count"]

    # --- searching -------------------------------------------------------------------------------

    def search(
        self,
        dense: list[float],
        sparse: dict[int, float],
        *,
        mode: str = "hybrid",
        limit: int = 8,
        candidates: int = 30,
        rrf_k: int = 60,
    ) -> list[Hit]:
        """The passages nearest to the question's vectors, best first.

        `dense` finds by meaning, `sparse` by words, and `hybrid` runs both searches (`candidates`
        passages from each) and fuses the two lists by rank, all in one query.
        """
        if mode not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)}, not '{mode}'")
        words = {"indices": sorted(sparse), "values": [sparse[token] for token in sorted(sparse)]}
        if mode == "hybrid":
            body: dict = {
                "prefetch": [
                    {"query": dense, "using": "dense", "limit": candidates},
                    {"query": words, "using": "sparse", "limit": candidates},
                ],
                "query": {"rrf": {"k": rrf_k}},
                "limit": limit,
            }
        else:
            body = {"query": dense if mode == "dense" else words, "using": mode, "limit": limit}
        body["with_payload"] = HIT_FIELDS
        answer = self._call("POST", self._path("points", "query"), body, missing_ok=True)
        if answer is None:
            raise QdrantError(
                f"the collection '{self.collection}' does not exist yet: index the books first with: "
                "knowledge_assistant index"
            )
        return [Hit(point["id"], point["score"], point["payload"]) for point in answer["result"]["points"]]
