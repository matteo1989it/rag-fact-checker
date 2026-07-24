import hashlib

from app.models.chat import UploadedDocument
from app.services.cache_keys import build_chat_cache_key


def _document(filename: str, content: bytes) -> UploadedDocument:
    return UploadedDocument(
        filename=filename,
        content_type="application/pdf",
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        content=content,
    )


def test_cache_key_is_stable_for_document_order():
    first = _document("a.pdf", b"first")
    second = _document("b.pdf", b"second")

    assert build_chat_cache_key("Backend cache", [first, second]) == build_chat_cache_key(
        " backend   CACHE ", [second, first]
    )


def test_cache_key_changes_when_document_content_changes():
    original = _document("a.pdf", b"first")
    changed = _document("a.pdf", b"changed")

    assert build_chat_cache_key("Backend cache", [original]) != build_chat_cache_key(
        "Backend cache", [changed]
    )
