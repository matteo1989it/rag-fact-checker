from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.core.config import get_settings
from app.pipeline.nodes import (
    ChatDagPipeline,
    FactCheckingNode,
    GenerationNode,
    IngestionNode,
    RetrievalNode,
)
from app.queues.job_queue import InMemoryBackgroundJobQueue, InMemoryJobQueue
from app.services.cache import build_cache_and_locks
from app.services.chat import ChatService
from app.services.llm import build_llm_client


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    cache, lock_manager, redis_client = await build_cache_and_locks(settings)
    background_job_queue = InMemoryBackgroundJobQueue()
    await background_job_queue.start()
    llm_client = build_llm_client(
        provider=settings.llm_provider,
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
    )
    pipeline = ChatDagPipeline(
        ingestion_node=IngestionNode(),
        retrieval_node=RetrievalNode(),
        generation_node=GenerationNode(llm_client),
        fact_checking_node=FactCheckingNode(),
    )
    app.state.chat_service = ChatService(
        settings=settings,
        pipeline=pipeline,
        cache=cache,
        lock_manager=lock_manager,
        job_queue=InMemoryJobQueue(),
        background_job_queue=background_job_queue,
    )
    app.state.redis_client = redis_client
    app.state.background_job_queue = background_job_queue
    yield
    await background_job_queue.stop()
    if redis_client is not None:
        await redis_client.aclose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    return app


app = create_app()
