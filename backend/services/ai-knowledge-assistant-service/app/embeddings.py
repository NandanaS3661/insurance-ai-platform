"""Embedding models behind one small interface.

* ``LocalEmbedder`` (default): BAAI/bge-small-en-v1.5 via fastembed (ONNX runtime, no PyTorch, no API key).
  384 dimensions, runs on CPU inside the container, so document text never leaves your machine. The model
  (~70 MB) is downloaded once on first start into the ``knowledge_models`` volume.
* ``HashingEmbedder``: a dependency-free lexical embedding (hashed words and word pairs). Used automatically when
  the local model cannot be loaded (e.g. no internet on first start) and in tests. Retrieval then relies more on
  keyword search; the admin page shows which model is active.

Every chunk stores the name of the model that embedded it. Retrieval only compares vectors made by the active
model, and the admin "Re-index" action re-embeds everything after a model change.
"""

from __future__ import annotations

import hashlib
import itertools
import logging
import math
import re
from typing import Protocol

from app.models import EMBEDDING_DIMENSIONS

log = logging.getLogger(__name__)


class Embedder(Protocol):
    name: str
    dimensions: int
    default_min_similarity: float
    degraded: bool
    # Lexical (hashed) vectors can collide; their matches must also share at least one real keyword.
    requires_keyword_overlap: bool

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


STOPWORDS = frozenset(
    """a about above after again all am an and any are as at be because been before being below between both but
    by can could did do does doing down during each few for from further had has have having he her here hers him
    his how i if in into is it its itself just me more most my no nor not now of off on once only or other our out
    over own same she should so some such than that the their them then there these they this those through to too
    under until up very was we were what when where which while who whom why will with would you your yours""".split()
)


class HashingEmbedder:
    name = f"hashing-v1-{EMBEDDING_DIMENSIONS}"
    dimensions = EMBEDDING_DIMENSIONS
    default_min_similarity = 0.12
    requires_keyword_overlap = True

    def __init__(self, degraded: bool = False) -> None:
        self.degraded = degraded

    @staticmethod
    def _tokens(text: str) -> list[str]:
        words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOPWORDS]
        out = []
        for w in words:
            for suffix in ("ing", "es", "ed", "s"):
                if len(w) > 4 and w.endswith(suffix):
                    w = w[: -len(suffix)]
                    break
            out.append(w)
        return out

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dimensions
        tokens = self._tokens(text)
        features = [(t, 1.0) for t in tokens] + [(f"{a} {b}", 0.5) for a, b in itertools.pairwise(tokens)]
        for feature, weight in features:
            digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
            value = int.from_bytes(digest, "big")
            vec[value % self.dimensions] += weight if (value >> 32) & 1 else -weight
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


class LocalEmbedder:
    dimensions = EMBEDDING_DIMENSIONS
    default_min_similarity = 0.55  # bge-small cosine similarity; tune with `python -m app.evaluate`
    degraded = False
    requires_keyword_overlap = False  # semantic: paraphrases without shared words must still match

    def __init__(self, model_name: str, cache_dir: str | None) -> None:
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name=model_name, cache_dir=cache_dir)
        self.name = model_name
        probe = next(iter(self._model.query_embed(["probe"])))
        if len(probe) != self.dimensions:
            raise ValueError(f"{model_name} has {len(probe)} dimensions; the database column has {self.dimensions}")

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = [v.tolist() for v in self._model.passage_embed(texts, batch_size=16)]
        return vectors

    def embed_query(self, text: str) -> list[float]:
        vector: list[float] = next(iter(self._model.query_embed([text]))).tolist()
        return vector


def build_embedder(provider: str, model_name: str, cache_dir: str | None) -> Embedder:
    """Load the configured embedder; fall back to hashing (marked degraded) if the local model fails."""
    if provider == "hashing":
        return HashingEmbedder()
    if provider != "local":
        raise ValueError(f"Unknown EMBEDDING_PROVIDER {provider!r} (use 'local' or 'hashing')")
    try:
        return LocalEmbedder(model_name, cache_dir)
    except Exception:
        log.exception("Local embedding model %s could not be loaded; falling back to hashing embeddings", model_name)
        return HashingEmbedder(degraded=True)


def embedding_text(document_title: str, section: str | None, content: str) -> str:
    """What gets embedded for a chunk: a short contextual header + the text (helps short, generic clauses)."""
    header = f"{document_title} — {section}" if section else document_title
    return f"{header}\n{content}"
