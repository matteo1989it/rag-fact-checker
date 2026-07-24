from enum import StrEnum

from pydantic import BaseModel, Field


class UploadedDocument(BaseModel):
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    content: bytes = Field(repr=False)


class IngestedChunk(BaseModel):
    text: str
    page_number: int | None = None
    chunk_index: int = 0


class IngestedDocument(BaseModel):
    document_id: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    text_preview: str
    chunks: list[IngestedChunk] = Field(default_factory=list)
    page_count: int | None = None


class RetrievedChunk(BaseModel):
    document_id: str
    filename: str
    snippet: str
    score: float
    matched_terms: list[str] = Field(default_factory=list)
    match_count: int = 0
    page_number: int | None = None
    chunk_index: int = 0


class RelatedDocument(BaseModel):
    document_id: str
    filename: str
    snippet: str
    score: float
    reason: str
    matched_terms: list[str] = Field(default_factory=list)
    match_count: int = 0
    page_number: int | None = None
    chunk_index: int = 0


class EvidenceStatus(StrEnum):
    no_documents_uploaded = "no_documents_uploaded"
    documents_uploaded_but_no_matches = "documents_uploaded_but_no_matches"
    document_evidence_found = "document_evidence_found"


class EvidenceSummary(BaseModel):
    status: EvidenceStatus
    uploaded_document_count: int
    retrieved_document_count: int
    external_sources_used: bool = False


class ChatPipelineInput(BaseModel):
    question: str
    user_id: str | None = None
    documents: list[UploadedDocument] = Field(default_factory=list)


class ChatPipelineResult(BaseModel):
    answer: str
    related_documents: list[RelatedDocument]
    processing_steps: list[str]
    evidence_summary: EvidenceSummary


class ChatResponse(BaseModel):
    request_id: str
    answer: str
    cache_hit: bool
    related_documents: list[RelatedDocument]
    processing_steps: list[str]
    evidence_summary: EvidenceSummary


class ChatJobStatus(StrEnum):
    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"


class ChatJobCreateResponse(BaseModel):
    job_id: str
    request_id: str
    status: ChatJobStatus
    status_url: str
    cache_hit: bool = False


class ChatJobResponse(BaseModel):
    job_id: str
    request_id: str
    status: ChatJobStatus
    cache_hit: bool = False
    result: ChatPipelineResult | None = None
    error: str | None = None
