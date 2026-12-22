from pathlib import Path
from app.rag.chunker import DocumentChunk, parse_and_chunk_bytes
from app.rag.qdrant_store import QdrantHybridStore


SAMPLE_DOCS_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "sample_docs"

SAMPLE_CORPUS_SPEC: list[tuple[str, str, str, list[str]]] = [
    ("doc-rollback", "incident-rollback-runbook.pdf", "incident-rollback-runbook.md", ["Admin", "Engineer"]),
    ("doc-pg-pool", "pg-pool-tuning.md", "pg-pool-tuning.md", ["Engineer", "Viewer"]),
    ("doc-q3-postmortem", "q3-checkout-postmortem.pdf", "q3-checkout-postmortem.md", ["Admin", "Engineer", "Viewer"]),
    ("doc-k8s-tls", "kubernetes-ingress-tls.md", "kubernetes-ingress-tls.md", ["Admin", "Engineer"]),
    ("doc-firebase-rbac", "firebase-rbac-claims.pdf", "firebase-rbac-claims.md", ["Admin"]),
    ("doc-redis-evict", "redis-eviction-playbook.md", "redis-eviction-playbook.md", ["Engineer", "Viewer"]),
]


def load_sample_chunks() -> list[DocumentChunk]:
    """Read and chunk the 6 synthetic sample documents into ~400-token chunks."""
    all_chunks: list[DocumentChunk] = []
    for doc_id, display_name, file_name, roles in SAMPLE_CORPUS_SPEC:
        path = SAMPLE_DOCS_DIR / file_name
        if not path.exists():
            continue
        raw = path.read_bytes()
        chunks, _pages = parse_and_chunk_bytes(
            raw,
            doc_id=doc_id,
            filename=display_name,
            allowed_roles=roles,
        )
        all_chunks.extend(chunks)
    return all_chunks


def ensure_sample_corpus_indexed(store: QdrantHybridStore, force: bool = False) -> int:
    """Index the synthetic sample corpus into Qdrant if empty or forced."""
    if not force and store.count_points() > 0:
        return 0
    chunks = load_sample_chunks()
    return store.upsert_chunks(chunks)
