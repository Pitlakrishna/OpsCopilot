# Multi-stage non-root production image for Hugging Face Spaces / Cloud Run
FROM python:3.11-slim AS builder

WORKDIR /app
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Pre-download embedding and reranker models into shared cache to avoid cold starts
ENV HF_HOME=/opt/model-cache/hf
ENV FASTEMBED_CACHE_PATH=/opt/model-cache/fastembed
RUN mkdir -p /opt/model-cache/hf /opt/model-cache/fastembed && \
    python -c "from sentence_transformers import SentenceTransformer, CrossEncoder; \
    from fastembed import SparseTextEmbedding; \
    SentenceTransformer('BAAI/bge-small-en-v1.5'); \
    SparseTextEmbedding(model_name='Qdrant/bm25'); \
    CrossEncoder('BAAI/bge-reranker-base')"

FROM python:3.11-slim

RUN useradd -m -u 1000 appuser
WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /opt/model-cache /opt/model-cache
COPY ./app ./app
COPY ./data ./data
COPY ./eval ./eval
COPY ./scripts ./scripts

RUN mkdir -p /app/data/uploads && chown -R appuser:appuser /app /opt/model-cache

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/opt/model-cache/hf \
    FASTEMBED_CACHE_PATH=/opt/model-cache/fastembed \
    PORT=7860

USER appuser
EXPOSE 7860

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
