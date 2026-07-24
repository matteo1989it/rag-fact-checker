import re
from io import BytesIO
from typing import Protocol

from pypdf import PdfReader

from app.models.chat import (
    ChatPipelineInput,
    ChatPipelineResult,
    EvidenceStatus,
    EvidenceSummary,
    IngestedChunk,
    IngestedDocument,
    RelatedDocument,
    RetrievedChunk,
    UploadedDocument,
)
from app.services.llm import LlmClient
from app.services.tracing import trace_step

_TOKEN_PATTERN = re.compile(r"\b\w{3,}\b", re.UNICODE)
_CHUNK_SIZE = 900
_MAX_DOCUMENT_CHARS = 20_000
_SNIPPET_SIZE = 700


def _tokenize(text: str) -> set[str]:
    return {match.group(0).lower() for match in _TOKEN_PATTERN.finditer(text)}


def _normalize_text(text: str) -> str:
    return " ".join(text.split())


def _split_text(text: str, chunk_size: int = _CHUNK_SIZE) -> list[str]:
    normalized = _normalize_text(text)
    if not normalized:
        return []
    return [
        normalized[index : index + chunk_size]
        for index in range(0, len(normalized), chunk_size)
    ]


class Retriever(Protocol):
    async def retrieve(
        self, question: str, documents: list[IngestedDocument]
    ) -> list[RetrievedChunk]: ...


class IngestionNode:
    async def run(self, documents: list[UploadedDocument]) -> list[IngestedDocument]:
        ingested: list[IngestedDocument] = []
        for index, document in enumerate(documents, start=1):
            chunks, page_count = self._extract_pdf_chunks(document.content)
            text_preview = chunks[0].text[:_SNIPPET_SIZE] if chunks else ""
            ingested.append(
                IngestedDocument(
                    document_id=f"doc-{index}-{document.sha256[:12]}",
                    filename=document.filename,
                    content_type=document.content_type,
                    size_bytes=document.size_bytes,
                    sha256=document.sha256,
                    text_preview=text_preview,
                    chunks=chunks,
                    page_count=page_count,
                )
            )
        return ingested

    def _extract_pdf_chunks(self, content: bytes) -> tuple[list[IngestedChunk], int | None]:
        try:
            reader = PdfReader(BytesIO(content))
            chunks: list[IngestedChunk] = []
            consumed_chars = 0
            for page_number, page in enumerate(reader.pages, start=1):
                page_text = _normalize_text(page.extract_text() or "")
                if not page_text:
                    continue
                remaining_chars = max(_MAX_DOCUMENT_CHARS - consumed_chars, 0)
                if remaining_chars == 0:
                    break
                page_text = page_text[:remaining_chars]
                consumed_chars += len(page_text)
                for text in _split_text(page_text):
                    chunks.append(
                        IngestedChunk(
                            text=text,
                            page_number=page_number,
                            chunk_index=len(chunks),
                        )
                    )

            if chunks:
                return chunks, len(reader.pages)
            return (
                [
                    IngestedChunk(
                        text="PDF uploaded, but no extractable text was found.",
                        page_number=None,
                        chunk_index=0,
                    )
                ],
                len(reader.pages),
            )
        except Exception:
            return (
                [
                    IngestedChunk(
                        text="PDF uploaded, but text extraction failed in MVP parser.",
                        page_number=None,
                        chunk_index=0,
                    )
                ],
                None,
            )


class LexicalRetriever:
    async def retrieve(
        self, question: str, documents: list[IngestedDocument]
    ) -> list[RetrievedChunk]:
        if not documents:
            return []

        question_terms = _tokenize(question)
        if not question_terms:
            return []

        best_chunks: list[RetrievedChunk] = []
        for document in documents:
            best_chunk: RetrievedChunk | None = None
            source_chunks = document.chunks or [IngestedChunk(text=document.text_preview)]
            for chunk in source_chunks:
                matched_terms = sorted(question_terms & _tokenize(chunk.text))
                if not matched_terms:
                    continue

                match_count = len(matched_terms)
                score = min(1.0, match_count / len(question_terms))
                candidate = RetrievedChunk(
                    document_id=document.document_id,
                    filename=document.filename,
                    snippet=chunk.text[:_SNIPPET_SIZE],
                    score=round(score, 2),
                    matched_terms=matched_terms,
                    match_count=match_count,
                    page_number=chunk.page_number,
                    chunk_index=chunk.chunk_index,
                )
                if best_chunk is None or candidate.score > best_chunk.score:
                    best_chunk = candidate

            if best_chunk is not None:
                best_chunks.append(best_chunk)

        return sorted(best_chunks, key=lambda item: item.score, reverse=True)


class RetrievalNode:
    def __init__(self, retriever: Retriever | None = None) -> None:
        self._retriever = retriever or LexicalRetriever()

    async def run(self, question: str, documents: list[IngestedDocument]) -> list[RetrievedChunk]:
        return await self._retriever.retrieve(question=question, documents=documents)


class GenerationNode:
    def __init__(self, llm_client: LlmClient) -> None:
        self._llm_client = llm_client

    async def run(
        self, question: str, chunks: list[RetrievedChunk], evidence_summary: EvidenceSummary
    ) -> str:
        return await self._llm_client.generate(
            question=question, chunks=chunks, evidence_summary=evidence_summary
        )


class FactCheckingNode:
    async def run(self, chunks: list[RetrievedChunk]) -> list[RelatedDocument]:
        related_documents: list[RelatedDocument] = []
        for chunk in chunks:
            location = f" on page {chunk.page_number}" if chunk.page_number is not None else ""
            related_documents.append(
                RelatedDocument(
                    document_id=chunk.document_id,
                    filename=chunk.filename,
                    snippet=chunk.snippet,
                    score=chunk.score,
                    reason=f"Matched query terms{location}: {', '.join(chunk.matched_terms)}.",
                    matched_terms=chunk.matched_terms,
                    match_count=chunk.match_count,
                    page_number=chunk.page_number,
                    chunk_index=chunk.chunk_index,
                )
            )
        return related_documents


def build_evidence_summary(
    uploaded_document_count: int, retrieved_document_count: int
) -> EvidenceSummary:
    if uploaded_document_count == 0:
        status = EvidenceStatus.no_documents_uploaded
    elif retrieved_document_count == 0:
        status = EvidenceStatus.documents_uploaded_but_no_matches
    else:
        status = EvidenceStatus.document_evidence_found
    return EvidenceSummary(
        status=status,
        uploaded_document_count=uploaded_document_count,
        retrieved_document_count=retrieved_document_count,
    )


class ChatDagPipeline:
    def __init__(
        self,
        ingestion_node: IngestionNode,
        retrieval_node: RetrievalNode,
        generation_node: GenerationNode,
        fact_checking_node: FactCheckingNode,
    ) -> None:
        self._ingestion_node = ingestion_node
        self._retrieval_node = retrieval_node
        self._generation_node = generation_node
        self._fact_checking_node = fact_checking_node

    async def run(self, data: ChatPipelineInput) -> ChatPipelineResult:
        steps: list[str] = []
        async with trace_step("ingestion", document_count=len(data.documents)):
            ingested = await self._ingestion_node.run(data.documents)
        steps.append("ingestion")
        async with trace_step("retrieval", document_count=len(ingested)):
            chunks = await self._retrieval_node.run(data.question, ingested)
        steps.append("retrieval")
        evidence_summary = build_evidence_summary(
            uploaded_document_count=len(data.documents), retrieved_document_count=len(chunks)
        )
        async with trace_step(
            "generation", chunk_count=len(chunks), evidence_status=evidence_summary.status
        ):
            answer = await self._generation_node.run(
                data.question, chunks, evidence_summary
            )
        steps.append("generation")
        async with trace_step("fact_checking", chunk_count=len(chunks)):
            related_documents = await self._fact_checking_node.run(chunks)
        steps.append("fact_checking")
        return ChatPipelineResult(
            answer=answer,
            related_documents=related_documents,
            processing_steps=steps,
            evidence_summary=evidence_summary,
        )
