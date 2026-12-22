import argparse
from dataclasses import dataclass
import json
from pathlib import Path

from app.config import Settings
from app.rag.embedder import LightweightDeterministicEmbedder, LocalHuggingFaceEmbedder
from app.rag.qdrant_store import QdrantHybridStore
from app.rag.sample_corpus import ensure_sample_corpus_indexed


QUESTIONS_PATH = Path(__file__).resolve().parent / "questions_20.json"


@dataclass
class RetrievalEvalReport:
    total_questions: int
    raw_hybrid_recall_at_4: float
    reranked_recall_at_4: float
    raw_mrr_at_4: float
    reranked_mrr_at_4: float
    zero_doc_fallback_ok: bool


def evaluate_retrieval(use_local_models: bool = False) -> RetrievalEvalReport:
    """Run 20-question LLM-free retrieval evaluation comparing hybrid vs reranked recall@4."""
    settings = Settings(qdrant_url=":memory:", rag_use_local_models=use_local_models)
    embedder = (
        LocalHuggingFaceEmbedder(
            embedding_model=settings.embedding_model,
            sparse_model=settings.sparse_embedding_model,
            reranker_model=settings.reranker_model,
        )
        if use_local_models
        else LightweightDeterministicEmbedder()
    )
    store = QdrantHybridStore(settings=settings, embedder=embedder)
    ensure_sample_corpus_indexed(store, force=True)

    questions = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    raw_hits = 0
    rerank_hits = 0
    raw_rr_sum = 0.0
    rerank_rr_sum = 0.0

    for item in questions:
        q = item["question"]
        expected = item["expected_doc_id"]
        role = item["role"]

        raw_res = store.search_hybrid(
            q,
            user_role=role,
            top_k_candidates=20,
            top_k_final=4,
            use_reranker=False,
        )
        raw_docs = [r.doc_id for r in raw_res]
        if expected in raw_docs:
            raw_hits += 1
            raw_rr_sum += 1.0 / (raw_docs.index(expected) + 1)

        rerank_res = store.search_hybrid(
            q,
            user_role=role,
            top_k_candidates=20,
            top_k_final=4,
            use_reranker=True,
            score_threshold=0.0,  # Evaluate top-4 ranking quality across all 20 queries
        )
        rerank_docs = [r.doc_id for r in rerank_res]
        if expected in rerank_docs:
            rerank_hits += 1
            rerank_rr_sum += 1.0 / (rerank_docs.index(expected) + 1)

    # Zero-doc fallback verification: unrelated query with sigmoid threshold 0.35
    unrelated = store.search_hybrid(
        "quantum banana spaceship recipe astrophysics",
        user_role="Viewer",
        use_reranker=True,
        score_threshold=0.35,
    )

    n = len(questions)
    return RetrievalEvalReport(
        total_questions=n,
        raw_hybrid_recall_at_4=round(raw_hits / n, 4),
        reranked_recall_at_4=round(rerank_hits / n, 4),
        raw_mrr_at_4=round(raw_rr_sum / n, 4),
        reranked_mrr_at_4=round(rerank_rr_sum / n, 4),
        zero_doc_fallback_ok=len(unrelated) == 0,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 20-question LLM-free RAG retrieval eval.")
    parser.add_argument(
        "--local-models",
        action="store_true",
        help="Use BAAI/bge-small-en-v1.5 + Qdrant/bm25 + BAAI/bge-reranker-base",
    )
    args = parser.parse_args()
    report = evaluate_retrieval(use_local_models=args.local_models)
    print(json.dumps(report.__dict__, indent=2))
    assert report.reranked_recall_at_4 >= report.raw_hybrid_recall_at_4
    assert report.zero_doc_fallback_ok


if __name__ == "__main__":
    main()
