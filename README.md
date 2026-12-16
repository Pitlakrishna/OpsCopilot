# OpsCopilot

Multi-Agent Knowledge & Ops Copilot built on FastAPI, LangGraph, Qdrant, Firebase Spark, OpenTelemetry, and React + TypeScript + D3.js.

## Quickstart (Integrated Backend + Frontend)

### 1. Backend (FastAPI + SQLite + Gemini)

```powershell
cd backend
.\.venv\Scripts\activate
copy ..\.env.example ..\.env
uvicorn app.main:app --reload --port 8080
```

Run backend tests:

```powershell
cd backend
.\.venv\Scripts\pytest
```

### 2. Frontend (React + TypeScript + Tailwind + D3.js)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` and `/health` requests to `http://127.0.0.1:8080`.
