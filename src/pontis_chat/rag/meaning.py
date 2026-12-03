"""Search by meaning, beside the keyword index.

Keyword search only matches words that are on the page: "which towns belong?" misses a page that
says "member municipalities". Here an embedding model turns every passage into a vector, and a
question into another, and passages whose vectors point the same way are returned even when no
word is shared.

The model runs wherever ``embed`` reaches. The project uses one on the same computer (Ollama), so
no question and no page leaves it. Nothing here is used unless MEANING_SEARCH is switched on.

Build and save the vectors for a knowledge base with ``make vectors``
(``python -m pontis_chat.rag.build_vectors``).
"""

import hashlib
import json
import math
from array import array
from collections.abc import Callable
from operator import mul
from pathlib import Path

import openai

from pontis_chat.rag.documents import Chunk

Embed = Callable[[list[str]], list[list[float]]]

# Passages scoring under this are not returned at all, so an unrelated question does not get
# five "nearest" passages. Chosen on the project's test questions; see docs/agentic-solution.md.
DEFAULT_CUTOFF = 0.45


class EmbeddingUnavailable(Exception):
    """The embedding model could not be reached. Search carries on with keywords only."""


def openai_compatible_embedder(base_url: str, model: str, api_key: str = "local", timeout: float = 15.0) -> Embed:
    """Return a function that embeds texts through an OpenAI-compatible API, such as Ollama's."""
    client = openai.OpenAI(api_key=api_key, base_url=base_url, max_retries=1, timeout=timeout)

    def embed(texts: list[str]) -> list[list[float]]:
        try:
            response = client.embeddings.create(model=model, input=texts)
        except openai.OpenAIError as error:
            raise EmbeddingUnavailable(type(error).__name__) from error
        return [item.embedding for item in response.data]

    return embed


def passage_text(chunk: Chunk) -> str:
    """What is embedded for one passage: its page title and heading, then its text."""
    return f"{chunk.title}. {chunk.heading}. {chunk.text}"


def fingerprint(chunks: list[Chunk], model: str) -> str:
    """Changes whenever the passages or the model change, so stale vectors are never used."""
    digest = hashlib.sha256(model.encode())
    for chunk in chunks:
        digest.update(b"\0" + chunk.url.encode() + b"\0" + passage_text(chunk).encode())
    return digest.hexdigest()


def _unit(vector: list[float]) -> array:
    length = math.sqrt(sum(value * value for value in vector)) or 1.0
    return array("f", (value / length for value in vector))


class MeaningIndex:
    """One vector per passage, in the same order as the keyword index's passages."""

    def __init__(self, chunks: list[Chunk], vectors: list[array], embed: Embed, *, cutoff: float = DEFAULT_CUTOFF):
        if len(chunks) != len(vectors):
            raise ValueError("one vector is needed for each passage")
        self.chunks, self.vectors, self.embed, self.cutoff = chunks, vectors, embed, cutoff

    @classmethod
    def build(cls, chunks: list[Chunk], embed: Embed, *, cutoff: float = DEFAULT_CUTOFF, batch: int = 32) -> "MeaningIndex":
        """Embed every passage. Raises EmbeddingUnavailable if the model cannot be reached."""
        vectors: list[array] = []
        for start in range(0, len(chunks), batch):
            vectors += [_unit(v) for v in embed([passage_text(c) for c in chunks[start : start + batch]])]
        return cls(chunks, vectors, embed, cutoff=cutoff)

    def save(self, folder: str | Path, *, model: str, name: str = "site") -> None:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        joined = array("f")
        for vector in self.vectors:
            joined.extend(vector)
        (folder / f"{name}.f32").write_bytes(joined.tobytes())
        details = {
            "model": model,
            "count": len(self.vectors),
            "dims": len(self.vectors[0]) if self.vectors else 0,
            "fingerprint": fingerprint(self.chunks, model),
        }
        (folder / f"{name}.json").write_text(json.dumps(details))

    @classmethod
    def load(
        cls, folder: str | Path, chunks: list[Chunk], embed: Embed, *, model: str, cutoff: float = DEFAULT_CUTOFF, name: str = "site"
    ) -> "MeaningIndex | None":
        """Read saved vectors, or return None when there are none or they were made from other text."""
        details_path, vectors_path = Path(folder) / f"{name}.json", Path(folder) / f"{name}.f32"
        if not (details_path.is_file() and vectors_path.is_file()):
            return None
        details = json.loads(details_path.read_text())
        if details.get("fingerprint") != fingerprint(chunks, model) or details.get("count") != len(chunks):
            return None
        joined = array("f")
        joined.frombytes(vectors_path.read_bytes())
        dims = details["dims"]
        if dims < 1 or len(joined) != dims * len(chunks):
            return None
        return cls(chunks, [joined[i * dims : (i + 1) * dims] for i in range(len(chunks))], embed, cutoff=cutoff)

    def search(self, query: str, k: int = 5) -> list[tuple[float, Chunk]]:
        """Return the closest passage of each of the top ``k`` documents, with its similarity (0 to 1).

        Passages under the cut-off are left out, so the result can be empty.
        """
        question = _unit(self.embed([query])[0])
        scored = sorted(((sum(map(mul, question, vector)), i) for i, vector in enumerate(self.vectors)), reverse=True)
        seen: set[str] = set()
        hits: list[tuple[float, Chunk]] = []
        for similarity, i in scored:
            if similarity < self.cutoff or len(hits) >= k:
                break
            chunk = self.chunks[i]
            if chunk.url not in seen:
                seen.add(chunk.url)
                hits.append((similarity, chunk))
        return hits
