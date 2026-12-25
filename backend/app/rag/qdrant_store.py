import uuid
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.rag.chunker import DocumentChunk
from app.rag.embedder import (
    EmbeddingProvider,
    LightweightDeterministicEmbedder,
    LocalHuggingFaceEmbedder,
)


class RetrievedChunk(BaseModel):
    """Ranked chunk returned from Qdrant hybrid search + cross-encoder reranking."""

    chunk_id: str
    doc_id: str
    filename: str
    page: str
    text: str
    allowed_roles: list[str]
    hybrid_score: float
    rerank_score: float


class QdrantHybridStore:
    """Qdrant dense + sparse BM25 hybrid store with RBAC payload filtering and reranking."""

    def __init__(
        self,
        settings: Settings | None = None,
        embedder: EmbeddingProvider | None = None,
        client=None,
    ) -> None:
        self._settings = settings or get_settings()
        if embedder is not None:
            self._embedder = embedder
        elif self._settings.rag_use_local_models:
            self._embedder = LocalHuggingFaceEmbedder(
                embedding_model=self._settings.embedding_model,
                sparse_model=self._settings.sparse_embedding_model,
                reranker_model=self._settings.reranker_model,
            )
        else:
            self._embedder = LightweightDeterministicEmbedder()

        self._client = client
        self._collection_ready = False

    def _get_client(self):
        if self._client is None:
            from qdrant_client import QdrantClient

            if self._settings.qdrant_url == ":memory:":
                self._client = QdrantClient(location=":memory:")
            else:
                self._client = QdrantClient(
                    url=self._settings.qdrant_url,
                    api_key=self._settings.qdrant_api_key or None,
                )
        return self._client

    def ensure_collection(self) -> None:
        if self._collection_ready:
            return
        from qdrant_client.models import (
            Distance,
            PayloadSchemaType,
            SparseIndexParams,
            SparseVectorParams,
            VectorParams,
        )

        client = self._get_client()
        name = self._settings.qdrant_collection
        if not client.collection_exists(name):
            client.create_collection(
                collection_name=name,
                vectors_config={
                    "dense": VectorParams(
                        size=self._embedder.vector_size,
                        distance=Distance.COSINE,
                    )
                },
                sparse_vectors_config={
                    "sparse": SparseVectorParams(
                        index=SparseIndexParams(on_disk=False),
                    )
                },
            )
            if self._settings.qdrant_url != ":memory:":
                try:
                    client.create_payload_index(
                        collection_name=name,
                        field_name="allowed_roles",
                        field_schema=PayloadSchemaType.KEYWORD,
                    )
                except Exception:
                    pass
        self._collection_ready = True

    def upsert_chunks(self, chunks: list[DocumentChunk]) -> int:
        if not chunks:
            return 0
        from qdrant_client.models import PointStruct, SparseVector

        self.ensure_collection()
        client = self._get_client()
        texts = [c.text for c in chunks]
        dense_vecs = self._embedder.embed_dense(texts)
        sparse_vecs = self._embedder.embed_sparse(texts)

        points: list[PointStruct] = []
        for chunk, d_vec, s_vec in zip(chunks, dense_vecs, sparse_vecs, strict=True):
            point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, chunk.chunk_id))
            points.append(
                PointStruct(
                    id=point_id,
                    vector={
                        "dense": d_vec,
                        "sparse": SparseVector(
                            indices=s_vec.indices,
                            values=s_vec.values,
                        ),
                    },
                    payload={
                        "chunk_id": chunk.chunk_id,
                        "doc_id": chunk.doc_id,
                        "filename": chunk.filename,
                        "page": chunk.page,
                        "page_number": chunk.page_number,
                        "allowed_roles": chunk.allowed_roles,
                        "text": chunk.text,
                    },
                )
            )

        client.upsert(
            collection_name=self._settings.qdrant_collection,
            points=points,
            wait=True,
        )
        return len(points)

    def count_points(self) -> int:
        self.ensure_collection()
        res = self._get_client().count(
            collection_name=self._settings.qdrant_collection,
            exact=True,
        )
        return int(res.count)

    def search_hybrid(
        self,
        query: str,
        user_role: str = "Engineer",
        *,
        top_k_candidates: int = 20,
        top_k_final: int = 4,
        use_reranker: bool = True,
        score_threshold: float | None = None,
    ) -> list[RetrievedChunk]:
        from qdrant_client.models import (
            FieldCondition,
            Filter,
            Fusion,
            FusionQuery,
            MatchAny,
            Prefetch,
            SparseVector,
        )

        self.ensure_collection()
        client = self._get_client()

        # Short-circuit before loading/running local embedding or reranker models on an empty store.
        if client.count(collection_name=self._settings.qdrant_collection, exact=True).count == 0:
            return []

        q_dense = self._embedder.embed_dense([query])[0]
        q_sparse = self._embedder.embed_sparse([query])[0]

        rbac_filter = None
        if user_role != "Admin":
            rbac_filter = Filter(
                must=[
                    FieldCondition(
                        key="allowed_roles",
                        match=MatchAny(any=[user_role]),
                    )
                ]
            )

        query_resp = client.query_points(
            collection_name=self._settings.qdrant_collection,
            prefetch=[
                Prefetch(
                    query=q_dense,
                    using="dense",
                    limit=top_k_candidates,
                    filter=rbac_filter,
                ),
                Prefetch(
                    query=SparseVector(
                        indices=q_sparse.indices,
                        values=q_sparse.values,
                    ),
                    using="sparse",
                    limit=top_k_candidates,
                    filter=rbac_filter,
                ),
            ],
            query=FusionQuery(fusion=Fusion.RRF),
            limit=top_k_candidates,
            with_payload=True,
        )

        candidates = getattr(query_resp, "points", []) or []
        if not candidates:
            return []

        if not use_reranker:
            out: list[RetrievedChunk] = []
            for pt in candidates[:top_k_final]:
                p = pt.payload or {}
                out.append(
                    RetrievedChunk(
                        chunk_id=str(p.get("chunk_id", pt.id)),
                        doc_id=str(p.get("doc_id", "")),
                        filename=str(p.get("filename", "")),
                        page=str(p.get("page", "")),
                        text=str(p.get("text", "")),
                        allowed_roles=list(p.get("allowed_roles", [])),
                        hybrid_score=float(getattr(pt, "score", 0.0) or 0.0),
                        rerank_score=float(getattr(pt, "score", 0.0) or 0.0),
                    )
                )
            return out

        passages = [str((pt.payload or {}).get("text", "")) for pt in candidates]
        rerank_scores = self._embedder.rerank(query, passages)
        threshold = (
            self._settings.rerank_threshold
            if score_threshold is None
            else score_threshold
        )

        ranked: list[RetrievedChunk] = []
        for pt, r_score in zip(candidates, rerank_scores, strict=True):
            if r_score < threshold:
                continue
            p = pt.payload or {}
            ranked.append(
                RetrievedChunk(
                    chunk_id=str(p.get("chunk_id", pt.id)),
                    doc_id=str(p.get("doc_id", "")),
                    filename=str(p.get("filename", "")),
                    page=str(p.get("page", "")),
                    text=str(p.get("text", "")),
                    allowed_roles=list(p.get("allowed_roles", [])),
                    hybrid_score=float(getattr(pt, "score", 0.0) or 0.0),
                    rerank_score=round(float(r_score), 4),
                )
            )

        ranked.sort(key=lambda item: item.rerank_score, reverse=True)
        return ranked[:top_k_final]


_default_store: QdrantHybridStore | None = None


def get_qdrant_store(settings: Settings | None = None) -> QdrantHybridStore:
    """Return singleton QdrantHybridStore for the active configuration."""
    global _default_store
    cfg = settings or get_settings()
    if _default_store is None:
        _default_store = QdrantHybridStore(settings=cfg)
    return _default_store
