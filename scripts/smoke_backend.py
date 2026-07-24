import asyncio

import httpx


async def main() -> None:
    async with httpx.AsyncClient(base_url="http://localhost:8000", timeout=10) as client:
        health = await client.get("/health")
        health.raise_for_status()
        chat = await client.post("/api/chat", data={"question": "Smoke test question"})
        chat.raise_for_status()
        payload = chat.json()
        assert payload["answer"]
        assert payload["processing_steps"] == [
            "ingestion",
            "retrieval",
            "generation",
            "fact_checking",
        ]


if __name__ == "__main__":
    asyncio.run(main())