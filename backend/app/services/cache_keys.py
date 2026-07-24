import hashlib
import json
import re

from app.models.chat import UploadedDocument


def normalize_question(question: str) -> str:
    return re.sub(r"\s+", " ", question.strip().lower())


def build_chat_cache_key(question: str, documents: list[UploadedDocument]) -> str:
    payload = {
        "question": normalize_question(question),
        "documents": sorted(
            [{"filename": doc.filename, "sha256": doc.sha256} for doc in documents],
            key=lambda item: (item["filename"], item["sha256"]),
        ),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "chat:" + hashlib.sha256(encoded).hexdigest()
