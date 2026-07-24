# Evidence Policy

## Decision

The chatbot should not rely on the model internal knowledge as an implicit fallback when uploaded documents are missing or when retrieval finds no relevant evidence.

The MVP can still return a deterministic or provider-generated answer, but the answer must be explicit about the available evidence state:

- no documents were uploaded;
- documents were uploaded, but no relevant evidence was found;
- relevant document chunks were found and used as context.

This keeps the fact-checking promise honest: users should know whether an answer is grounded in uploaded sources or whether the uploaded sources did not support the answer.

## Rationale

LLM internal knowledge is not a controlled source. It can be outdated, incomplete, hallucinated, or inconsistent across providers and model versions. In a fact-checking workflow, silently using that knowledge would blur the line between verified evidence and model prior knowledge.

Keeping internal knowledge out of the implicit fallback path gives the backend clearer product and architecture boundaries:

- retrieval decides which evidence is available;
- generation answers using that evidence or states that evidence is missing;
- fact-checking surfaces only source material that actually matched the request;
- future knowledge sources can be added as explicit retrievers instead of hidden model behavior.

## Online Search Extension

If uploaded documentation is missing or insufficient, a future version can add online search as an explicit retrieval source. This should be a deliberate feature, not an accidental side effect of model knowledge.

A production-ready online-search extension should:

- be enabled by configuration and policy, not always on by default;
- run only when the product flow allows external sources;
- return source URLs, titles, snippets, retrieval timestamps, and provider metadata;
- distinguish uploaded-document evidence from online evidence in the API response;
- cache search results with short TTLs and respect robots, rate limits, and provider terms;
- let the generation prompt cite or mention the retrieved online sources;
- log which external sources were used for auditability.

This keeps the system extensible while preserving traceability. If the application later needs to answer beyond uploaded PDFs, online search can become another `Retriever` implementation or a separate retrieval stage in the DAG.

## MVP Behavior

For the current MVP:

- when no PDFs are uploaded, `related_documents` remains empty and the model context should state that no uploaded evidence is available;
- when PDFs are uploaded but no chunk matches the question, `related_documents` remains empty and the model context should state that uploaded documents did not contain matching evidence;
- when chunks match, only those chunks are sent as evidence context to generation and returned for fact-checking.

The implementation avoids sending unrelated document text to the LLM and exposes an explicit evidence status in the API contract, so the UI and prompts can distinguish no-upload from no-match.

## API Shape

Responses include a small evidence summary:

```json
{
  "evidence_status": "documents_uploaded_but_no_matches",
  "uploaded_document_count": 2,
  "matched_document_count": 0,
  "external_sources_used": false
}
```

Suggested status values:

- `no_documents_uploaded`
- `documents_uploaded_but_no_matches`
- `document_evidence_found`
- `external_evidence_found`
- `mixed_document_and_external_evidence`

This keeps downstream clients and audit logs explicit without requiring database persistence in the MVP.
