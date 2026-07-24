import asyncio
import logging

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio
async def test_health_check(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_chat_with_question_only(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/chat", data={"question": "What does this system do?"})

    assert response.status_code == 200
    body = response.json()
    assert body["cache_hit"] is False
    assert "What does this system do?" in body["answer"]
    assert body["related_documents"] == []
    assert body["evidence_summary"] == {
        "status": "no_documents_uploaded",
        "uploaded_document_count": 0,
        "retrieved_document_count": 0,
        "external_sources_used": False,
    }


@pytest.mark.asyncio
async def test_chat_with_pdf_upload(app, pdf_bytes):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/chat",
            data={"question": "backend cache"},
            files={"files": ("brief.pdf", pdf_bytes, "application/pdf")},
        )

    assert response.status_code == 200
    body = response.json()
    related_document = body["related_documents"][0]
    assert related_document["filename"] == "brief.pdf"
    assert related_document["page_number"] == 1
    assert related_document["match_count"] == 2
    assert related_document["matched_terms"] == ["backend", "cache"]
    assert "Backend cache locking evidence" in related_document["snippet"]
    assert body["processing_steps"] == ["ingestion", "retrieval", "generation", "fact_checking"]
    assert body["evidence_summary"]["status"] == "document_evidence_found"
    assert body["evidence_summary"]["uploaded_document_count"] == 1
    assert body["evidence_summary"]["retrieved_document_count"] == 1


@pytest.mark.asyncio
async def test_chat_filters_unrelated_uploaded_documents(app, pdf_factory):
    relevant_pdf = pdf_factory("Backend cache locking evidence for the chatbot assignment.")
    unrelated_pdf = pdf_factory("Invoices, renewals, and procurement policy notes.")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/chat",
            data={"question": "backend cache"},
            files=[
                ("files", ("backend.pdf", relevant_pdf, "application/pdf")),
                ("files", ("finance.pdf", unrelated_pdf, "application/pdf")),
            ],
        )

    assert response.status_code == 200
    body = response.json()
    assert [document["filename"] for document in body["related_documents"]] == ["backend.pdf"]
    assert body["evidence_summary"]["status"] == "document_evidence_found"
    assert body["evidence_summary"]["uploaded_document_count"] == 2
    assert body["evidence_summary"]["retrieved_document_count"] == 1


@pytest.mark.asyncio
async def test_chat_marks_uploaded_documents_without_matches(app, pdf_factory):
    unrelated_pdf = pdf_factory("Invoices, renewals, and procurement policy notes.")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/chat",
            data={"question": "backend cache"},
            files={"files": ("finance.pdf", unrelated_pdf, "application/pdf")},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["related_documents"] == []
    assert body["evidence_summary"] == {
        "status": "documents_uploaded_but_no_matches",
        "uploaded_document_count": 1,
        "retrieved_document_count": 0,
        "external_sources_used": False,
    }
    assert "non ho trovato evidenze correlate" in body["answer"]


@pytest.mark.asyncio
async def test_repeated_question_uses_cache(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        first = await client.post("/api/chat", data={"question": "Repeatable question"})
        second = await client.post("/api/chat", data={"question": "Repeatable question"})

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["cache_hit"] is False
    assert second.json()["cache_hit"] is True
    assert first.json()["answer"] == second.json()["answer"]


@pytest.mark.asyncio
async def test_concurrent_same_question_is_consistent(counting_app):
    app, llm_client = counting_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        responses = await asyncio.gather(
            *[
                client.post("/api/chat", data={"question": "Concurrent cache question"})
                for _ in range(8)
            ]
        )

    assert all(response.status_code == 200 for response in responses)
    answers = {response.json()["answer"] for response in responses}
    assert len(answers) == 1
    assert llm_client.calls == 1


@pytest.mark.asyncio
async def test_cache_events_are_logged(app, caplog):
    caplog.set_level(logging.INFO, logger="app.services.chat")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        first = await client.post("/api/chat", data={"question": "Logged cache question"})
        second = await client.post("/api/chat", data={"question": "Logged cache question"})

    assert first.status_code == 200
    assert second.status_code == 200
    messages = [record.getMessage() for record in caplog.records]
    assert any("cache_miss" in message and "request_id=" in message for message in messages)
    assert any("cache_hit" in message and "cache_key=" in message for message in messages)


@pytest.mark.asyncio
async def test_invalid_question_is_rejected(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/chat", data={"question": "   "})

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_non_pdf_file_is_rejected(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/chat",
            data={"question": "Use this file"},
            files={"files": ("notes.txt", b"not a pdf", "text/plain")},
        )

    assert response.status_code == 415


@pytest.mark.asyncio
async def test_async_chat_job_completes_with_result(app):
    await app.state.background_job_queue.start()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            create_response = await client.post(
                "/api/chat/jobs",
                data={"question": "backend cache"},
            )
            assert create_response.status_code == 202
            created = create_response.json()
            assert created["status"] == "queued"
            assert created["status_url"] == f"/api/chat/jobs/{created['job_id']}"

            job_response = None
            for _ in range(20):
                poll_response = await client.get(created["status_url"])
                assert poll_response.status_code == 200
                job_response = poll_response.json()
                if job_response["status"] == "completed":
                    break
                await asyncio.sleep(0.01)

        assert job_response is not None
        assert job_response["status"] == "completed"
        assert job_response["result"]["answer"]
        assert job_response["result"]["evidence_summary"]["status"] == "no_documents_uploaded"
        assert job_response["result"]["processing_steps"] == [
            "ingestion",
            "retrieval",
            "generation",
            "fact_checking",
        ]
    finally:
        await app.state.background_job_queue.stop()


@pytest.mark.asyncio
async def test_async_chat_job_not_found(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/chat/jobs/missing-job")

    assert response.status_code == 404
