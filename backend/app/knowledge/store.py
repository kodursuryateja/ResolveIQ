"""Vector store: ChromaDB primary, SQLite cosine fallback.

Both backends receive the same pre-computed embeddings, so switching backends
never changes the retrieval semantics — only the index implementation.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import KnowledgeChunk, KnowledgeDocument
from .embeddings import cosine

logger = logging.getLogger("resolveiq.vectorstore")

COLLECTION = settings.knowledge_collection


@dataclass
class Candidate:
    chunk_id: str
    document_id: str
    title: str
    category: str
    chunk_index: int
    text: str
    score: float
    is_fictional: bool


class _EmbeddingFunction:
    """Adapter used only if Chroma invokes the EF itself (we normally pass vectors)."""

    def __init__(self) -> None:
        from .embeddings import EmbeddingService

        self._service = EmbeddingService()

    def __call__(self, input):  # noqa: A002 - Chroma protocol
        return self._service.embed_documents(list(input))

    @staticmethod
    def name() -> str:
        return "resolveiq-embedding"

    def get_config(self) -> dict:
        return {"backend": "resolveiq"}

    @staticmethod
    def build_from_config(config: dict) -> "_EmbeddingFunction":
        return _EmbeddingFunction()

    @staticmethod
    def is_legacy() -> bool:
        return False


class VectorStore:
    def __init__(self) -> None:
        self.backend = "sqlite-cosine"
        self._collection = None
        self._client = None
        preference = (settings.knowledge_backend or "auto").strip().lower()
        if preference in {"sqlite", "sqlite-cosine", "cosine"}:
            # Chunks and embeddings are stored in PostgreSQL/SQLite; skipping
            # Chroma saves memory and needs no persistent disk on free hosts.
            logger.info("vector store: sqlite-cosine (configured)")
            return
        try:
            import chromadb
            from chromadb.config import Settings as ChromaSettings

            Path(settings.chroma_dir).mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(
                path=settings.chroma_dir,
                settings=ChromaSettings(anonymized_telemetry=False, allow_reset=True),
            )
            self._collection = self._client.get_or_create_collection(
                name=COLLECTION,
                metadata={"hnsw:space": "cosine"},
                embedding_function=_EmbeddingFunction(),
            )
            self.backend = "chroma"
        except Exception as exc:  # pragma: no cover - environment dependent
            logger.warning("ChromaDB unavailable (%s); using SQLite cosine fallback", exc)
            self._collection = None

    def recreate(self) -> None:
        """Drop and recreate the collection.

        Required when the embedding backend changes (for example when a Gemini
        key is added to a stack previously indexed with the 512-dimension hashing
        fallback): a Chroma collection has a fixed vector dimension.  The
        authoritative chunk text lives in the relational database, so the index
        is rebuilt without deleting business data.
        """
        if self._client is None:
            return
        try:
            try:
                self._client.delete_collection(COLLECTION)
            except Exception:  # collection may not exist yet
                pass
            self._collection = self._client.get_or_create_collection(
                name=COLLECTION,
                metadata={"hnsw:space": "cosine"},
                embedding_function=_EmbeddingFunction(),
            )
            logger.info("vector collection recreated for changed embedding backend")
        except Exception as exc:  # pragma: no cover
            logger.warning("vector collection recreate failed: %s", exc)
            self._collection = None

    # ------------------------------------------------------------------ #
    def upsert(
        self,
        *,
        document_id: str,
        title: str,
        category: str,
        chunks: list[dict],
        embeddings: list[list[float]],
        is_fictional: bool,
    ) -> None:
        if self._collection is None or not chunks:
            return
        try:
            self._collection.upsert(
                ids=[c["chunk_id"] for c in chunks],
                documents=[c["text"] for c in chunks],
                embeddings=embeddings,
                metadatas=[
                    {
                        "document_id": document_id,
                        "title": title,
                        "category": category,
                        "chunk_index": int(c["chunk_index"]),
                        "is_fictional": bool(is_fictional),
                    }
                    for c in chunks
                ],
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("Chroma upsert failed, relying on SQLite index: %s", exc)

    def delete(self, document_id: str) -> None:
        if self._collection is None:
            return
        try:
            self._collection.delete(where={"document_id": document_id})
        except Exception as exc:  # pragma: no cover
            logger.warning("Chroma delete failed: %s", exc)

    def reset(self) -> None:
        if self._collection is None:
            return
        try:
            ids = self._collection.get(include=[]).get("ids", [])
            if ids:
                self._collection.delete(ids=ids)
        except Exception as exc:  # pragma: no cover
            logger.warning("Chroma reset failed: %s", exc)

    # ------------------------------------------------------------------ #
    def query(
        self,
        db: Session,
        embedding: list[float],
        *,
        top_k: int,
        category: str | None = None,
        document_id: str | None = None,
    ) -> list[Candidate]:
        if self._collection is not None:
            hits = self._chroma_query(embedding, top_k=top_k, category=category, document_id=document_id)
            if hits:
                return hits
        return self._sqlite_query(db, embedding, top_k=top_k, category=category, document_id=document_id)

    def _chroma_query(self, embedding, *, top_k, category, document_id) -> list[Candidate]:
        where = None
        clauses = []
        if category:
            clauses.append({"category": category})
        if document_id:
            clauses.append({"document_id": document_id})
        if len(clauses) == 1:
            where = clauses[0]
        elif clauses:
            where = {"$and": clauses}
        try:
            res = self._collection.query(
                query_embeddings=[embedding],
                n_results=max(1, top_k),
                where=where,
                include=["documents", "metadatas", "distances"],
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("Chroma query failed: %s", exc)
            return []

        out: list[Candidate] = []
        ids = (res.get("ids") or [[]])[0]
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        for i, cid in enumerate(ids):
            meta = metas[i] if i < len(metas) and metas[i] else {}
            distance = float(dists[i]) if i < len(dists) else 1.0
            score = max(0.0, min(1.0, 1.0 - distance))  # cosine distance → similarity
            out.append(
                Candidate(
                    chunk_id=cid,
                    document_id=str(meta.get("document_id", "")),
                    title=str(meta.get("title", "Untitled")),
                    category=str(meta.get("category", "general")),
                    chunk_index=int(meta.get("chunk_index", 0) or 0),
                    text=docs[i] if i < len(docs) else "",
                    score=round(score, 4),
                    is_fictional=bool(meta.get("is_fictional", True)),
                )
            )
        return out

    def _sqlite_query(self, db, embedding, *, top_k, category, document_id) -> list[Candidate]:
        stmt = select(KnowledgeChunk).join(KnowledgeDocument)
        if category:
            stmt = stmt.where(KnowledgeDocument.category == category)
        if document_id:
            stmt = stmt.where(KnowledgeChunk.document_id == document_id)
        rows = db.scalars(stmt.limit(6000)).all()
        scored: list[Candidate] = []
        for row in rows:
            if not row.embedding:
                continue
            doc = row.document
            scored.append(
                Candidate(
                    chunk_id=row.id,
                    document_id=row.document_id,
                    title=doc.title,
                    category=doc.category,
                    chunk_index=row.chunk_index,
                    text=row.text,
                    score=round(cosine(embedding, row.embedding), 4),
                    is_fictional=doc.is_fictional,
                )
            )
        scored.sort(key=lambda c: c.score, reverse=True)
        return scored[:top_k]


_store: VectorStore | None = None


def get_vector_store() -> VectorStore:
    global _store
    if _store is None:
        _store = VectorStore()
    return _store
