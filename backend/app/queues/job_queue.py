import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol, TypeVar

from app.models.chat import ChatJobResponse, ChatJobStatus, ChatPipelineResult

logger = logging.getLogger(__name__)

T = TypeVar("T")
ChatJobFactory = Callable[[], Awaitable[tuple[ChatPipelineResult, bool]]]


class JobQueue(Protocol):
    async def execute(self, key: str, factory: Callable[[], Awaitable[T]]) -> T: ...


class BackgroundJobQueue(Protocol):
    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    async def submit(
        self, job_id: str, request_id: str, factory: ChatJobFactory
    ) -> ChatJobResponse: ...

    async def get(self, job_id: str) -> ChatJobResponse | None: ...


class InMemoryJobQueue:
    """Coalesces identical in-process work while keeping the queue interface replaceable."""

    def __init__(self) -> None:
        self._inflight: dict[str, asyncio.Task[T]] = {}
        self._guard = asyncio.Lock()

    async def execute(self, key: str, factory: Callable[[], Awaitable[T]]) -> T:
        async with self._guard:
            task = self._inflight.get(key)
            if task is None:
                task = asyncio.create_task(factory())
                self._inflight[key] = task

        try:
            return await task
        finally:
            if task.done():
                async with self._guard:
                    if self._inflight.get(key) is task:
                        self._inflight.pop(key, None)


@dataclass(frozen=True)
class _QueuedChatJob:
    job_id: str
    factory: ChatJobFactory


class InMemoryBackgroundJobQueue:
    """Single-process worker queue for MVP async chat jobs.

    The public contract mirrors cloud queue semantics: submit immutable work,
    poll status, and let the worker write a terminal result. The implementation
    is intentionally not durable and should be replaced by SQS/PubSub/Service Bus
    plus external result storage in production.
    """

    def __init__(self) -> None:
        self._jobs: dict[str, ChatJobResponse] = {}
        self._queue: asyncio.Queue[_QueuedChatJob] = asyncio.Queue()
        self._guard = asyncio.Lock()
        self._worker_task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._run(), name="chat-job-worker")

    async def stop(self) -> None:
        if self._worker_task is None:
            return
        self._worker_task.cancel()
        try:
            await self._worker_task
        except asyncio.CancelledError:
            pass
        self._worker_task = None

    async def submit(
        self, job_id: str, request_id: str, factory: ChatJobFactory
    ) -> ChatJobResponse:
        record = ChatJobResponse(
            job_id=job_id,
            request_id=request_id,
            status=ChatJobStatus.queued,
        )
        async with self._guard:
            self._jobs[job_id] = record
        await self._queue.put(_QueuedChatJob(job_id=job_id, factory=factory))
        logger.info("job_queued job_id=%s request_id=%s", job_id, request_id)
        return record

    async def get(self, job_id: str) -> ChatJobResponse | None:
        async with self._guard:
            return self._jobs.get(job_id)

    async def _set_record(self, record: ChatJobResponse) -> None:
        async with self._guard:
            self._jobs[record.job_id] = record

    async def _run(self) -> None:
        while True:
            queued_job = await self._queue.get()
            current = await self.get(queued_job.job_id)
            if current is None:
                self._queue.task_done()
                continue
            await self._set_record(
                current.model_copy(update={"status": ChatJobStatus.running})
            )
            logger.info(
                "job_running job_id=%s request_id=%s", current.job_id, current.request_id
            )
            try:
                result, cache_hit = await queued_job.factory()
            except Exception as exc:
                await self._set_record(
                    current.model_copy(
                        update={"status": ChatJobStatus.failed, "error": str(exc)}
                    )
                )
                logger.exception(
                    "job_failed job_id=%s request_id=%s", current.job_id, current.request_id
                )
            else:
                await self._set_record(
                    current.model_copy(
                        update={
                            "status": ChatJobStatus.completed,
                            "cache_hit": cache_hit,
                            "result": result,
                        }
                    )
                )
                logger.info(
                    "job_completed job_id=%s request_id=%s cache_hit=%s",
                    current.job_id,
                    current.request_id,
                    cache_hit,
                )
            finally:
                self._queue.task_done()


