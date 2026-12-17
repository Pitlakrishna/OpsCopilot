from pathlib import Path
import re
from pydantic import BaseModel, Field


class DocumentChunk(BaseModel):
    """Single ~400-token chunk with RBAC and citation metadata."""

    chunk_id: str
    doc_id: str
    filename: str
    page: str
    page_number: int = 1
    allowed_roles: list[str] = Field(default_factory=lambda: ["Admin", "Engineer"])
    text: str


def _tokenize_approx(text: str) -> list[str]:
    """Approximate word/subword tokens cleanly without external tokenizers."""
    return re.findall(r"\S+", text)


def split_text_into_chunks(
    text: str,
    *,
    chunk_tokens: int = 400,
    overlap_tokens: int = 60,
) -> list[str]:
    """Split text into ~400-token chunks with 60-token overlap (fits 512-token context)."""
    tokens = _tokenize_approx(text)
    if not tokens:
        return []
    if chunk_tokens <= overlap_tokens:
        raise ValueError("chunk_tokens must be greater than overlap_tokens")

    step = chunk_tokens - overlap_tokens
    chunks: list[str] = []
    for start in range(0, len(tokens), step):
        window = tokens[start : start + chunk_tokens]
        if not window:
            break
        chunks.append(" ".join(window))
        if start + chunk_tokens >= len(tokens):
            break
    return chunks


def parse_and_chunk_bytes(
    content: bytes,
    *,
    doc_id: str,
    filename: str,
    allowed_roles: list[str],
    chunk_tokens: int = 400,
    overlap_tokens: int = 60,
) -> tuple[list[DocumentChunk], int]:
    """Parse PDF (via pymupdf) or Markdown bytes into DocumentChunk items and page count."""
    suffix = Path(filename).suffix.lower()
    chunks: list[DocumentChunk] = []

    if suffix == ".pdf":
        import pymupdf

        with pymupdf.open(stream=content, filetype="pdf") as pdf:
            page_count = max(1, len(pdf))
            for page_idx, page in enumerate(pdf, start=1):
                page_text = page.get_text("text").strip()
                if not page_text:
                    continue
                for c_idx, chunk_text in enumerate(
                    split_text_into_chunks(
                        page_text,
                        chunk_tokens=chunk_tokens,
                        overlap_tokens=overlap_tokens,
                    )
                ):
                    chunks.append(
                        DocumentChunk(
                            chunk_id=f"{doc_id}_p{page_idx}_c{c_idx}",
                            doc_id=doc_id,
                            filename=filename,
                            page=f"Page {page_idx}",
                            page_number=page_idx,
                            allowed_roles=list(allowed_roles),
                            text=chunk_text,
                        )
                    )
        return chunks, page_count

    # Markdown / plain text: split by top-level headings into logical sections/pages
    decoded = content.decode("utf-8", errors="replace")
    sections = re.split(r"(?m)(?=^#{1,2}\s+)", decoded)
    non_empty_sections = [s.strip() for s in sections if s.strip()]
    if not non_empty_sections:
        non_empty_sections = [decoded.strip()] if decoded.strip() else []

    page_count = max(1, len(non_empty_sections))
    for sec_idx, sec_text in enumerate(non_empty_sections, start=1):
        first_line = sec_text.splitlines()[0].lstrip("# ").strip()
        page_label = f"Page {sec_idx} · {first_line[:36]}" if first_line else f"Page {sec_idx}"
        for c_idx, chunk_text in enumerate(
            split_text_into_chunks(
                sec_text,
                chunk_tokens=chunk_tokens,
                overlap_tokens=overlap_tokens,
            )
        ):
            chunks.append(
                DocumentChunk(
                    chunk_id=f"{doc_id}_p{sec_idx}_c{c_idx}",
                    doc_id=doc_id,
                    filename=filename,
                    page=page_label,
                    page_number=sec_idx,
                    allowed_roles=list(allowed_roles),
                    text=chunk_text,
                )
            )
    return chunks, page_count
