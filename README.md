# Chatbot Fact Checker

A production-minded MVP for a document-aware chatbot fact-checking workflow.

The app lets a user ask a chatbot a question, optionally upload one or more PDF files, receive a deterministic backend-generated answer, and expand only the uploaded documents that actually matched the question for fact-checking.

## Stack

- Backend: Python, FastAPI async, Pydantic contracts, pytest, Redis-ready cache/locks.
- Frontend: React, Vite, TypeScript, Vitest, Testing Library.
- Infrastructure: Docker, Docker Compose, Redis, GitHub Actions CI.
- LLM: deterministic mock by default; optional OpenAI-compatible adapter via environment variables.

## Repository Structure

```text
backend/                FastAPI app, DAG pipeline, cache, async job queue, tests
frontend/               React/Vite chatbot UI and frontend tests
docs/                   Architecture, evidence policy, prompts, next steps
scripts/smoke_backend.py Backend smoke test for a running API
.github/workflows/ci.yml Minimal CI pipeline
docker-compose.yml      Backend, frontend, Redis
```

## Local Backend Setup

```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The backend runs on `http://localhost:8000`.

Useful commands:

```bash
cd backend
ruff check .
pytest
```

## Local Frontend Setup

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

The Vite dev server runs on `http://localhost:5173` and proxies `/api` and `/health` to the backend.

Useful commands:

```bash
cd frontend
pnpm lint
pnpm test
pnpm build
```

## Docker Setup

```bash
docker compose up --build
```

Services:

- Frontend: `http://localhost:5173`
- Backend: `http://localhost:8000`
- Redis: `localhost:6379`

Backend smoke test after Compose is up:

```bash
python scripts/smoke_backend.py
```

## API Example

Health:

```bash
curl http://localhost:8000/health
```

Chat without files:

```bash
curl -X POST http://localhost:8000/api/chat \
  -F "question=What does this system do?"
```

Chat with PDFs:

```bash
curl -X POST http://localhost:8000/api/chat \
  -F "question=Summarize the evidence" \
  -F "files=@assignment.pdf;type=application/pdf"
```


Create an async chat job:

```bash
curl -X POST http://localhost:8000/api/chat/jobs \
  -F "question=Summarize the evidence" \
  -F "files=@assignment.pdf;type=application/pdf"
```

Poll an async chat job:

```bash
curl http://localhost:8000/api/chat/jobs/<job_id>
```
## Key Technical Choices

- FastAPI is used because the backend is async-first and exposes a clean OpenAPI contract.
- Redis is included in Docker Compose for cache and distributed lock readiness. In-memory fallback is allowed only for local/test degradation; production startup requires Redis.
- The internal processing path is modeled as a small DAG: ingestion, chunked PDF retrieval, generation, fact-checking. Retrieval is behind a small interface; the default implementation is lexical and conservative, while the boundary is ready for embeddings/vector stores. Responses include `evidence_summary` so no-upload and uploaded-but-no-match states are explicit. See `docs/EVIDENCE_POLICY.md` for the decision to avoid implicit fallback to LLM internal knowledge.
- The default LLM is deterministic and provider-free, so CI and reviewers can run the project without secrets. Async job endpoints demonstrate submit/poll worker contracts without adding database persistence to the MVP.
- The optional OpenAI-compatible adapter is configured through `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL`. Use `LLM_PROVIDER=ollama` for OpenAI-compatible Ollama endpoints that expose `/chat/completions`.

## Environment

See `.env.example` for the supported variables. The safest MVP defaults are:

```text
LLM_PROVIDER=mock
REDIS_URL=redis://redis:6379/0
CACHE_TTL_SECONDS=3600
MAX_UPLOAD_FILES=5
MAX_UPLOAD_BYTES=5242880
```

## Tests

Implemented backend coverage includes health, chat with/without PDF, async chat jobs, cache repeat behavior, cache logging, concurrent same-question requests, invalid inputs, non-PDF rejection, multi-document retrieval filtering, no-match retrieval, cache-key stability, Redis fallback policy, and DAG node tests.

Implemented frontend coverage includes rendering, question submission, PDF upload, separate file selections, client-side upload-limit validation, explicit cache generated state, empty related-document state, and expanding related documents with matched terms.
