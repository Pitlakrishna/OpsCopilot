# OpsCopilot

Production-style Multi-Agent Knowledge & Ops Copilot built with **FastAPI**, **LangGraph**, **Google Gemini**, **Qdrant Hybrid Search + Cross-Encoder Reranking**, **Firebase Spark (Auth + Firestore + Hosting)**, **OpenTelemetry + Arize Phoenix**, and **React + TypeScript + D3.js**.

## Local Development

### 1. Backend

```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8080
```

### 2. Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` and `/health` to `http://127.0.0.1:8080`.

## Testing & Retrieval Evaluation

```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\python.exe -m eval.run_retrieval_eval
```

Run the 20-question eval with full HuggingFace embeddings + cross-encoder reranker (`BAAI/bge-small-en-v1.5` + `Qdrant/bm25` + `BAAI/bge-reranker-base`):

```powershell
cd backend
.\.venv\Scripts\python.exe -m eval.run_retrieval_eval --local-models
```

## Production Setup (Free-Tier Cloud Stack)

1. **Qdrant Cloud Free**: Create a cluster, set `QDRANT_URL` and `QDRANT_API_KEY`.
2. **Arize Phoenix Cloud**: Set `PHOENIX_COLLECTOR_ENDPOINT` and `PHOENIX_API_KEY`.
3. **Firebase Spark (Auth + Firestore + Hosting)**:
   - Copy `.firebaserc.example` to `.firebaserc` with your project ID.
   - Set `ALLOW_DEMO_AUTH=false`, `FIREBASE_PROJECT_ID`, `FIREBASE_CREDENTIALS_JSON`, and `USE_FIRESTORE=true` on the backend.
   - Assign RBAC roles server-side: `python scripts/set_firebase_role.py --email user@domain.com --role Engineer`.
   - Build frontend with `VITE_API_BASE_URL`, `VITE_ALLOW_DEMO_AUTH=false`, and `VITE_FIREBASE_*`, then `firebase deploy --only hosting`.
4. **Hugging Face Spaces (Backend)**:
   - Create a Docker Space using `backend/Dockerfile` (`PORT=7860`, 16 GiB RAM free tier) and set Space secrets from `.env.example`.
