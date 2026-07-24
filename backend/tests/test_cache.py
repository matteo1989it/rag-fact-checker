import pytest

from app.core.config import Settings
from app.services.cache import InMemoryLockManager, InMemoryResponseCache, build_cache_and_locks


@pytest.mark.asyncio
async def test_cache_falls_back_to_memory_outside_production():
    cache, lock_manager, redis_client = await build_cache_and_locks(
        Settings(app_env="local", redis_url=None)
    )

    assert isinstance(cache, InMemoryResponseCache)
    assert isinstance(lock_manager, InMemoryLockManager)
    assert redis_client is None


@pytest.mark.asyncio
async def test_cache_requires_redis_in_production():
    with pytest.raises(RuntimeError, match="REDIS_URL is required"):
        await build_cache_and_locks(Settings(app_env="production", redis_url=None))
