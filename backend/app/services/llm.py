import logging
from typing import Protocol

import httpx

from app.models.chat import EvidenceStatus, EvidenceSummary, RetrievedChunk

logger = logging.getLogger(__name__)


class LlmClient(Protocol):
    async def generate(
        self, question: str, chunks: list[RetrievedChunk], evidence_summary: EvidenceSummary
    ) -> str: ...


def format_evidence_instruction(evidence_summary: EvidenceSummary) -> str:
    if evidence_summary.status == EvidenceStatus.no_documents_uploaded:
        return "No documents were uploaded. State that no uploaded evidence is available."
    if evidence_summary.status == EvidenceStatus.documents_uploaded_but_no_matches:
        return (
            f"The user uploaded {evidence_summary.uploaded_document_count} document(s), "
            "but retrieval found no relevant evidence for the question. "
            "Do not imply that the uploaded documents support the answer."
        )
    return (
        f"Use the {evidence_summary.retrieved_document_count} retrieved document(s) as the "
        "available evidence and mention when evidence is limited."
    )


class MockLlmClient:
    async def generate(
        self, question: str, chunks: list[RetrievedChunk], evidence_summary: EvidenceSummary
    ) -> str:
        if evidence_summary.status == EvidenceStatus.document_evidence_found:
            source_line = f" Ho considerato {len(chunks)} documento/i correlato/i."
        elif evidence_summary.status == EvidenceStatus.documents_uploaded_but_no_matches:
            source_line = (
                f" Sono stati caricati {evidence_summary.uploaded_document_count} documento/i, "
                "ma non ho trovato evidenze correlate alla domanda."
            )
        else:
            source_line = " Non sono stati forniti documenti di riferimento."
        normalized = " ".join(question.strip().split())
        return (
            "Risposta mock deterministica: "
            f"la domanda e '{normalized}'.{source_line} "
            "Usa la sezione documenti correlati per verificare le affermazioni."
        )


class OpenAICompatibleClient:
    def __init__(self, provider: str, base_url: str, api_key: str, model: str) -> None:
        self._provider = provider.lower()
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model

    async def generate(
        self, question: str, chunks: list[RetrievedChunk], evidence_summary: EvidenceSummary
    ) -> str:
        context = "\n\n".join(self._format_chunk(chunk) for chunk in chunks)
        evidence_instruction = format_evidence_instruction(evidence_summary)
        prompt = (
            "Answer the user question using only explicit evidence context when available. "
            "Keep the answer concise and be transparent about missing evidence.\n\n"
            f"Evidence status: {evidence_summary.status}\n"
            f"Uploaded documents: {evidence_summary.uploaded_document_count}\n"
            f"Retrieved documents: {evidence_summary.retrieved_document_count}\n"
            f"Instruction: {evidence_instruction}\n\n"
            f"Question: {question}\n\nContext:\n{context or 'No retrieved document evidence.'}"
        )
        async with httpx.AsyncClient(timeout=30) as client:
            if self._provider == "ollama":
                payload = await self._create_chat_completion(client, prompt)
                return self._extract_text(payload)

            try:
                payload = await self._create_response(client, prompt)
                text = self._extract_text(payload)
                if text != "The configured LLM provider returned an empty response.":
                    return text
                logger.warning("LLM responses endpoint returned no text")
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code not in {404, 405}:
                    raise
                logger.info("Responses endpoint unavailable; falling back to chat completions")

            payload = await self._create_chat_completion(client, prompt)
            return self._extract_text(payload)

    def _format_chunk(self, chunk: RetrievedChunk) -> str:
        page = chunk.page_number if chunk.page_number is not None else "unknown"
        return f"Document: {chunk.filename}\nPage: {page}\nSnippet: {chunk.snippet}"

    async def _create_response(self, client: httpx.AsyncClient, prompt: str) -> dict:
        response = await client.post(
            f"{self._base_url}/responses",
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={"model": self._model, "input": prompt, "store": False},
        )
        response.raise_for_status()
        return response.json()

    async def _create_chat_completion(self, client: httpx.AsyncClient, prompt: str) -> dict:
        response = await client.post(
            f"{self._base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={
                "model": self._model,
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a concise assistant for document fact-checking.",
                    },
                    {"role": "user", "content": prompt},
                ],
                "stream": False,
            },
        )
        response.raise_for_status()
        return response.json()

    def _extract_text(self, payload: dict) -> str:
        output_text = payload.get("output_text")
        if isinstance(output_text, str) and output_text.strip():
            return output_text.strip()

        output = payload.get("output")
        if isinstance(output, list):
            parts: list[str] = []
            for item in output:
                if not isinstance(item, dict):
                    continue
                content = item.get("content")
                if isinstance(content, list):
                    for content_item in content:
                        if isinstance(content_item, dict):
                            text = content_item.get("text")
                            if isinstance(text, str) and text.strip():
                                parts.append(text.strip())
                elif isinstance(content, str) and content.strip():
                    parts.append(content.strip())
            if parts:
                return "\n".join(parts)

        choices = payload.get("choices")
        if isinstance(choices, list):
            for choice in choices:
                if not isinstance(choice, dict):
                    continue
                message = choice.get("message")
                if isinstance(message, dict):
                    content = message.get("content")
                    if isinstance(content, str) and content.strip():
                        return content.strip()
                text = choice.get("text")
                if isinstance(text, str) and text.strip():
                    return text.strip()

        logger.warning("LLM provider returned no extractable text. Payload keys: %s", list(payload))
        return "The configured LLM provider returned an empty response."


def build_llm_client(provider: str, base_url: str, api_key: str, model: str) -> LlmClient:
    if provider.lower() in {"openai", "openai-compatible", "ollama"}:
        return OpenAICompatibleClient(
            provider=provider,
            base_url=base_url,
            api_key=api_key,
            model=model,
        )
    return MockLlmClient()
