"""Embedding backend consistency.

A partially failed reindex used to leave a mix of 512-dimension hashing and
3072-dimension Gemini vectors in one database, which makes retrieval silently
return nothing. These tests pin the invariant: indexing raises instead of
mixing, while an ordinary query may fall back for that call only.
"""

from __future__ import annotations

import pytest

from app.agents.llm import LLMError
from app.knowledge.embeddings import HASH_DIM, EmbeddingService


class _FailingLLM:
    configured = True

    def embed(self, texts, *, task_type="RETRIEVAL_DOCUMENT"):  # noqa: ARG002
        raise LLMError("Gemini quota exhausted or rate limited for this project.")


class _FlakyLLM(_FailingLLM):
    def __init__(self) -> None:
        self.calls = 0

    def embed(self, texts, *, task_type="RETRIEVAL_DOCUMENT"):  # noqa: ARG002
        self.calls += 1
        if self.calls == 1:
            raise LLMError("Gemini quota exhausted or rate limited for this project.")
        return [[0.25, 0.5, 0.75, 1.0] for _ in texts]


def test_indexing_raises_instead_of_mixing_embedding_backends():
    service = EmbeddingService(llm=_FailingLLM())

    with pytest.raises(LLMError):
        service.embed_documents(["payment gateway runbook"])


def test_query_fallback_is_per_call_not_sticky():
    llm = _FlakyLLM()
    service = EmbeddingService(llm=llm)

    first = service.embed_query("payment timeout")
    second = service.embed_query("payment timeout")

    assert len(first) == HASH_DIM
    assert second == [0.25, 0.5, 0.75, 1.0]
    assert service.backend == "gemini-embedding-001"


def test_strict_query_probe_surfaces_provider_failure():
    service = EmbeddingService(llm=_FailingLLM())

    with pytest.raises(LLMError):
        service.embed_query("dimension probe", strict=True)
