import pytest

from app.models.chat import EvidenceStatus, EvidenceSummary, RetrievedChunk
from app.services.llm import OpenAICompatibleClient


def evidence_summary(
    status: EvidenceStatus = EvidenceStatus.document_evidence_found,
    uploaded_document_count: int = 1,
    retrieved_document_count: int = 1,
) -> EvidenceSummary:
    return EvidenceSummary(
        status=status,
        uploaded_document_count=uploaded_document_count,
        retrieved_document_count=retrieved_document_count,
    )


@pytest.mark.asyncio
async def test_ollama_provider_uses_chat_completions(monkeypatch):
    client = OpenAICompatibleClient(
        provider="ollama",
        base_url="https://ollama.example/v1",
        api_key="test-key",
        model="gemma-test",
    )
    called = {"chat": False, "responses": False}

    async def fake_chat_completion(http_client, prompt):
        del http_client
        called["chat"] = True
        assert "Question: What is in the docs?" in prompt
        assert "Evidence status: document_evidence_found" in prompt
        return {"choices": [{"message": {"content": "Answer from Ollama"}}]}

    async def fake_response(http_client, prompt):
        del http_client, prompt
        called["responses"] = True
        return {"output_text": "wrong endpoint"}

    monkeypatch.setattr(client, "_create_chat_completion", fake_chat_completion)
    monkeypatch.setattr(client, "_create_response", fake_response)

    answer = await client.generate("What is in the docs?", [], evidence_summary())

    assert answer == "Answer from Ollama"
    assert called == {"chat": True, "responses": False}


def test_extracts_responses_output_text():
    client = OpenAICompatibleClient("openai-compatible", "https://example.test/v1", "key", "model")

    assert client._extract_text({"output_text": "  Response text  "}) == "Response text"


def test_extracts_responses_output_content_items():
    client = OpenAICompatibleClient("openai-compatible", "https://example.test/v1", "key", "model")

    assert (
        client._extract_text(
            {
                "output": [
                    {
                        "content": [
                            {"type": "output_text", "text": "First"},
                            {"type": "output_text", "text": "Second"},
                        ]
                    }
                ]
            }
        )
        == "First\nSecond"
    )


def test_extracts_chat_completion_message_content():
    client = OpenAICompatibleClient("ollama", "https://example.test/v1", "key", "model")

    assert (
        client._extract_text({"choices": [{"message": {"content": "Chat completion text"}}]})
        == "Chat completion text"
    )


@pytest.mark.asyncio
async def test_prompt_includes_retrieved_chunks(monkeypatch):
    client = OpenAICompatibleClient(
        provider="ollama",
        base_url="https://ollama.example/v1",
        api_key="test-key",
        model="gemma-test",
    )

    async def fake_chat_completion(http_client, prompt):
        del http_client
        assert "Document: source.pdf" in prompt
        assert "Snippet: useful evidence" in prompt
        assert "Retrieved documents: 1" in prompt
        return {"choices": [{"message": {"content": "grounded answer"}}]}

    monkeypatch.setattr(client, "_create_chat_completion", fake_chat_completion)

    answer = await client.generate(
        "Use the document",
        [
            RetrievedChunk(
                document_id="doc-1",
                filename="source.pdf",
                snippet="useful evidence",
                score=0.9,
            )
        ],
        evidence_summary(),
    )

    assert answer == "grounded answer"


@pytest.mark.asyncio
async def test_prompt_distinguishes_uploaded_documents_without_matches(monkeypatch):
    client = OpenAICompatibleClient(
        provider="ollama",
        base_url="https://ollama.example/v1",
        api_key="test-key",
        model="gemma-test",
    )

    async def fake_chat_completion(http_client, prompt):
        del http_client
        assert "Evidence status: documents_uploaded_but_no_matches" in prompt
        assert "The user uploaded 2 document(s)" in prompt
        assert "retrieval found no relevant evidence" in prompt
        assert "No retrieved document evidence." in prompt
        return {"choices": [{"message": {"content": "limited answer"}}]}

    monkeypatch.setattr(client, "_create_chat_completion", fake_chat_completion)

    answer = await client.generate(
        "Use the document",
        [],
        evidence_summary(
            EvidenceStatus.documents_uploaded_but_no_matches,
            uploaded_document_count=2,
            retrieved_document_count=0,
        ),
    )

    assert answer == "limited answer"
