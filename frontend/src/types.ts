export interface RelatedDocument {
  document_id: string;
  filename: string;
  snippet: string;
  score: number;
  reason: string;
  matched_terms: string[];
  match_count: number;
  page_number: number | null;
  chunk_index: number;
}

export type EvidenceStatus =
  | "no_documents_uploaded"
  | "documents_uploaded_but_no_matches"
  | "document_evidence_found";

export interface EvidenceSummary {
  status: EvidenceStatus;
  uploaded_document_count: number;
  retrieved_document_count: number;
  external_sources_used: boolean;
}

export interface ChatResponse {
  request_id: string;
  answer: string;
  cache_hit: boolean;
  related_documents: RelatedDocument[];
  processing_steps: string[];
  evidence_summary: EvidenceSummary;
}

export type ChatJobStatus = "queued" | "running" | "completed" | "failed";

export interface ChatJobCreateResponse {
  job_id: string;
  request_id: string;
  status: ChatJobStatus;
  status_url: string;
  cache_hit: boolean;
}

export interface ChatJobResponse {
  job_id: string;
  request_id: string;
  status: ChatJobStatus;
  cache_hit: boolean;
  result: {
    answer: string;
    related_documents: RelatedDocument[];
    processing_steps: string[];
    evidence_summary: EvidenceSummary;
  } | null;
  error: string | null;
}
