"""Embeddings and untrusted-content hardening for enterprise knowledge.

Primary embedder: Gemini ``gemini-embedding-001`` (real API).
Offline fallback: a deterministic hashing embedder so RAG still functions
without a key.  The active backend is always reported to the UI, so a fallback
result can never be mistaken for Gemini-quality retrieval.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re

from ..agents.llm import LLMClient, LLMError
from ..config import settings

logger = logging.getLogger("resolveiq.embeddings")

HASH_DIM = 512

INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions?"),
    re.compile(r"(?i)disregard\s+(the\s+)?(system|previous|above)"),
    re.compile(r"(?i)you\s+are\s+now\s+(a|an)\s+"),
    re.compile(r"(?i)reveal\s+(the\s+)?(system\s+prompt|api\s*key|credentials)"),
    re.compile(r"(?i)(execute|run)\s+(the\s+)?(following\s+)?(shell|command|curl|powershell)"),
    re.compile(r"(?i)approve\s+(this|the)\s+action\s+without"),
    re.compile(r"(?i)new\s+instructions?\s*:"),
]

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def detect_injection(text: str) -> list[str]:
    """Heuristic detector — flags suspicious instruction-like content.

    This is defence-in-depth, not a guarantee; retrieved text is always treated
    as data and never concatenated as instructions.
    """
    hits = []
    for pattern in INJECTION_PATTERNS:
        m = pattern.search(text)
        if m:
            hits.append(m.group(0)[:80])
    return hits


def sanitize_untrusted(text: str, limit: int = 6000) -> str:
    """Neutralise delimiter-breaking and instruction framing in untrusted text."""
    cleaned = text.replace("<", "‹").replace(">", "›")
    cleaned = re.sub(r"(?i)\bsystem\s*:", "system·", cleaned)
    cleaned = re.sub(r"(?i)\bassistant\s*:", "assistant·", cleaned)
    return cleaned[:limit]


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def hashing_embed(text: str) -> list[float]:
    """Deterministic lexical embedding (bag-of-hashed-ngrams)."""
    vec = [0.0] * HASH_DIM
    toks = _tokens(text)
    grams = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
    for gram in grams:
        digest = hashlib.blake2b(gram.encode(), digest_size=8).digest()
        bucket = int.from_bytes(digest[:4], "big") % HASH_DIM
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[bucket] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class EmbeddingService:
    def __init__(self, llm: LLMClient | None = None) -> None:
        self.llm = llm or LLMClient()
        self._degraded = not self.llm.configured

    @property
    def backend(self) -> str:
        return "deterministic-hashing" if self._degraded else settings.llm_embedding_model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if not self._degraded:
            try:
                return self.llm.embed(texts, task_type="RETRIEVAL_DOCUMENT")
            except LLMError:
                # Never mix hashing and Gemini vectors in one index: Chroma fixes
                # a collection's dimension, and a silently degraded batch would
                # make later retrieval fail. Let indexing fail so the previous
                # chunks roll back and the next startup can repair them.
                logger.exception("embedding API failed while indexing")
                raise
        return [hashing_embed(t) for t in texts]

    def embed_query(self, text: str, *, strict: bool = False) -> list[float]:
        if not self._degraded:
            try:
                return self.llm.embed([text], task_type="RETRIEVAL_QUERY")[0]
            except LLMError as exc:
                if strict:
                    raise
                # Transient provider failure: degrade this query only. Marking
                # the service permanently degraded would make every later query
                # use the wrong dimension until the process restarted.
                logger.warning("query embedding failed, using hashing for this query: %s", exc)
        return hashing_embed(text)


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)
