from abc import ABC, abstractmethod
from dataclasses import dataclass
import hashlib
import math
import re
from typing import Sequence


@dataclass
class SparseVectorData:
    """Sparse BM25-style vector indices and values."""

    indices: list[int]
    values: list[float]


def sigmoid(logit: float) -> float:
    """Convert raw cross-encoder logit to [0, 1] probability."""
    clamped = max(-50.0, min(50.0, float(logit)))
    return 1.0 / (1.0 + math.exp(-clamped))


class EmbeddingProvider(ABC):
    """Interface for dense, sparse BM25, and cross-encoder reranking."""

    @property
    @abstractmethod
    def vector_size(self) -> int:
        """Dimensionality of dense embeddings."""

    @abstractmethod
    def embed_dense(self, texts: Sequence[str]) -> list[list[float]]:
        """Generate dense vector embeddings for documents or queries."""

    @abstractmethod
    def embed_sparse(self, texts: Sequence[str]) -> list[SparseVectorData]:
        """Generate sparse BM25 vectors for documents or queries."""

    @abstractmethod
    def rerank(self, query: str, passages: Sequence[str]) -> list[float]:
        """Return sigmoid-normalized relevance scores in [0, 1] for each passage."""


class LocalHuggingFaceEmbedder(EmbeddingProvider):
    """Production local embedder (BAAI/bge-small-en-v1.5 + Qdrant/bm25 + BAAI/bge-reranker-base)."""

    def __init__(
        self,
        embedding_model: str = "BAAI/bge-small-en-v1.5",
        sparse_model: str = "Qdrant/bm25",
        reranker_model: str = "BAAI/bge-reranker-base",
    ) -> None:
        self._embedding_model_name = embedding_model
        self._sparse_model_name = sparse_model
        self._reranker_model_name = reranker_model
        self._dense = None
        self._sparse = None
        self._reranker = None

    @property
    def vector_size(self) -> int:
        return 384

    def _get_dense(self):
        if self._dense is None:
            from sentence_transformers import SentenceTransformer

            self._dense = SentenceTransformer(self._embedding_model_name)
        return self._dense

    def _get_sparse(self):
        if self._sparse is None:
            from fastembed import SparseTextEmbedding

            self._sparse = SparseTextEmbedding(model_name=self._sparse_model_name)
        return self._sparse

    def _get_reranker(self):
        if self._reranker is None:
            from sentence_transformers import CrossEncoder

            self._reranker = CrossEncoder(self._reranker_model_name)
        return self._reranker

    def embed_dense(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._get_dense()
        vectors = model.encode(list(texts), normalize_embeddings=True)
        return [v.tolist() for v in vectors]

    def embed_sparse(self, texts: Sequence[str]) -> list[SparseVectorData]:
        if not texts:
            return []
        model = self._get_sparse()
        out: list[SparseVectorData] = []
        for sparse in model.embed(list(texts)):
            out.append(
                SparseVectorData(
                    indices=[int(i) for i in sparse.indices.tolist()],
                    values=[float(v) for v in sparse.values.tolist()],
                )
            )
        return out

    def rerank(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        model = self._get_reranker()
        pairs = [(query, p) for p in passages]
        raw_logits = model.predict(pairs)
        return [sigmoid(float(score)) for score in raw_logits]


class LightweightDeterministicEmbedder(EmbeddingProvider):
    """Zero-download deterministic embedder & lexical cross-scorer for fast unit tests."""

    _DIM = 384

    @property
    def vector_size(self) -> int:
        return self._DIM

    @staticmethod
    def _tokens(text: str) -> list[str]:
        return re.findall(r"[a-z0-9_.-]+", text.lower())

    def embed_dense(self, texts: Sequence[str]) -> list[list[float]]:
        results: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self._DIM
            tokens = self._tokens(text)
            for tok in tokens:
                idx = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16) % self._DIM
                vec[idx] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            results.append([v / norm for v in vec])
        return results

    def embed_sparse(self, texts: Sequence[str]) -> list[SparseVectorData]:
        results: list[SparseVectorData] = []
        for text in texts:
            counts: dict[int, float] = {}
            for tok in self._tokens(text):
                idx = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16) % 100_000
                counts[idx] = counts.get(idx, 0.0) + 1.0
            indices = sorted(counts.keys())
            values = [counts[i] for i in indices]
            results.append(SparseVectorData(indices=indices, values=values))
        return results

    def rerank(self, query: str, passages: Sequence[str]) -> list[float]:
        q_tokens = set(self._tokens(query))
        if not q_tokens:
            return [0.0 for _ in passages]
        scores: list[float] = []
        for passage in passages:
            p_tokens = set(self._tokens(passage))
            overlap = len(q_tokens & p_tokens)
            # Phrase boost when exact multi-word terms appear
            q_lower = query.lower()
            phrase_hits = sum(1 for t in q_tokens if len(t) > 4 and t in passage.lower())
            ratio = (overlap + 0.5 * phrase_hits) / max(1, len(q_tokens))
            # Map lexical ratio to logit centered near 0.35 threshold
            logit = (ratio * 5.0) - 1.2 if q_lower else -5.0
            scores.append(sigmoid(logit))
        return scores
