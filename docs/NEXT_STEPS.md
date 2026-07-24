# Next Steps

## Known MVP Limits

- PDF parsing now creates bounded text chunks with page metadata, but it is still an MVP parser without OCR, table extraction, or citation-level spans.
- Retrieval is deterministic lexical scoring, not semantic search. It intentionally returns only files with real term overlap, so recall is conservative.
- Uploaded files are processed in memory and are not persisted; previous uploads cannot be queried in later chat requests.
- Chat history is frontend-only and disappears on refresh.
- The in-memory async job queue is not durable and only works inside one backend process. It is a contract demonstration, not production job storage.
- Redis fallback is useful for local tests but should not be treated as production behavior.
- The optional LLM adapter is intentionally minimal and not covered by CI because it requires an external provider or local model server.

## Phase 2 Evolution

- Defer relational or document database persistence until the product needs retained conversations, reusable uploads, or audit history. SQLite can be used for a demo, but it is intentionally omitted from this MVP to avoid false production signals.
- Add S3/object storage for uploaded PDFs, with virus scanning and retention policy. Pair it with database metadata so users can explicitly reuse previous uploads across conversations.
- Add a vector store for document chunks and embeddings, behind explicit `EmbeddingClient` and `Retriever` interfaces configured independently from the generation LLM.
- Replace lexical retrieval with hybrid retrieval and citation-level spans while keeping lexical retrieval as a fallback when embeddings are unavailable.
- Replace the in-process worker with ARQ, Celery, or cloud queues once jobs must survive restarts or scale across replicas.
- Extend evidence status when online search is added so external-only and mixed document/external answers are distinguishable.
- Extend the existing job status endpoints with Redis-backed state, SSE, or websocket updates for async chat generation.
- Add optional online search as an explicit retriever when uploaded documentation is missing or insufficient, returning source metadata and citations instead of relying on LLM internal knowledge.
- Add authentication, authorization, tenant isolation, and per-user rate limits.
- Replace the lightweight trace logs with OpenTelemetry spans, metrics, dashboards, and alerting through CloudWatch/OpenTelemetry or the chosen platform stack.
- Add request size limits at reverse proxy level in addition to FastAPI validation.
- Add deployment manifests for the chosen target platform.

## Queue Migration Notes

The current `JobQueue` interface can be backed by:

- AWS SQS: enqueue cache key and object-storage document references; workers acknowledge after DB/cache write.
- GCP Pub/Sub: publish immutable job messages with idempotency keys; use dead-letter topics for repeated failures.
- Azure Service Bus: use duplicate detection and dead-letter queues; keep cache key as idempotency key.

The worker contract should remain idempotent: if a cache value or completed job already exists for the cache key, the worker exits without regenerating.

## Testing Improvements

- Add Playwright end-to-end tests against Docker Compose.
- Add Redis-backed integration tests in CI with a service container.
- Add contract tests for optional OpenAI-compatible provider using a local mock server.
- Add property tests for cache-key stability across file ordering.


## AWS Production Path

A pragmatic AWS evolution can keep the current boundaries:

- run the FastAPI backend on ECS Fargate or App Runner behind an Application Load Balancer;
- serve the React build from S3 + CloudFront, or keep nginx only for container-based deployment;
- store uploaded PDFs in S3 and document/conversation metadata in RDS PostgreSQL;
- use ElastiCache Redis for cache, locks, and short-lived job state;
- replace the in-memory job queue with SQS-backed workers and Redis-backed job state;
- store embeddings in pgvector, OpenSearch, or a managed vector store;
- keep API keys and provider credentials in Secrets Manager;
- ship logs and metrics to CloudWatch, then add traces with OpenTelemetry when needed.
