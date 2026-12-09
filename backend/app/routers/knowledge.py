"""Enterprise knowledge base endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..knowledge.service import (
    delete_document,
    get_document,
    ingest_bytes,
    reindex_document,
    search,
    seed_knowledge,
    stats,
)
from ..models import KnowledgeChunk, KnowledgeDocument, User
from ..schemas import (
    DocumentOut,
    DocumentPreview,
    KnowledgeHit,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
    MessageResponse,
    UploadResponse,
)
from ..security import get_current_user, rate_limiter, require
from ..services.access import (
    can_access_document,
    document_query_for,
    require_org,
    role_of,
)
from ..services.audit import audit

router = APIRouter(prefix="/knowledge", tags=["Enterprise knowledge"])


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(
    db: Session = Depends(get_db),
    user: User = Depends(require("knowledge:read")),
    category: str | None = None,
):
    stmt = document_query_for(user, db).order_by(KnowledgeDocument.created_at.desc())
    if category:
        stmt = stmt.where(KnowledgeDocument.category == category)
    return [DocumentOut.model_validate(d) for d in db.scalars(stmt).all()]


@router.get("/stats")
def knowledge_stats(
    db: Session = Depends(get_db),
    user: User = Depends(require("knowledge:read")),
):
    return stats(db)


@router.get("/documents/{document_id}", response_model=DocumentPreview)
def preview_document(
    document_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require("knowledge:read")),
):
    doc = get_document(db, document_id)
    if doc is None or not can_access_document(user, doc):
        raise HTTPException(status_code=404, detail="Document not found")
    chunks = db.scalars(
        select(KnowledgeChunk)
        .where(KnowledgeChunk.document_id == document_id)
        .order_by(KnowledgeChunk.chunk_index)
    ).all()
    base = DocumentOut.model_validate(doc).model_dump()
    return DocumentPreview(
        **base,
        text_preview=doc.text_preview,
        chunks=[
            {"chunk_index": c.chunk_index, "id": c.id, "text": c.text, "tokens": c.tokens}
            for c in chunks
        ],
    )


@router.post("/documents", response_model=UploadResponse, status_code=201)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    category: str = Form(default="general"),
    visibility: str = Form(default="org"),
    db: Session = Depends(get_db),
    user: User = Depends(require("knowledge:write")),
):
    if not rate_limiter.allow(f"upload:{user.id}"):
        raise HTTPException(status_code=429, detail="Upload rate limit reached")
    org_id = require_org(user)
    filename = file.filename or "upload.txt"
    suffix = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix not in settings.allowed_suffixes:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type '{suffix}'. Allowed: {', '.join(sorted(settings.allowed_suffixes))}",
        )
    content = await file.read(settings.max_upload_bytes + 1)
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds {settings.max_upload_bytes // (1024 * 1024)}MB",
        )
    try:
        doc = ingest_bytes(
            db,
            filename=filename,
            content=content,
            title=title or filename.rsplit(".", 1)[0],
            category=category,
            uploaded_by=user.id,
            is_fictional=False,
            org_id=org_id,
            visibility=visibility if visibility in {"public", "org", "restricted"} else "org",
            allowed_roles=["admin", "responder", "approver"] if visibility == "restricted" else [],
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Ingestion failed: {str(exc)[:200]}") from exc

    audit(
        db, actor=user.email, actor_role=user.role, action="knowledge.upload",
        resource_type="knowledge_document", resource_id=doc.id,
        detail=f"{doc.filename} · {doc.chunk_count} chunks · status={doc.status}",
        ip=request.client.host if request.client else None,
    )
    if doc.status == "failed":
        raise HTTPException(status_code=422, detail=f"Indexing failed: {doc.error}")
    return UploadResponse(
        document=DocumentOut.model_validate(doc),
        message=f"{doc.chunk_count} chunks indexed",
    )


@router.delete("/documents/{document_id}", response_model=MessageResponse)
def remove_document(
    document_id: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require("knowledge:write")),
):
    doc = get_document(db, document_id)
    if doc is None or not can_access_document(user, doc):
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.is_seed and user.role != "admin":
        raise HTTPException(
            status_code=403, detail="Only an administrator may delete seeded demonstration documents"
        )
    title = doc.title
    delete_document(db, document_id)
    audit(
        db, actor=user.email, actor_role=user.role, action="knowledge.delete",
        resource_type="knowledge_document", resource_id=document_id, detail=title,
        ip=request.client.host if request.client else None, org_id=user.org_id,
    )
    return MessageResponse(message=f"Deleted '{title}' and removed its vectors")


@router.post("/documents/{document_id}/reindex", response_model=DocumentOut)
def reindex(
    document_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require("knowledge:write")),
):
    doc = reindex_document(db, document_id)
    if doc is None or not can_access_document(user, doc):
        raise HTTPException(status_code=404, detail="Document not found")
    audit(
        db, actor=user.email, actor_role=user.role, action="knowledge.reindex",
        resource_type="knowledge_document", resource_id=document_id,
        detail=f"status={doc.status} chunks={doc.chunk_count}", org_id=user.org_id,
    )
    return DocumentOut.model_validate(doc)


@router.post("/search", response_model=KnowledgeSearchResponse)
def semantic_search(
    payload: KnowledgeSearchRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require("knowledge:read")),
):
    if not rate_limiter.allow(f"search:{user.id}"):
        raise HTTPException(status_code=429, detail="Search rate limit reached")
    result = search(
        db, payload.query, top_k=payload.top_k, category=payload.category,
        document_id=payload.document_id, org_id=user.org_id, role=role_of(user),
    )
    return KnowledgeSearchResponse(
        query=result["query"],
        hits=[KnowledgeHit(**h) for h in result["hits"]],
        took_ms=result["took_ms"],
        backend=result["backend"],
    )


@router.post("/reseed", response_model=MessageResponse)
def reseed(
    db: Session = Depends(get_db),
    user: User = Depends(require("knowledge:write")),
):
    if user.role not in {"admin"}:
        raise HTTPException(status_code=403, detail="Only an administrator may reseed the shared corpus")
    result = seed_knowledge(db, force=True)
    audit(
        db, actor=user.email, actor_role=user.role, action="knowledge.reseed",
        resource_type="knowledge_document", detail=str(result), org_id=user.org_id,
    )
    return MessageResponse(message="Fictional demonstration corpus re-indexed", detail=result)
