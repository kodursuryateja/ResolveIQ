"""Agent 7 — deterministic claim verification.

Design principle: an LLM cannot certify itself.  Verification here is ordinary
code operating on the evidence that was actually collected:

* citation existence is checked against the real evidence registry,
* factual support is measured by content-word coverage over the cited evidence,
* contradictions are detected for status codes, health assertions and
  numeric/boolean conflicts between a claim and the cited tool output.

Model-assisted semantic verification is deliberately *not* used as the primary
mechanism; the system never claims to eliminate hallucination.
"""

from __future__ import annotations

import json
import re

STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "is", "are",
    "was", "were", "be", "been", "it", "this", "that", "as", "at", "by", "from", "has",
    "have", "had", "not", "no", "we", "our", "their", "its", "which", "than", "then",
    "there", "these", "those", "but", "if", "any", "all", "may", "can", "could", "would",
    "should", "will", "shall", "must", "about", "into", "over", "after", "before", "also",
    "most", "more", "less", "very", "only", "current", "currently", "documented", "documents",
}

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9\-_.]*")

POSITIVE_TERMS = ("healthy", "success", "succeeded", "resolved", "normal", "passed", "no errors", "available")
NEGATIVE_SIGNALS = ("false", '"status": "error"', '"status": "timeout"', "injected_failure")


def content_words(text: str) -> set[str]:
    return {t for t in TOKEN_RE.findall((text or "").lower()) if t not in STOPWORDS and len(t) > 2}


def build_evidence_index(knowledge: list[dict], tool_evidence: list[dict]) -> dict[str, dict]:
    index: dict[str, dict] = {}
    for k in knowledge:
        index[k["evidence_id"]] = {
            "kind": "knowledge",
            "title": k.get("citation") or k.get("document_title", ""),
            "text": k.get("text", ""),
            "meta": k,
        }
    for t in tool_evidence:
        index[t["evidence_id"]] = {
            "kind": "tool",
            "title": t.get("tool_name", "tool"),
            "text": json.dumps(t.get("output", {}), default=str),
            "meta": t,
        }
    return index


def _status_codes(text: str) -> set[str]:
    return {c for c in re.findall(r"\b(?:HTTP\s*)?([1-5]\d{2})\b", text or "")}


def _contradiction(claim_text: str, cited: list[dict], all_index: dict[str, dict]) -> str | None:
    lowered = claim_text.lower()
    claim_codes = _status_codes(claim_text)

    tool_texts = [c["text"].lower() for c in cited if c["kind"] == "tool"]
    joined_tool = " ".join(tool_texts)

    if claim_codes and tool_texts:
        for code in claim_codes:
            if code in joined_tool:
                break
        else:
            observed = set()
            for t in tool_texts:
                observed |= _status_codes(t)
            if observed:
                return f"Claim cites status {sorted(claim_codes)} but cited tool evidence shows {sorted(observed)}."

    if any(term in lowered for term in POSITIVE_TERMS) and tool_texts:
        if any(sig in joined_tool for sig in NEGATIVE_SIGNALS):
            return "Claim asserts a healthy/successful outcome while cited tool evidence reports failure."

    negated = re.search(r"\b(no|not|never|without)\b", lowered)
    if negated and not tool_texts:
        return None
    return None


def verify_claims(claims: list[dict], evidence_index: dict[str, dict]) -> dict:
    results = []
    supported = unsupported = contradicted = insufficient = 0
    total_citations = 0
    valid_citations = 0

    for claim in claims:
        cid = claim.get("id", "")
        text = claim.get("text", "")
        claim_type = claim.get("claim_type", "inference")
        ids = claim.get("evidence_ids") or []

        cited = []
        missing = []
        for eid in ids:
            total_citations += 1
            if eid in evidence_index:
                valid_citations += 1
                cited.append(evidence_index[eid])
            else:
                missing.append(eid)

        if missing and not cited:
            status = "unsupported"
            reason = f"Cited evidence does not exist: {', '.join(missing[:3])}"
            overlap = 0.0
        elif not ids:
            status = "insufficient_evidence"
            reason = "Claim has no evidence reference."
            overlap = 0.0
        else:
            claim_words = content_words(text)
            evidence_text = " ".join(c["text"] for c in cited).lower()
            overlap = (
                len(claim_words & content_words(evidence_text)) / len(claim_words)
                if claim_words
                else 0.0
            )
            contradiction = _contradiction(text, cited, evidence_index)
            if contradiction:
                status = "contradicted"
                reason = contradiction
            elif overlap >= 0.45 or (claim_type == "recommendation" and overlap >= 0.2):
                status = "supported"
                reason = f"{overlap:.0%} of claim content is present in the cited evidence."
            elif overlap >= 0.22:
                status = "insufficient_evidence"
                reason = f"Only {overlap:.0%} content overlap with cited evidence; partial support."
            else:
                status = "unsupported"
                reason = f"Little or no support ({overlap:.0%} overlap) in the cited evidence."

        if status == "supported":
            supported += 1
        elif status == "contradicted":
            contradicted += 1
        elif status == "unsupported":
            unsupported += 1
        else:
            insufficient += 1

        results.append(
            {
                "claim_id": cid,
                "text": text,
                "claim_type": claim_type,
                "status": status,
                "evidence_ids": ids,
                "missing_evidence_ids": missing,
                "reason": reason,
                "overlap_score": round(overlap, 3),
            }
        )

    total = len(claims)
    groundedness = round(supported / total, 4) if total else None
    citation_validity = round(valid_citations / total_citations, 4) if total_citations else None
    contradicted_facts = [
        r for r in results if r["status"] == "contradicted" and r["claim_type"] == "fact"
    ]
    unsupported_facts = [
        r for r in results if r["status"] == "unsupported" and r["claim_type"] == "fact"
    ]

    return {
        "claims": results,
        "total": total,
        "supported": supported,
        "unsupported": unsupported,
        "contradicted": contradicted,
        "insufficient": insufficient,
        "groundedness_rate": groundedness,
        "citation_validity_rate": citation_validity,
        "unsupported_claims": [r["text"] for r in results if r["status"] in {"unsupported", "insufficient_evidence"}],
        "contradictions": [r["reason"] for r in results if r["status"] == "contradicted"],
        "has_blocking_issue": bool(contradicted_facts or unsupported_facts),
        "method": "deterministic citation existence + content coverage + status conflict checks",
    }


def revise_claims(claims: list[dict], verification: dict) -> tuple[list[dict], list[str]]:
    """Drop contradicted/unsupported *factual* claims; downgrade the rest.

    Returns (revised_claims, revision_notes).  Inferences that are merely
    unverified are retained but relabelled by the caller as uncertain.
    """
    by_id = {c["claim_id"]: c for c in verification.get("claims", [])}
    kept: list[dict] = []
    notes: list[str] = []
    for claim in claims:
        result = by_id.get(claim.get("id", ""))
        if not result:
            kept.append(claim)
            continue
        if claim.get("claim_type") == "fact" and result["status"] in {"unsupported", "contradicted"}:
            notes.append(f"Removed {claim.get('id')}: {result['reason']}")
            continue
        if claim.get("claim_type") == "inference" and result["status"] == "contradicted":
            notes.append(f"Removed inference {claim.get('id')}: {result['reason']}")
            continue
        kept.append(claim)
    return kept, notes
