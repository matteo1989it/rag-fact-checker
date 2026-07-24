import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

logger = logging.getLogger(__name__)


@asynccontextmanager
async def trace_step(step_name: str, **attributes: object) -> AsyncIterator[None]:
    started_at = time.perf_counter()
    logger.info("trace_start step=%s attrs=%s", step_name, attributes)
    try:
        yield
    except Exception:
        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        logger.exception("trace_failed step=%s duration_ms=%s", step_name, duration_ms)
        raise
    else:
        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        logger.info("trace_end step=%s duration_ms=%s", step_name, duration_ms)
