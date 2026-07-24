# Architecture

## Overview

The application is split into a React/Vite frontend and a FastAPI backend. The frontend sends multipart chat requests to the backend. The backend validates input, builds a stable cache key, uses cache/lock protection, runs a small DAG pipeline, stores the result, and returns the generated answer with related document metadata.

```text
React UI -> FastAPI API -> ChatService -> Cache/Lock -> JobQueue -> DAG Pipeline
                                                       -> Ingestion
                                                       -> Retrieval
                                                       -> Generation
                                                       -> Fact-checking
```

## API Contract

### `GET /health`

Response:

```json
{"status":"ok"}
```

### `POST /api/chat`

Request type: `multipart/form-data`.

Fields:

- `question` required string, non-empty after trimming.
- `user_id` optional string, reserved for future tenant/user tracing.
- `files` optional list of PDF uploads.

Response:

```json
{
  "request_id": "uuid",
  "answer": "deterministic or provider-generated text",
  "cache_hit": false,
  "related_documents": [
    {
      "document_id": "doc-1-...",
      "filename": "source.pdf",
      "snippet": "text preview or fallback extraction message",
      "score": 0.82,
      "reason": "Matched query terms: backend, cache.",
      "matched_terms": ["backend", "cache"],
      "match_count": 2
    }
  ],
  "processing_steps": ["ingestion", "retrieval", "generation", "fact_checking"],
  "evidence_summary": {
    "status": "document_evidence_found",
    "uploaded_document_count": 1,
    "retrieved_document_count": 1,
    "external_sources_used": false
  }
}
```

`related_documents` contains only uploaded documents with at least one lexical overlap against the question. If no uploaded file matches, the array is empty and `evidence_summary.status` distinguishes `no_documents_uploaded` from `documents_uploaded_but_no_matches`.

Validation defaults:

- only `.pdf` filenames with `application/pdf` or `application/octet-stream` content type;
- maximum 5 files;
- maximum 5 MiB per file.

The React composer mirrors these limits before the request is sent, so users get immediate feedback for non-PDF files, more than 5 attachments, or files above 5 MiB. The Docker nginx frontend sets `client_max_body_size 30m`, leaving valid multi-file requests to be accepted by the proxy and rejected or accepted by backend validation.


### `POST /api/chat/jobs`

Request type: `multipart/form-data`, same fields as `/api/chat`.

Response status: `202 Accepted`.

```json
{
  "job_id": "uuid",
  "request_id": "uuid",
  "status": "queued",
  "status_url": "/api/chat/jobs/<job_id>",
  "cache_hit": false
}
```

### `GET /api/chat/jobs/{job_id}`

Returns the current in-memory job state:

```json
{
  "job_id": "uuid",
  "request_id": "uuid",
  "status": "completed",
  "cache_hit": false,
  "result": {
    "answer": "text",
    "related_documents": [],
    "processing_steps": ["ingestion", "retrieval", "generation", "fact_checking"],
    "evidence_summary": {
      "status": "document_evidence_found",
      "uploaded_document_count": 1,
      "retrieved_document_count": 1,
      "external_sources_used": false
    }
  },
  "error": null
}
```

The MVP store is intentionally in memory. It demonstrates the submit/poll contract and worker boundary without introducing database persistence. Production should move job state to Redis/DB and work dispatch to a durable queue.
## Backend Components

- `api`: FastAPI routes and dependency access to application state.
- `core`: environment-driven settings.
- `models`: Pydantic contracts shared by API, services, and pipeline nodes.
- `services`: chat orchestration, cache adapters, cache-key construction, LLM adapters.
- `queues`: synchronous coalescing `JobQueue`, async `BackgroundJobQueue`, and in-memory implementations for the MVP worker path.
- `pipeline`: DAG nodes and orchestration.

## DAG Pipeline

The MVP pipeline is deliberately small but keeps node boundaries explicit:

1. `IngestionNode` receives uploaded PDFs, extracts text page by page with `pypdf`, and creates bounded text chunks with page metadata. If extraction fails, it returns controlled fallback metadata instead of failing the whole request.
2. `RetrievalNode` delegates to a `Retriever` protocol. The default `LexicalRetriever` ranks the best chunk per uploaded document with a deterministic lexical overlap heuristic. It returns only documents with at least one real query-term overlap and exposes `matched_terms`, `match_count`, `page_number`, and `chunk_index` for fact-checking transparency.
3. `GenerationNode` calls the configured LLM client. The default client is deterministic and mock-based.
4. `FactCheckingNode` converts retrieved chunks into related document metadata returned to the frontend. If no uploaded document overlaps with the question, the API returns an empty `related_documents` list and the UI shows a no-related-documents state.

Each node accepts and returns Pydantic models, so phase 2 can replace the internals without changing the API contract.

## Cache And Concurrency

Cache keys are derived from:

- normalized question text;
- sorted PDF filename and SHA256 digest pairs.

This prevents returning an answer generated for the same question but different documents.

The service checks cache before work starts. On miss, it logs `cache_miss` with `request_id`, `cache_key`, file count, and related-document count, then executes the pipeline under a per-cache-key lock. A second request for the same question/files either joins in-process work through `InMemoryJobQueue` or waits for the lock and then reads the cached value. Cache hits are logged as `cache_hit`; concurrent requests that miss initially but find a value after the lock are logged as `cache_hit_after_lock`.

Redis is used when reachable. If Redis is not configured or unavailable, the backend falls back to in-memory cache and locks only outside production. With `APP_ENV=production`, startup fails unless Redis or a managed equivalent is available.

## Job Queue Strategy

The MVP exposes two queue boundaries: `JobQueue` coalesces identical synchronous work, while `BackgroundJobQueue` powers public submit/poll endpoints through an in-memory worker. This makes the async contract visible without requiring a database in the MVP.

Phase 2 options:

- ARQ with Redis for async Python-native workers.
- RQ or Celery if operational familiarity is more valuable than async-native behavior.
- AWS SQS, GCP Pub/Sub, or Azure Service Bus behind the same `JobQueue` interface.

For cloud queues, the message should include request id, cache key, normalized question, document object-storage references, and user/tenant metadata. Workers should write results to Redis/DB/cache and expose polling, SSE, or websocket updates.

## Previous Uploads And Retrieval Scope

The MVP does not persist uploaded PDFs or make earlier uploads available to later questions. Files are processed in memory for the current request only, which keeps the project runnable without database, object storage, or retention-policy decisions. A demo-only extension could store extracted previews in Redis by `user_id` with a short TTL, but that should be treated as ephemeral cache, not production document storage.

Semantic retrieval is intentionally separate from LLM generation. The MVP already has a `Retriever` boundary; a phase 2 implementation should add an explicit `EmbeddingClient`, configure it independently from `LLM_PROVIDER`, and keep lexical retrieval as fallback whenever embeddings are unavailable.


## Evidence Policy

The backend treats uploaded document evidence as the only implicit grounding source. If no documents are uploaded, or if uploaded documents do not match the question, `evidence_summary` makes that state explicit instead of silently relying on the LLM provider internal knowledge.

This is documented in `docs/EVIDENCE_POLICY.md`. The same boundary also keeps the architecture extensible: if broader knowledge is useful, online search can be added later as an explicit, auditable retriever with source URLs, timestamps, and provider metadata.
## LLM Adapter

Default: `MockLlmClient`, deterministic and CI-safe.

Optional: `OpenAICompatibleClient`, configured with. `LLM_PROVIDER=ollama` uses `/chat/completions`; `openai` and `openai-compatible` try `/responses` first and fall back to `/chat/completions` when that endpoint is unavailable:

```text
LLM_PROVIDER=openai-compatible
LLM_BASE_URL=http://localhost:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=qwen3:8b
```

This keeps real provider integration optional. Secrets are never required by CI.

## Production Evolution

To move beyond MVP without rewriting:

- store PDFs in S3/object storage and metadata in a relational DB;
- chunk documents and persist embeddings in a vector store;
- move generation into async workers with retries and dead-letter handling;
- add auth, tenant isolation, rate limits, audit logs, metrics, and OpenTelemetry observability;
- replace lexical retrieval with hybrid search and citation-level evidence spans.
