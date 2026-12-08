from datetime import datetime, timezone
from doc_agent.storage import (
    init_db, upsert_document, insert_chunks, chunk_text,
    list_documents, get_chunks_for_doc, get_document_text,
    set_summary, get_summary,
    set_cached_answer, get_cached_answer,
    delete_document
)

def test_storage_roundtrip_document_and_chunks():
    init_db()
    created = datetime.now(timezone.utc).isoformat(timespec="seconds")
    doc_id = upsert_document("profile", created)

    text = "Hello world.\n\nThis is a test document.\nIt has multiple lines."
    chunks = chunk_text(text, max_chars=40, overlap=5)
    assert len(chunks) >= 1

    insert_chunks(doc_id, chunks)

    docs = list_documents()
    assert any(name == "profile" for name, _ in docs)

    stored = get_document_text("profile")
    assert stored is not None
    assert "Hello world" in stored

    ch = get_chunks_for_doc("profile")
    assert len(ch) == len(chunks)
    # tokens_list is list[str]
    assert isinstance(ch[0][3], list)

def test_summary_cache():
    init_db()
    created = datetime.now(timezone.utc).isoformat(timespec="seconds")
    upsert_document("doc1", created)

    assert get_summary("doc1") is None
    set_summary("doc1", "short summary")
    assert get_summary("doc1") == "short summary"

def test_qa_cache():
    init_db()
    created = datetime.now(timezone.utc).isoformat(timespec="seconds")
    upsert_document("doc2", created)

    q = "What is important?"
    assert get_cached_answer("doc2", q) is None
    set_cached_answer("doc2", q, "Answer A")
    assert get_cached_answer("doc2", q) == "Answer A"

def test_delete_document_cleans_up():
    init_db()
    created = datetime.now(timezone.utc).isoformat(timespec="seconds")
    doc_id = upsert_document("todelete", created)
    insert_chunks(doc_id, ["chunk one", "chunk two"])
    set_summary("todelete", "summary")
    set_cached_answer("todelete", "q", "a")

    delete_document("todelete")

    assert get_document_text("todelete") is None
    assert get_summary("todelete") is None
    assert get_cached_answer("todelete", "q") is None


def test_reupload_clears_summary_and_cached_answers():
    init_db()
    doc_id = upsert_document("cv", "2026-12-08T00:00:00+00:00")
    insert_chunks(doc_id, ["I work at Company A."])
    set_summary("cv", "Works at Company A.")
    set_cached_answer("cv", "Where do I work?", "Company A [chunk 0]")

    # Another document, whose saved results must survive
    other_id = upsert_document("other", "2026-12-08T00:00:00+00:00")
    insert_chunks(other_id, ["I work somewhere else."])
    set_summary("other", "Works somewhere else.")
    set_cached_answer("other", "Where do I work?", "Somewhere else [chunk 0]")

    # Same name, new content
    doc_id = upsert_document("cv", "2026-12-09T00:00:00+00:00")
    insert_chunks(doc_id, ["I work at Company B."])

    assert get_summary("cv") is None
    assert get_cached_answer("cv", "Where do I work?") is None
    assert get_summary("other") == "Works somewhere else."
    assert get_cached_answer("other", "Where do I work?") == "Somewhere else [chunk 0]"
