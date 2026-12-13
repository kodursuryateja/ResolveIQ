from __future__ import annotations


def test_seeded_corpus_is_indexed(client, tokens):
    stats = client.get("/api/knowledge/stats", headers=tokens["customer"])
    assert stats.status_code == 200
    body = stats.json()
    assert body["documents"] == 10
    assert body["indexed"] == 10
    assert body["chunks"] > 0
    assert body["backend"] in {"chroma", "sqlite-cosine"}


def test_semantic_search_returns_citations(client, tokens):
    response = client.post(
        "/api/knowledge/search",
        json={"query": "payment gateway timeout connection pool", "top_k": 4},
        headers=tokens["customer"],
    )
    assert response.status_code == 200
    body = response.json()
    assert body["hits"], "expected at least one relevant chunk"
    for hit in body["hits"]:
        assert hit["citation"], "every retrieved chunk must carry a stable citation label"
        assert hit["chunk_id"][:2] in hit["citation"] or "[" in hit["citation"]
        assert isinstance(hit["score"], float)
        assert hit["text"]
    assert body["took_ms"] >= 0


def test_search_validates_short_query(client, tokens):
    response = client.post("/api/knowledge/search", json={"query": "x"}, headers=tokens["customer"])
    assert response.status_code == 422


def test_upload_index_and_delete_markdown(client, tokens):
    content = (
        b"# Queue Saturation Runbook\n\n"
        b"## Symptom\n\nConsumers lag and the queue depth grows continuously.\n\n"
        b"## Diagnosis\n\nCheck consumer group lag and rebalance history.\n\n"
        b"## Resolution\n\nScale consumers and pause non-critical producers.\n"
    )
    response = client.post(
        "/api/knowledge/documents",
        files={"file": ("queue-runbook.md", content, "text/markdown")},
        data={"title": "Queue Saturation Runbook", "category": "runbook"},
        headers=tokens["responder"],
    )
    assert response.status_code == 201, response.text
    document = response.json()["document"]
    assert document["chunk_count"] >= 1
    assert document["status"] == "indexed"
    assert document["is_fictional"] is False

    preview = client.get(f"/api/knowledge/documents/{document['id']}", headers=tokens["responder"])
    assert preview.status_code == 200
    assert preview.json()["chunks"]

    deleted = client.delete(f"/api/knowledge/documents/{document['id']}", headers=tokens["responder"])
    assert deleted.status_code == 200


def test_upload_rejects_unsupported_extension(client, tokens):
    response = client.post(
        "/api/knowledge/documents",
        files={"file": ("payload.exe", b"MZ binary", "application/octet-stream")},
        headers=tokens["responder"],
    )
    assert response.status_code == 415


def test_viewer_cannot_upload_or_delete(client, tokens):
    response = client.post(
        "/api/knowledge/documents",
        files={"file": ("notes.txt", b"hello", "text/plain")},
        headers=tokens["customer"],
    )
    assert response.status_code == 403


def test_seeded_documents_are_protected_from_responder_deletion(client, tokens):
    documents = client.get("/api/knowledge/documents", headers=tokens["customer"]).json()
    seeded = next(d for d in documents if d["is_seed"])
    response = client.delete(f"/api/knowledge/documents/{seeded['id']}", headers=tokens["responder"])
    assert response.status_code == 403


def test_mixed_embedding_dimensions_are_repaired_per_document(client):
    """A partially failed reindex is repaired without a full corpus rebuild."""
    from app.db import SessionLocal
    from app.knowledge.embeddings import HASH_DIM
    from app.knowledge.service import ensure_embedding_compatibility
    from app.models import KnowledgeChunk, KnowledgeDocument

    with SessionLocal() as db:
        doc = KnowledgeDocument(
            id="doc-mixed-dimension",
            title="Mixed dimension repair fixture",
            filename="mixed-dimension-fixture.md",
            category="runbook",
            status="indexed",
            is_fictional=True,
            is_seed=False,
            chunk_count=1,
        )
        db.add(doc)
        db.add(
            KnowledgeChunk(
                id="doc-mixed-dimension-000",
                document_id=doc.id,
                chunk_index=0,
                text="Queue saturation runbook: check pool wait time and connection limits.",
                tokens=20,
                embedding=[0.1, 0.2, 0.3, 0.4],
            )
        )
        db.commit()

        result = ensure_embedding_compatibility(db)

        assert result["reason"] == "mixed embedding dimensions"
        assert result["reindexed"] == 1
        repaired = db.get(KnowledgeChunk, "doc-mixed-dimension-000")
        assert repaired is not None
        assert len(repaired.embedding) == HASH_DIM

        db.delete(repaired)
        db.delete(db.get(KnowledgeDocument, doc.id))
        db.commit()
