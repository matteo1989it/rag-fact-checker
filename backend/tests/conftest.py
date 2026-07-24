from io import BytesIO

import pytest
from fastapi import FastAPI
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.api.routes import router
from app.core.config import Settings
from app.pipeline.nodes import (
    ChatDagPipeline,
    FactCheckingNode,
    GenerationNode,
    IngestionNode,
    RetrievalNode,
)
from app.queues.job_queue import InMemoryBackgroundJobQueue, InMemoryJobQueue
from app.services.cache import InMemoryLockManager, InMemoryResponseCache
from app.services.chat import ChatService
from app.services.llm import MockLlmClient


@pytest.fixture
def app() -> FastAPI:
    settings = Settings(redis_url=None, max_upload_bytes=1024 * 1024)
    pipeline = ChatDagPipeline(
        ingestion_node=IngestionNode(),
        retrieval_node=RetrievalNode(),
        generation_node=GenerationNode(MockLlmClient()),
        fact_checking_node=FactCheckingNode(),
    )
    test_app = FastAPI()
    test_app.include_router(router)
    background_job_queue = InMemoryBackgroundJobQueue()
    test_app.state.chat_service = ChatService(
        settings=settings,
        pipeline=pipeline,
        cache=InMemoryResponseCache(),
        lock_manager=InMemoryLockManager(),
        job_queue=InMemoryJobQueue(),
        background_job_queue=background_job_queue,
    )
    test_app.state.background_job_queue = background_job_queue
    return test_app


@pytest.fixture
def pdf_factory():
    def build_pdf(text: str) -> bytes:
        writer = PdfWriter()
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        font_ref = writer._add_object(font)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
        )
        stream = DecodedStreamObject()
        escaped_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream.set_data(f"BT /F1 12 Tf 72 720 Td ({escaped_text}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)

        output = BytesIO()
        writer.write(output)
        return output.getvalue()

    return build_pdf


@pytest.fixture
def pdf_bytes(pdf_factory) -> bytes:
    return pdf_factory("Backend cache locking evidence for the chatbot assignment.")


class CountingLlmClient:
    def __init__(self) -> None:
        self.calls = 0

    async def generate(self, question, chunks, evidence_summary):
        del chunks, evidence_summary
        self.calls += 1
        return f"counted answer for {question}"


@pytest.fixture
def counting_app() -> tuple[FastAPI, CountingLlmClient]:
    settings = Settings(redis_url=None, max_upload_bytes=1024 * 1024)
    llm_client = CountingLlmClient()
    pipeline = ChatDagPipeline(
        ingestion_node=IngestionNode(),
        retrieval_node=RetrievalNode(),
        generation_node=GenerationNode(llm_client),
        fact_checking_node=FactCheckingNode(),
    )
    test_app = FastAPI()
    test_app.include_router(router)
    background_job_queue = InMemoryBackgroundJobQueue()
    test_app.state.chat_service = ChatService(
        settings=settings,
        pipeline=pipeline,
        cache=InMemoryResponseCache(),
        lock_manager=InMemoryLockManager(),
        job_queue=InMemoryJobQueue(),
        background_job_queue=background_job_queue,
    )
    test_app.state.background_job_queue = background_job_queue
    return test_app, llm_client
