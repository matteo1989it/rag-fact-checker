import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Protocol

import redis.asyncio as redis

from app.core.config import Settings
from app.models.chat import ChatPipelineResult

logger = logging.getLogger(__name__)


class ResponseCache(Protocol):
    async def get(self, key: str) -> ChatPipelineResult | None: ...

    async def set(self, key: str, value: ChatPipelineResult, ttl_seconds: int) -> None: ...


class LockManager(Protocol):
    @asynccontextmanager
    async def lock(self, key: str, ttl_seconds: int) -> AsyncIterator[None]: ...


class InMemoryResponseCache:
    def __init__(self) -> None:
        self._values: dict[str, tuple[float, ChatPipelineResult]] = {}
        self._guard = asyncio.Lock()

    async def get(self, key: str) -> ChatPipelineResult | None:
        async with self._guard:
            item = self._values.get(key)
            if item is None:
                return None
            expires_at, value = item
            if expires_at < time.monotonic():
                self._values.pop(key, None)
                return None
            return value

    async def set(self, key: str, value: ChatPipelineResult, ttl_seconds: int) -> None:
        async with self._guard:
            self._values[key] = (time.monotonic() + ttl_seconds, value)


class InMemoryLockManager:
    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}
        self._guard = asyncio.Lock()

    @asynccontextmanager
    async def lock(self, key: str, ttl_seconds: int) -> AsyncIterator[None]:
        del ttl_seconds
        async with self._guard:
            lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            yield


class RedisResponseCache:
    def __init__(self, redis_client: redis.Redis) -> None:
        self._redis = redis_client

    async def get(self, key: str) -> ChatPipelineResult | None:
        raw = await self._redis.get(key)
        if raw is None:
            return None
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return ChatPipelineResult.model_validate_json(raw)

    async def set(self, key: str, value: ChatPipelineResult, ttl_seconds: int) -> None:
        await self._redis.set(key, value.model_dump_json(), ex=ttl_seconds)


class RedisLockManager:
    def __init__(self, redis_client: redis.Redis) -> None:
        self._redis = redis_client

    @asynccontextmanager
    async def lock(self, key: str, ttl_seconds: int) -> AsyncIterator[None]:
        lock_key = f"lock:{key}"
        token = uuid.uuid4().hex
        deadline = time.monotonic() + ttl_seconds
        acquired = False
        while time.monotonic() < deadline:
            acquired = bool(await self._redis.set(lock_key, token, nx=True, ex=ttl_seconds))
            if acquired:
                break
            await asyncio.sleep(0.05)
        if not acquired:
            raise TimeoutError(f"Could not acquire lock for {key}")
        try:
            yield
        finally:
            script = """
            if redis.call("get", KEYS[1]) == ARGV[1] then
                return redis.call("del", KEYS[1])
            end
            return 0
            """
            await self._redis.eval(script, 1, lock_key, token)


def _memory_cache_stack() -> tuple[ResponseCache, LockManager, None]:
    return InMemoryResponseCache(), InMemoryLockManager(), None


async def build_cache_and_locks(
    settings: Settings,
) -> tuple[ResponseCache, LockManager, redis.Redis | None]:
    if not settings.redis_url:
        if settings.app_env.lower() == "production":
            raise RuntimeError("REDIS_URL is required when APP_ENV=production")
        logger.warning("Redis URL is not configured; using in-memory cache and locks")
        return _memory_cache_stack()

    client = redis.from_url(settings.redis_url, encoding="utf-8", decode_responses=True)
    try:
        await client.ping()
    except Exception as exc:
        await client.aclose()
        if settings.app_env.lower() == "production":
            raise RuntimeError("Redis is required when APP_ENV=production") from exc
        logger.warning("Redis is unavailable; using in-memory cache and locks", exc_info=exc)
        return _memory_cache_stack()
    return RedisResponseCache(client), RedisLockManager(client), client
