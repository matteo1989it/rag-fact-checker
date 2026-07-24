import hashlib
import logging
import uuid
from collections.abc import Awaitable, Callable

from fastapi import HTTPException, UploadFile, status

from app.core.config import Settings
from app.models.chat import (
    ChatJobCreateResponse,
    ChatJobResponse,
    ChatPipelineInput,
    ChatPipelineResult,
    ChatResponse,
    UploadedDocument,
)
from app.pipeline.nodes import ChatDagPipeline
from app.queues.job_queue import BackgroundJobQueue, JobQueue
from app.services.cache import LockManager, ResponseCache
from app.services.cache_keys import build_chat_cache_key

logger = logging.getLogger(__name__)

PipelineFactory = Callable[[], Awaitable[tuple[ChatPipelineResult, bool]]]


class ChatService:
    def __init__(
        self,
        settings: Settings,
        pipeline: ChatDagPipeline,
        cache: ResponseCache,
        lock_manager: LockManager,
        job_queue: JobQueue,
        background_job_queue: BackgroundJobQueue,
    ) -> None:
        self._settings = settings
        self._pipeline = pipeline
        self._cache = cache
        self._lock_manager = lock_manager
        self._job_queue = job_queue
        self._background_job_queue = background_job_queue

    async def ask(
        self,
        question: str,
        user_id: str | None,
        files: list[UploadFile],
    ) -> ChatResponse:
        request_id = str(uuid.uuid4())
        clean_question, documents = await self._prepare_request(question, files)
        cache_key = build_chat_cache_key(clean_question, documents)
        cached = await self._cache.get(cache_key)
        if cached is not None:
            self._log_cache_event(
                "cache_hit",
                request_id,
                cache_key,
                user_id,
                len(documents),
                len(cached.related_documents),
            )
            return ChatResponse(request_id=request_id, cache_hit=True, **cached.model_dump())

        self._log_cache_event("cache_miss", request_id, cache_key, user_id, len(documents), 0)
        factory = self._build_pipeline_factory(
            clean_question=clean_question,
            user_id=user_id,
            documents=documents,
            cache_key=cache_key,
        )

        try:
            result, cache_hit = await self._job_queue.execute(cache_key, factory)
        except TimeoutError as exc:
            logger.warning("lock_timeout request_id=%s cache_key=%s", request_id, cache_key)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The request is still being processed. Please retry shortly.",
            ) from exc

        event_name = "cache_hit_after_lock" if cache_hit else "cache_miss_generated"
        self._log_cache_event(
            event_name,
            request_id,
            cache_key,
            user_id,
            len(documents),
            len(result.related_documents),
        )
        return ChatResponse(
            request_id=request_id,
            cache_hit=cache_hit,
            **result.model_dump(),
        )

    async def submit_job(
        self,
        question: str,
        user_id: str | None,
        files: list[UploadFile],
    ) -> ChatJobCreateResponse:
        request_id = str(uuid.uuid4())
        job_id = str(uuid.uuid4())
        clean_question, documents = await self._prepare_request(question, files)
        cache_key = build_chat_cache_key(clean_question, documents)
        cached = await self._cache.get(cache_key)
        if cached is not None:
            record = await self._background_job_queue.submit(
                job_id=job_id,
                request_id=request_id,
                factory=lambda: self._cached_job_result(cached),
            )
            return ChatJobCreateResponse(
                job_id=record.job_id,
                request_id=record.request_id,
                status=record.status,
                status_url=f"/api/chat/jobs/{record.job_id}",
                cache_hit=True,
            )

        self._log_cache_event("job_cache_miss", request_id, cache_key, user_id, len(documents), 0)
        factory = self._build_pipeline_factory(
            clean_question=clean_question,
            user_id=user_id,
            documents=documents,
            cache_key=cache_key,
        )
        record = await self._background_job_queue.submit(
            job_id=job_id,
            request_id=request_id,
            factory=factory,
        )
        return ChatJobCreateResponse(
            job_id=record.job_id,
            request_id=record.request_id,
            status=record.status,
            status_url=f"/api/chat/jobs/{record.job_id}",
        )

    async def get_job(self, job_id: str) -> ChatJobResponse:
        record = await self._background_job_queue.get(job_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="chat job not found",
            )
        return record

    async def _cached_job_result(
        self, cached: ChatPipelineResult
    ) -> tuple[ChatPipelineResult, bool]:
        return cached, True

    def _build_pipeline_factory(
        self,
        clean_question: str,
        user_id: str | None,
        documents: list[UploadedDocument],
        cache_key: str,
    ) -> PipelineFactory:
        async def build_response() -> tuple[ChatPipelineResult, bool]:
            async with self._lock_manager.lock(cache_key, self._settings.lock_ttl_seconds):
                cached_after_lock = await self._cache.get(cache_key)
                if cached_after_lock is not None:
                    return cached_after_lock, True
                result = await self._pipeline.run(
                    ChatPipelineInput(
                        question=clean_question,
                        user_id=user_id,
                        documents=documents,
                    )
                )
                await self._cache.set(cache_key, result, self._settings.cache_ttl_seconds)
                return result, False

        return build_response

    async def _prepare_request(
        self, question: str, files: list[UploadFile]
    ) -> tuple[str, list[UploadedDocument]]:
        clean_question = " ".join(question.strip().split())
        if not clean_question:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="question must not be empty",
            )
        return clean_question, await self._read_documents(files)

    def _log_cache_event(
        self,
        event_name: str,
        request_id: str,
        cache_key: str,
        user_id: str | None,
        file_count: int,
        related_document_count: int,
    ) -> None:
        logger.info(
            "%s request_id=%s cache_key=%s user_id=%s file_count=%s related_document_count=%s",
            event_name,
            request_id,
            cache_key,
            user_id or "anonymous",
            file_count,
            related_document_count,
        )

    async def _read_documents(self, files: list[UploadFile]) -> list[UploadedDocument]:
        if len(files) > self._settings.max_upload_files:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"at most {self._settings.max_upload_files} PDF files are allowed",
            )

        documents: list[UploadedDocument] = []
        for file in files:
            filename = file.filename or "uploaded.pdf"
            content_type = file.content_type or "application/octet-stream"
            if not filename.lower().endswith(".pdf") or content_type not in {
                "application/pdf",
                "application/octet-stream",
            }:
                raise HTTPException(
                    status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                    detail=f"{filename} is not a PDF",
                )
            content = await file.read()
            if len(content) > self._settings.max_upload_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"{filename} exceeds max upload size",
                )
            documents.append(
                UploadedDocument(
                    filename=filename,
                    content_type=content_type,
                    size_bytes=len(content),
                    sha256=hashlib.sha256(content).hexdigest(),
                    content=content,
                )
            )
        return documents

