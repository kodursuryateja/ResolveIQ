"""Enterprise knowledge service: ingestion, indexing, retrieval, citations."""

from __future__ import annotations

import hashlib
import io
import logging
import os
import re
import time
import uuid
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import KnowledgeChunk, KnowledgeDocument
from .embeddings import EmbeddingService, detect_injection, sanitize_untrusted
from .seed_docs import SEED_DOCUMENTS
from .store import get_vector_store

logger = logging.getLogger("resolveiq.knowledge")

ALLOWED_MIME = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

_embedding_service: EmbeddingService | None = None


def embedding_service() -> EmbeddingService:
    global _embedding_service
    if _embedding_service is None:
        _embedding_service = EmbeddingService()
    return _embedding_service


def reset_embedding_service() -> None:
    global _embedding_service
    _embedding_service = None


# --------------------------------------------------------------------------- #
# Text extraction & chunking
# --------------------------------------------------------------------------- #
def extract_text(filename: str, content: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in settings.allowed_suffixes:
        raise ValueError(f"Unsupported file type '{suffix}'")
    if len(content) > settings.max_upload_bytes:
        raise ValueError(f"File exceeds the {settings.max_upload_bytes // (1024 * 1024)}MB limit")
    if not content.strip():
        raise ValueError("File is empty")

    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise ValueError("Encrypted PDFs are not supported")
        pages = []
        for page in reader.pages[:200]:
            try:
                pages.append(page.extract_text() or "")
            except Exception:
                continue
        text = "\n\n".join(pages)
    elif suffix == ".docx":
        import docx

        document = docx.Document(io.BytesIO(content))
        text = "\n".join(p.text for p in document.paragraphs)
    else:
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            text = content.decode("latin-1", errors="replace")

    text = text.replace("\x00", " ").strip()
    if len(text) < 20:
        raise ValueError("No usable text could be extracted from the file")
    return text


def chunk_text(text: str, size: int | None = None, overlap: int | None = None) -> list[str]:
    """Paragraph-aware chunking with character overlap."""
    size = size or settings.chunk_size
    overlap = overlap or settings.chunk_overlap
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        if len(para) > size:
            if current:
                chunks.append(current.strip())
                current = ""
            start = 0
            while start < len(para):
                chunks.append(para[start : start + size].strip())
                start += size - overlap
            continue
        if len(current) + len(para) + 2 <= size:
            current = f"{current}\n\n{para}".strip()
        else:
            if current:
                chunks.append(current.strip())
            # carry overlap from the tail of the previous chunk
            tail = current[-overlap:] if current and overlap else ""
            current = f"{tail}\n\n{para}".strip()
    if current:
        chunks.append(current.strip())
    return [c for c in chunks if len(c) > 20]


def checksum(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


# --------------------------------------------------------------------------- #
# Indexing
# --------------------------------------------------------------------------- #
def index_document(db: Session, doc: KnowledgeDocument, text: str) -> KnowledgeDocument:
    doc.status = "indexing"
    db.commit()
    store = get_vector_store()
    try:
        db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.document_id == doc.id))
        chunks = chunk_text(text)
        if not chunks:
            raise ValueError("Document produced no indexable chunks")
        embeddings = embedding_service().embed_documents(chunks)
        payload = []
        for idx, (chunk, vector) in enumerate(zip(chunks, embeddings)):
            chunk_id = f"{doc.id}-{idx:03d}"
            db.add(
                KnowledgeChunk(
                    id=chunk_id,
                    document_id=doc.id,
                    chunk_index=idx,
                    text=chunk,
                    tokens=max(1, len(chunk) // 4),
                    embedding=vector,
                )
            )
            payload.append({"chunk_id": chunk_id, "chunk_index": idx, "text": chunk})
        doc.chunk_count = len(chunks)
        doc.text_preview = text[:2500]
        doc.status = "indexed"
        doc.error = None
        db.commit()
        store.upsert(
            document_id=doc.id,
            title=doc.title,
            category=doc.category,
            chunks=payload,
            embeddings=embeddings,
            is_fictional=doc.is_fictional,
        )
        return doc
    except Exception as exc:
        db.rollback()
        doc = db.get(KnowledgeDocument, doc.id) or doc
        doc.status = "failed"
        doc.error = str(exc)[:500]
        db.commit()
        logger.warning("indexing failed for %s: %s", doc.title, exc)
        return doc


def ingest_bytes(
    db: Session,
    *,
    filename: str,
    content: bytes,
    title: str | None = None,
    category: str = "general",
    uploaded_by: str | None = None,
    is_fictional: bool = True,
    org_id: str | None = None,
    visibility: str = "org",
    allowed_roles: list[str] | None = None,
) -> KnowledgeDocument:
    text = extract_text(filename, content)
    digest = checksum(content)
    existing = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.checksum == digest,
            KnowledgeDocument.org_id == org_id,
        )
    )
    if existing and existing.status == "indexed":
        return existing

    doc = KnowledgeDocument(
        title=(title or Path(filename).stem)[:200],
        category=(category or "general")[:60],
        filename=os.path.basename(filename)[:250],
        mime=ALLOWED_MIME.get(Path(filename).suffix.lower(), "text/plain"),
        size_bytes=len(content),
        checksum=digest,
        uploaded_by=uploaded_by,
        is_fictional=is_fictional,
        org_id=org_id,
        visibility=visibility if visibility in {"public", "org", "restricted"} else "org",
        allowed_roles=list(allowed_roles or []),
        status="pending",
        text_preview=text[:2500],
    )
    db.add(doc)
    db.commit()
    return index_document(db, doc, text)


def seed_knowledge(db: Session, *, force: bool = False) -> dict:
    """Seed the fictional corpus exactly once (idempotent)."""
    existing_seed = db.scalar(
        select(func.count(KnowledgeDocument.id)).where(KnowledgeDocument.is_seed.is_(True))
    )
    if existing_seed and not force:
        return {"seeded": False, "documents": int(existing_seed)}

    if force:
        for doc in db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.is_seed.is_(True))).all():
            delete_document(db, doc.id)

    created = 0
    for spec in SEED_DOCUMENTS:
        body = spec["body"]
        digest = hashlib.sha256(body.encode()).hexdigest()
        if db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.checksum == digest)):
            continue
        doc = KnowledgeDocument(
            title=spec["title"],
            category=spec["category"],
            filename=spec["filename"],
            mime=ALLOWED_MIME.get(Path(spec["filename"]).suffix.lower(), "text/markdown"),
            size_bytes=len(body.encode()),
            checksum=digest,
            is_seed=True,
            is_fictional=True,
            org_id=None,
            visibility="public",
            allowed_roles=[],
            status="pending",
        )
        db.add(doc)
        db.commit()
        index_document(db, doc, body)
        created += 1
    return {"seeded": True, "documents": created}


def delete_document(db: Session, document_id: str) -> bool:
    doc = db.get(KnowledgeDocument, document_id)
    if doc is None:
        return False
    get_vector_store().delete(document_id)
    db.delete(doc)
    db.commit()
    return True


def reindex_document(db: Session, document_id: str) -> KnowledgeDocument | None:
    doc = db.get(KnowledgeDocument, document_id)
    if doc is None:
        return None
    text = doc.text_preview
    chunks = db.scalars(
        select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc.id).order_by(KnowledgeChunk.chunk_index)
    ).all()
    if chunks:
        text = "\n\n".join(c.text for c in chunks)
    return index_document(db, doc, text)


def ensure_embedding_compatibility(db: Session) -> dict:
    """Keep one embedding dimension across the stored chunks and Chroma.

    The stack may first run without a Gemini key (512-dimension hashing
    embeddings) and later gain one (3072-dimension Gemini embeddings).  Chroma
    fixes a collection's dimension, so retrieval would fail after the switch.
    Chunk text is authoritative in PostgreSQL/SQLite, therefore the index is
    rebuilt without touching business records or the database volume.

    A provider rate limit can also interrupt a rebuild halfway through.  In
    that case only the documents with mismatched vectors are reindexed, so a
    transient failure never forces the whole corpus through the provider again.
    """
    total = int(db.scalar(select(func.count(KnowledgeChunk.id))) or 0)
    if total == 0:
        return {"reindexed": 0, "reason": "empty index"}
    sample = db.scalar(select(KnowledgeChunk).limit(1))
    if sample is None or not sample.embedding:
        return {"reindexed": 0, "reason": "no stored embedding"}
    service = embedding_service()
    try:
        # Strict: a transient provider failure must not be mistaken for a
        # deliberate switch to the hashing backend, which would trigger a
        # destructive reindex of every document.
        probe = service.embed_query("embedding dimension probe", strict=True)
    except Exception as exc:  # provider unavailable or rate limited
        logger.warning("embedding compatibility probe failed; leaving index untouched: %s", exc)
        return {"reindexed": 0, "reason": "probe failed"}
    probe_dim = len(probe)

    mismatched: set[str] = set()
    rows = db.execute(
        select(KnowledgeChunk.id, KnowledgeChunk.document_id, KnowledgeChunk.embedding)
        .execution_options(yield_per=200)
    )
    for _chunk_id, document_id, embedding in rows:
        if not embedding or len(embedding) != probe_dim:
            mismatched.add(document_id)

    if not mismatched:
        return {"reindexed": 0, "reason": "dimensions match", "dimension": probe_dim}

    backend_changed = len(sample.embedding) != probe_dim
    if backend_changed:
        logger.warning(
            "embedding dimension changed (%s -> %s); rebuilding knowledge index",
            len(sample.embedding), probe_dim,
        )
        get_vector_store().recreate()
        target_ids = [doc.id for doc in db.scalars(select(KnowledgeDocument)).all()]
        reason = "embedding backend changed"
    else:
        logger.warning(
            "repairing %s document(s) with mixed embedding dimensions",
            len(mismatched),
        )
        target_ids = list(mismatched)
        reason = "mixed embedding dimensions"

    reindexed = 0
    for document_id in target_ids:
        doc = reindex_document(db, document_id)
        if doc is not None and doc.status == "indexed":
            reindexed += 1
    return {
        "reindexed": reindexed,
        "documents": len(target_ids),
        "dimension": probe_dim,
        "reason": reason,
    }


# --------------------------------------------------------------------------- #
# Retrieval
# --------------------------------------------------------------------------- #
def _accessible_document_ids(db: Session, org_id: str | None, role: str | None) -> set[str]:
    """Document ACL used both by the API and by the agent's RAG tool."""
    from ..security import normalize_role

    role = normalize_role(role)
    stmt = select(KnowledgeDocument.id)
    if role in {"admin", "responder", "approver"}:
        stmt = stmt.where(
            (KnowledgeDocument.org_id == org_id)
            | (KnowledgeDocument.org_id.is_(None))
            | (KnowledgeDocument.visibility == "public")
        )
    elif role in {"customer", "vendor"}:
        stmt = stmt.where(
            (KnowledgeDocument.org_id.is_(None)) | (KnowledgeDocument.visibility == "public")
        )
    elif org_id:
        # Background/system context: the tenant's own documents plus shared seed data.
        stmt = stmt.where(
            (KnowledgeDocument.org_id == org_id) | (KnowledgeDocument.org_id.is_(None))
        )
    else:
        stmt = stmt.where(KnowledgeDocument.org_id.is_(None))
    return {row for row in db.scalars(stmt).all()}


def search(
    db: Session,
    query: str,
    *,
    top_k: int | None = None,
    category: str | None = None,
    document_id: str | None = None,
    org_id: str | None = None,
    role: str | None = None,
) -> dict:
    started = time.perf_counter()
    top_k = max(1, min(top_k or settings.retrieval_top_k, 12))
    allowed = _accessible_document_ids(db, org_id, role)
    service = embedding_service()
    vector = service.embed_query(query)
    candidates = get_vector_store().query(
        db, vector, top_k=max(top_k * 4, 24), category=category, document_id=document_id
    )
    hits = []
    for c in candidates:
        if c.document_id not in allowed:
            continue
        if c.score < settings.retrieval_min_score:
            continue
        injection = detect_injection(c.text)
        hits.append(
            {
                "chunk_id": c.chunk_id,
                "document_id": c.document_id,
                "document_title": c.title,
                "category": c.category,
                "chunk_index": c.chunk_index,
                "text": sanitize_untrusted(c.text, 1400),
                "score": c.score,
                "is_fictional": c.is_fictional,
                "citation": citation_label(c.title, c.chunk_index, c.chunk_id),
                "injection_suspected": bool(injection),
            }
        )
        if len(hits) >= top_k:
            break
    return {
        "query": query,
        "hits": hits,
        "took_ms": int((time.perf_counter() - started) * 1000),
        "backend": get_vector_store().backend + ("" if service.backend == "deterministic-hashing" else "+gemini-embeddings"),
    }


def citation_label(title: str, chunk_index: int, chunk_id: str) -> str:
    return f"{title} §{chunk_index + 1} [{chunk_id}]"


def get_document(db: Session, document_id: str) -> KnowledgeDocument | None:
    return db.get(KnowledgeDocument, document_id)


def stats(db: Session) -> dict:
    docs = db.scalar(select(func.count(KnowledgeDocument.id))) or 0
    chunks = db.scalar(select(func.count(KnowledgeChunk.id))) or 0
    indexed = db.scalar(
        select(func.count(KnowledgeDocument.id)).where(KnowledgeDocument.status == "indexed")
    ) or 0
    return {
        "documents": int(docs),
        "indexed": int(indexed),
        "chunks": int(chunks),
        "backend": get_vector_store().backend,
        "embeddings": embedding_service().backend,
    }
