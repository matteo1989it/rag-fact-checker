import pytest

from app.models.chat import (
    ChatPipelineInput,
    EvidenceStatus,
    IngestedDocument,
    UploadedDocument,
)
from app.pipeline.nodes import (
    ChatDagPipeline,
    FactCheckingNode,
    GenerationNode,
    IngestionNode,
    RetrievalNode,
    build_evidence_summary,
)
from app.services.llm import MockLlmClient


@pytest.mark.asyncio
async def test_pipeline_nodes_run_isolated(pdf_bytes):
    document = UploadedDocument(
        filename="assignment.pdf",
        content_type="application/pdf",
        size_bytes=len(pdf_bytes),
        sha256="abc123",
        content=pdf_bytes,
    )
    ingestion = IngestionNode()
    ingested = await ingestion.run([document])
    assert ingested[0].filename == "assignment.pdf"

    retrieval = RetrievalNode()
    chunks = await retrieval.run("backend cache", ingested)
    assert chunks[0].document_id == ingested[0].document_id
    assert chunks[0].match_count == 2
    assert chunks[0].matched_terms == ["backend", "cache"]
    assert chunks[0].page_number == 1

    generation = GenerationNode(MockLlmClient())
    evidence_summary = build_evidence_summary(
        uploaded_document_count=1, retrieved_document_count=len(chunks)
    )
    answer = await generation.run("backend cache", chunks, evidence_summary)
    assert "Risposta mock deterministica" in answer

    fact_checking = FactCheckingNode()
    related = await fact_checking.run(chunks)
    assert related[0].filename == "assignment.pdf"
    assert related[0].match_count == chunks[0].match_count


@pytest.mark.asyncio
async def test_retrieval_returns_only_documents_with_real_matches():
    documents = [
        IngestedDocument(
            document_id="doc-relevant",
            filename="backend.pdf",
            content_type="application/pdf",
            size_bytes=120,
            sha256="abc",
            text_preview="Backend cache locking evidence for the chatbot assignment.",
        ),
        IngestedDocument(
            document_id="doc-unrelated",
            filename="astronomy.pdf",
            content_type="application/pdf",
            size_bytes=140,
            sha256="def",
            text_preview="Stars planets and telescopes with no matching business context.",
        ),
    ]

    chunks = await RetrievalNode().run("backend cache", documents)

    assert [chunk.document_id for chunk in chunks] == ["doc-relevant"]
    assert chunks[0].matched_terms == ["backend", "cache"]
    assert chunks[0].match_count == 2


@pytest.mark.asyncio
async def test_retrieval_returns_empty_without_overlap():
    documents = [
        IngestedDocument(
            document_id="doc-1",
            filename="source.pdf",
            content_type="application/pdf",
            size_bytes=120,
            sha256="abc",
            text_preview="Invoices payments and contract renewals.",
        )
    ]

    chunks = await RetrievalNode().run("backend cache", documents)

    assert chunks == []


@pytest.mark.asyncio
async def test_full_dag_pipeline(pdf_bytes):
    pipeline = ChatDagPipeline(
        ingestion_node=IngestionNode(),
        retrieval_node=RetrievalNode(),
        generation_node=GenerationNode(MockLlmClient()),
        fact_checking_node=FactCheckingNode(),
    )
    result = await pipeline.run(
        ChatPipelineInput(
            question="backend cache",
            documents=[
                UploadedDocument(
                    filename="source.pdf",
                    content_type="application/pdf",
                    size_bytes=len(pdf_bytes),
                    sha256="def456",
                    content=pdf_bytes,
                )
            ],
        )
    )

    assert result.processing_steps == ["ingestion", "retrieval", "generation", "fact_checking"]
    assert result.related_documents[0].filename == "source.pdf"
    assert result.related_documents[0].match_count == 2
    assert result.related_documents[0].page_number == 1



@pytest.mark.asyncio
async def test_full_dag_pipeline_marks_uploaded_documents_without_matches(pdf_factory):
    pipeline = ChatDagPipeline(
        ingestion_node=IngestionNode(),
        retrieval_node=RetrievalNode(),
        generation_node=GenerationNode(MockLlmClient()),
        fact_checking_node=FactCheckingNode(),
    )
    result = await pipeline.run(
        ChatPipelineInput(
            question="backend cache",
            documents=[
                UploadedDocument(
                    filename="unrelated.pdf",
                    content_type="application/pdf",
                    size_bytes=10,
                    sha256="abc",
                    content=pdf_factory("Invoices payments and procurement notes."),
                )
            ],
        )
    )

    assert result.related_documents == []
    assert result.evidence_summary.status == EvidenceStatus.documents_uploaded_but_no_matches
    assert result.evidence_summary.uploaded_document_count == 1
    assert result.evidence_summary.retrieved_document_count == 0


@pytest.mark.asyncio
async def test_full_dag_pipeline_marks_missing_documents():
    pipeline = ChatDagPipeline(
        ingestion_node=IngestionNode(),
        retrieval_node=RetrievalNode(),
        generation_node=GenerationNode(MockLlmClient()),
        fact_checking_node=FactCheckingNode(),
    )
    result = await pipeline.run(ChatPipelineInput(question="backend cache"))

    assert result.related_documents == []
    assert result.evidence_summary.status == EvidenceStatus.no_documents_uploaded
    assert result.evidence_summary.uploaded_document_count == 0
    assert result.evidence_summary.retrieved_document_count == 0
